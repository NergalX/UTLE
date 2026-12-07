"""Immediate finalized-text presentation: no reading-time FIFO."""
from dataclasses import replace
from threading import RLock, Timer
from time import monotonic

from .presentation import Cue, PresentationEvent, PresentationStats
from .segmenter import split_cues


class LivePresenter:
    """Render one update per finalized segment, retaining at most two rows.

    RAW emits the entire segment. ROLLING emits the newest rows only; callers
    can archive every segment independently of the display. No partial text
    is promoted and no inference settings are changed.
    """
    def __init__(self, config, render, *, mode="rolling", on_event=None):
        if mode not in {"raw", "rolling"}:
            raise ValueError("Unknown live presentation mode")
        self.config, self.mode = config, mode
        self._render, self._on_event = render, on_event
        self._lock = RLock()
        self._stats = PresentationStats()
        self._timer = None
        self._generation = 0
        self._closed = False
        self._lines = ()
        self._audio_seconds = 0.0
        self._audio_origin = None
        self.unshown_lines = 0
        self.unshown_characters = 0

    def advance_audio(self, seconds):
        with self._lock:
            self._audio_seconds += seconds
            self._audio_origin = monotonic() - self._audio_seconds

    def submit(self, text, start, end):
        received = monotonic()
        text = " ".join(text.split())
        # Do not allow control characters from model output into the terminal.
        text = "".join(c for c in text if c.isprintable())
        if not text:
            return
        with self._lock:
            if self._closed:
                raise RuntimeError("The subtitle presenter is closed.")
            if self.mode == "raw":
                lines = (text,)
            else:
                new = tuple(line for cue in split_cues(
                    text, line_width=self.config.line_width, max_lines=1,
                    max_characters=self.config.line_width,
                ) for line in cue)
                unseen = new[:-self.config.max_lines]
                self.unshown_lines += len(unseen)
                self.unshown_characters += sum(map(len, unseen))
                lines = (self._lines + new)[-self.config.max_lines:]
            # The timer clears on silence; it never delays the next update.
            duration = max(self.config.min_duration, min(
                self.config.max_duration, len(" ".join(lines)) / self.config.target_cps,
            )) if self.mode == "rolling" else 0.0
            began = monotonic()
            cue = Cue(lines, duration, start, end, queued_at=received,
                      segmentation_seconds=began - received)
            self._render(cue)
            now = monotonic()
            self._lines = lines
            stats = self._stats
            stats.submitted_cues += 1
            stats.displayed_cues += 1
            latency = None if self._audio_origin is None else now - self._audio_origin - end
            if latency is not None:
                stats.peak_latency_seconds = max(stats.peak_latency_seconds or 0.0, latency)
                stats.late_cues += latency > self.config.latency_budget_seconds
            if self._on_event:
                self._on_event(PresentationEvent(cue, now, 0, 0.0, latency, 0.0, now - began))
            if self.mode == "rolling":
                self._cancel_timer()
                self._timer = Timer(duration, self._expire, (self._generation,))
                self._timer.daemon = True
                self._timer.start()

    def _cancel_timer(self):
        self._generation += 1
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _expire(self, generation):
        with self._lock:
            if not self._closed and generation == self._generation:
                self._clear()

    def _clear(self):
        self._cancel_timer()
        if self._lines and self.mode == "rolling":
            self._lines = ()
            began = monotonic()
            self._render(None)
            now = monotonic()
            if self._on_event:
                self._on_event(PresentationEvent(None, now, 0, 0.0, None, None, now - began))

    def stats(self):
        with self._lock:
            return replace(self._stats)

    def finish(self):
        # No pending cues to drain; close() clears the rolling window.
        pass

    def close(self):
        with self._lock:
            self._closed = True
            self._clear()
