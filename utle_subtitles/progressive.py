"""Low-latency preview of agreed prefixes; upstream finals remain authoritative."""
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from time import monotonic

from .segmenter import split_cues


@dataclass
class PreviewStats:
    updates: int = 0
    revisions: int = 0
    retractions: int = 0
    stale_finals: int = 0
    stale_previews: int = 0
    visible_finals: int = 0
    first_preview_seconds: float | None = None
    first_preview_audio_start: float | None = None
    first_preview_audio_end: float | None = None


class ProgressiveDisplay:
    """Show a provisional prefix agreed by successive distinct hypotheses.

    Never append a preview to the final transcript. Reconcile by replacing the
    preview with upstream final text, even if the translation changes meaning.
    No timed queue and no modification of server audio offsets.
    """
    def __init__(self, config, render, *, agreement=2, min_words=2):
        if config.line_width < 4:
            raise ValueError('Progressive mode requires at least four columns.')
        if agreement < 1 or min_words < 1:
            raise ValueError('Agreement and minimum words must be positive.')
        self.config, self.render = config, render
        self.agreement, self.min_words = agreement, min_words
        self.history = deque(maxlen=agreement)
        self.pending = None
        self.preview = ''
        self.final_lines = ()
        self.lines = ()
        self.stats = PreviewStats()
        self.audio_origin = None
        self._batch_depth = 0
        # Start of the newest interval actually admitted to the display.
        # Never reset on silence or a provisional retraction.
        self.watermark = float("-inf")
        self._final_end = float("-inf")

    @contextmanager
    def batch(self):
        """Reconcile all finals and the preview in a snapshot before drawing."""
        self._batch_depth += 1
        try:
            yield
        finally:
            self._batch_depth -= 1
            if not self._batch_depth:
                self._draw()

    def _wrap(self, text):
        return tuple(line for cue in split_cues(text, line_width=self.config.line_width,
                     max_lines=1, max_characters=self.config.line_width) for line in cue)

    def _draw(self):
        if self._batch_depth:
            return
        draft = ()
        # Mark every visible draft line, including when the prefix is too long.
        if self.preview:
            width = self.config.line_width
            if width >= 4:
                draft = tuple('~ ' + line for cue in split_cues(self.preview,
                    line_width=width-2, max_lines=1, max_characters=width-2) for line in cue)
        # Permanently retire context displaced by a draft. Otherwise shrinking
        # or retracting that draft can resurrect old finalized rows.
        slots = max(0, self.config.max_lines - len(draft))
        self.final_lines = self.final_lines[-slots:] if slots else ()
        lines = (self.final_lines + draft)[-self.config.max_lines:]
        if lines != self.lines:
            self.render(lines)
            self.lines = lines

    def final(self, cue):
        if cue is None:
            return
        # Finals are archived upstream before they reach this display. Reject
        # older starts (including ambiguous merged intervals), not repeated text.
        if cue.audio_start < self.watermark or cue.audio_end < self._final_end:
            self.stats.stale_finals += 1
            return
        self.watermark = max(self.watermark, cue.audio_start)
        self._final_end = max(self._final_end, cue.audio_end)
        self.stats.visible_finals += 1
        if self.pending is not None and cue.audio_end > self.pending.start:
            if self.preview and cue.audio_end >= self.pending.end - 0.05:
                if not ' '.join(cue.lines).startswith(self.preview):
                    self.stats.revisions += 1
            self.preview = ''
            self.pending = None
            self.history.clear()
        self.final_lines = (self.final_lines + self._wrap(' '.join(cue.lines)))[-self.config.max_lines:]
        self._draw()

    def update(self, segment):
        if segment is None:
            if self.preview:
                self.stats.retractions += 1
            self.pending = None
            self.history.clear()
            self.preview = ''
            self._draw()
            return
        if (segment.start < self.watermark or segment.end <= self._final_end
                or (self.pending is not None and
                    (segment.start < self.pending.start or
                     (segment.start == self.pending.start and segment.end < self.pending.end)))):
            self.stats.stale_previews += 1
            return
        text = ''.join(c for c in segment.text if c.isprintable())
        words = tuple(text.split())
        if self.pending is not None:
            if segment.start != self.pending.start or segment.end < self.pending.end:
                self.history.clear()
            elif segment == self.pending:
                return  # An identical network snapshot is not fresh evidence.
        same_interval = self.pending is not None and segment.start == self.pending.start and segment.end >= self.pending.end
        self.pending = segment
        self.history.append(words)
        prefix = []
        if len(self.history) == self.agreement:
            for column in zip(*self.history):
                if len(set(column)) != 1:
                    break
                prefix.append(column[0])
        new = ' '.join(prefix) if len(prefix) >= self.min_words else ''
        if same_interval and self.preview and not new:
            old_words = self.preview.split()
            supported = []
            for old, current in zip(old_words, words):
                if old != current:
                    break
                supported.append(old)
            if len(supported) >= self.min_words:
                new = ' '.join(supported)
        # Never leave a contradicted draft on screen while waiting for agreement.
        if new != self.preview:
            if self.preview and not new.startswith(self.preview):
                self.stats.revisions += 1
            self.preview = new
            if new:
                self.watermark = max(self.watermark, segment.start)
                self.stats.updates += 1
                if self.stats.first_preview_seconds is None and self.audio_origin is not None:
                    self.stats.first_preview_seconds = monotonic() - self.audio_origin
                    self.stats.first_preview_audio_start = segment.start
                    self.stats.first_preview_audio_end = segment.end
            self._draw()
