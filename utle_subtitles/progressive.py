"""Low-latency preview of agreed prefixes; upstream finals remain authoritative."""
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from time import monotonic
from threading import RLock, Timer
from math import isfinite

from .segmenter import split_cues


@dataclass
class PreviewStats:
    updates: int = 0
    revisions: int = 0
    retractions: int = 0
    stale_finals: int = 0
    stale_previews: int = 0
    visible_finals: int = 0
    expired_context_rows: int = 0
    promoted_rows: int = 0
    expired_draft_rows: int = 0
    reading_extensions: int = 0
    idle_clears: int = 0
    first_preview_seconds: float | None = None
    first_preview_audio_start: float | None = None
    first_preview_audio_end: float | None = None


class ProgressiveDisplay:
    """Show a provisional prefix agreed by successive distinct hypotheses.

    Never append a preview to the final transcript. Reconcile by replacing the
    preview with upstream final text, even if the translation changes meaning.
    No timed queue and no modification of server audio offsets.
    """
    def __init__(self, config, render, *, agreement=2, min_words=2, context_seconds=5.0, silence_seconds=5.0, reading_min_seconds=1.5, clock=None):
        if config.line_width < 4:
            raise ValueError('Progressive mode requires at least four columns.')
        if agreement < 1 or min_words < 1:
            raise ValueError('Agreement and minimum words must be positive.')
        if not isfinite(context_seconds) or context_seconds <= 0:
            raise ValueError("Context lifetime must be positive and finite.")
        if not isfinite(silence_seconds) or silence_seconds <= 0:
            raise ValueError("Silence timeout must be positive and finite.")
        if not isfinite(reading_min_seconds) or reading_min_seconds <= 0:
            raise ValueError("Reading target must be positive and finite.")
        self.context_seconds = context_seconds
        self.silence_seconds = silence_seconds
        self.reading_min_seconds = reading_min_seconds
        self.clock = clock or (lambda: monotonic())
        self._last_activity = None
        self._lock = RLock()
        self._context_deadlines = ()
        self._draft_rows = ()
        self._draft_interval = None
        self._timer = None
        self._deadline = None
        self._generation = 0
        self._closed = False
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
        with self._lock:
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

    def _schedule(self, deadline):
        if deadline == self._deadline:
            return
        self._generation += 1
        if self._timer is not None:
            self._timer.cancel()
        self._timer = None
        self._deadline = deadline
        if deadline is not None and not self._closed:
            self._timer = Timer(max(0, deadline - self.clock()), self._expire,
                                (self._generation,))
            self._timer.daemon = True
            self._timer.start()

    def _expire(self, generation):
        with self._lock:
            if self._closed or generation != self._generation:
                return
            self._deadline = None
            self._timer = None
            self._draw()

    def close(self):
        with self._lock:
            self._closed = True
            self._schedule(None)

    def _reading_target(self, line):
        # Do not count the provisional marker as spoken text.
        text = line[2:] if line.startswith('~ ') else line
        return min(self.context_seconds,
                   max(self.reading_min_seconds, len(text) / self.config.target_cps))

    def _retirement_deadline(self, line, stamp, now):
        previous = stamp + self.context_seconds
        deadline = min(now + self.context_seconds,
                       max(previous, now + self._reading_target(line)))
        if deadline > previous:
            self.stats.reading_extensions += 1
        return deadline

    def _append_context(self, lines, when, *, promoted_from=None):
        limit = self.config.max_lines
        deadlines = []
        for line in lines:
            if promoted_from is None:
                deadline = when + self.context_seconds
            else:
                # Give a promoted row a fresh, length-dependent reading target
                # in its new position, but never block newer content to meet it.
                deadline = self._retirement_deadline(line, promoted_from, when)
            deadlines.append(deadline)
        self.final_lines = (self.final_lines + tuple(lines))[-limit:]
        self._context_deadlines = (self._context_deadlines + tuple(deadlines))[-limit:]

    def _idle_deadline(self):
        return (self._last_activity + self.silence_seconds
                if self._last_activity is not None else float('inf'))

    def _draw(self):
        if self._closed or self._batch_depth:
            return
        now = self.clock()
        idle_deadline = self._idle_deadline()
        idle = now >= idle_deadline
        if idle and self.lines:
            self.stats.idle_clears += 1
        fresh = [(line, deadline) for line, deadline in zip(self.final_lines, self._context_deadlines)
                 if not idle and now < deadline]
        self.stats.expired_context_rows += len(self.final_lines) - len(fresh)
        self.final_lines = tuple(line for line, _ in fresh)
        self._context_deadlines = tuple(stamp for _, stamp in fresh)
        draft = ()
        # Mark every visible draft line, including when the prefix is too long.
        if self.preview:
            width = self.config.line_width
            if width >= 4:
                draft = tuple('~ ' + line for cue in split_cues(self.preview,
                    line_width=width-2, max_lines=1, max_characters=width-2) for line in cue)
        interval = self.pending.start if self.pending is not None else None
        old_rows = self._draft_rows if interval == self._draft_interval else ()
        # Identity is row position within the current hypothesis, not global text.
        # Unchanged context rows retain their retirement deadline even as
        # later rows change. The newest row uses the inactivity timeout.
        tracked = []
        for i, line in enumerate(draft):
            if i < len(old_rows) and old_rows[i][0] == line:
                _, stamp, expired, retirement = old_rows[i]
            else:
                stamp, expired, retirement = now, False, None
            if i < len(draft) - 1 and retirement is None and not expired:
                retirement = self._retirement_deadline(line, stamp, now)
            # A current, newest draft is not old context. Keep it while
            # translation progresses. Earlier rows have independent deadlines.
            if not expired and (idle or (i < len(draft) - 1
                                          and retirement is not None and now >= retirement)):
                expired = True
                self.stats.expired_draft_rows += 1
            tracked.append((line, stamp, expired, retirement))
        self._draft_rows = tuple(tracked)
        self._draft_interval = interval
        # Reserve space for the chronological tail, not for older rows that
        # might otherwise reappear when newer rows expire.
        tail = tracked[-self.config.max_lines:]
        visible = [(line, stamp) for line, stamp, expired, _ in tail if not expired]
        slots = max(0, self.config.max_lines - len(tail))
        self.final_lines = self.final_lines[-slots:] if slots else ()
        self._context_deadlines = self._context_deadlines[-slots:] if slots else ()
        lines = self.final_lines + tuple(line for line, _ in visible)
        deadlines = list(self._context_deadlines)
        deadlines.extend(retirement for _, _, expired, retirement in tracked[:-1]
                         if not expired and retirement is not None)
        if lines:
            deadlines.append(idle_deadline)
        self._schedule(min(deadlines) if deadlines else None)
        if lines != self.lines:
            self.render(lines)
            self.lines = lines

    def final(self, cue):
        with self._lock:
            if not self._closed:
                self._final(cue)

    def _final(self, cue):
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
        now = self.clock()
        self._last_activity = now
        self._append_context(self._wrap(" ".join(cue.lines)), now)
        self._draw()

    def update(self, segment):
        with self._lock:
            if not self._closed:
                self._update(segment)

    def _update(self, segment):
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
        if (self.pending is not None and self.preview
                and segment.start >= self.pending.end
                and segment.start > self.pending.start):
            # Retain only the latest visible provisional row, still marked ~.
            # Only promote an actually visible row, not a hidden/expired one.
            # A new position may need additional reading time.
            now = self.clock()
            old = [(line, stamp) for line, stamp, expired, _ in self._draft_rows[-self.config.max_lines:]
                   if not expired and line in self.lines and now < self._idle_deadline()]
            if old:
                line, stamp = old[-1]
                self._append_context((line,), now, promoted_from=stamp)
                self.stats.promoted_rows += 1
        if self.pending is not None:
            if segment.start != self.pending.start or segment.end < self.pending.end:
                self.history.clear()
            elif segment == self.pending:
                return  # An identical network snapshot is not fresh evidence.
        same_interval = self.pending is not None and segment.start == self.pending.start and segment.end >= self.pending.end
        # A changed hypothesis or a new interval is progress. Repeated text
        # with only an extended end timestamp is not evidence of speech.
        activity = (self.pending is None or segment.start != self.pending.start
                    or segment.text != self.pending.text)
        if activity:
            self._last_activity = self.clock()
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
        changed = new != self.preview or not same_interval
        if changed:
            if self.preview and not new.startswith(self.preview):
                self.stats.revisions += 1
            self.preview = new
            if new:
                # The first agreed prefix may arrive after a long wait even
                # when only the interval end changed; let it be read.
                self._last_activity = self.clock()
                self.watermark = max(self.watermark, segment.start)
                self.stats.updates += 1
                if self.stats.first_preview_seconds is None and self.audio_origin is not None:
                    self.stats.first_preview_seconds = monotonic() - self.audio_origin
                    self.stats.first_preview_audio_start = segment.start
                    self.stats.first_preview_audio_end = segment.end
        if activity or changed:
            self._draw()
