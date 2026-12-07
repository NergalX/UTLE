"""Schedule finalized translations independently of inference and rendering."""

from collections import deque
from dataclasses import dataclass, replace
from math import floor, isfinite
from threading import Condition, Thread
from time import monotonic
from typing import Optional

from .segmenter import split_cues


@dataclass(frozen=True)
class PresentationConfig:
    line_width: int = 42
    max_lines: int = 2
    target_cps: float = 17.0
    min_duration: float = 1.0
    max_duration: float = 7.0
    max_backlog_seconds: float = 8.0
    overload_policy: str = "preserve"
    adaptive: bool = False
    busy_cps: float = 20.0
    catch_up_cps: float = 23.0
    busy_after_seconds: float = 1.5
    catch_up_after_seconds: float = 3.0
    latency_budget_seconds: float = 3.0

    def __post_init__(self):
        if not 1 <= self.line_width <= 42 or not 1 <= self.max_lines <= 2:
            raise ValueError("Set a line width of 1–42 and a line count of 1–2.")
        if not 0 < self.target_cps <= 20:
            raise ValueError("Set a reading speed greater than zero and at most 20 CPS.")
        if self.adaptive and not self.target_cps <= self.busy_cps <= 20:
            raise ValueError("Set a busy speed between the normal speed and 20 CPS.")
        if self.adaptive and not self.busy_cps <= self.catch_up_cps <= 23:
            raise ValueError("Set a catch-up speed between the busy speed and 23 CPS.")
        if self.adaptive and not 0 < self.busy_after_seconds < self.catch_up_after_seconds < float("inf"):
            raise ValueError("Set finite, increasing thresholds for busy and catch-up pacing.")
        if not 0 < self.min_duration <= self.max_duration < float("inf"):
            raise ValueError("Set finite, positive subtitle durations with minimum at most maximum.")
        if self.target_cps * self.max_duration < 1:
            raise ValueError("The maximum duration must allow at least one character at the target CPS.")
        if not isfinite(self.max_backlog_seconds) or self.max_backlog_seconds <= 0:
            raise ValueError("Set a finite, positive backlog limit.")
        if not 0 < self.latency_budget_seconds < float("inf"):
            raise ValueError("Set a finite, positive subtitle latency budget.")
        if self.overload_policy not in {"preserve", "drop-oldest"}:
            raise ValueError("Select either preserve or drop-oldest for overload.")
        if self.overload_policy == "drop-oldest" and self.max_backlog_seconds < self.max_duration:
            raise ValueError("The drop-oldest backlog limit must fit one maximum-duration cue.")


@dataclass(frozen=True)
class Cue:
    lines: tuple[str, ...]
    duration: float
    audio_start: float
    audio_end: float
    queued_at: Optional[float] = None
    segmentation_seconds: float = 0.0
    segmentation_wait_seconds: float = 0.0

    @property
    def characters(self):
        return len(" ".join(self.lines))


@dataclass(frozen=True)
class PresentationEvent:
    cue: Optional[Cue]
    at: float
    queue_depth: int
    backlog_seconds: float
    latency_seconds: Optional[float]
    queue_wait_seconds: Optional[float]
    render_seconds: float


@dataclass(frozen=True)
class OverloadNotice:
    policy: str
    backlog_seconds: float
    dropped_cues: int = 0
    dropped_characters: int = 0


@dataclass
class PresentationStats:
    submitted_cues: int = 0
    displayed_cues: int = 0
    max_queue_depth: int = 0
    max_backlog_seconds: float = 0.0
    overload_events: int = 0
    dropped_cues: int = 0
    dropped_characters: int = 0
    peak_latency_seconds: Optional[float] = None
    peak_queue_wait_seconds: float = 0.0
    late_cues: int = 0
    accelerated_cues: int = 0
    catch_up_cues: int = 0


def make_cues(text, start, end, config):
    """Segment a translation and attribute split cue times within its source span."""
    chunks = split_cues(
        text, line_width=config.line_width, max_lines=config.max_lines,
        max_characters=floor(config.target_cps * config.max_duration),
    )
    lengths = [len(" ".join(lines)) for lines in chunks]
    total = sum(lengths)
    end = max(start, end)
    cues = []
    cue_start = start
    offset = 0
    for lines, characters in zip(chunks, lengths):
        offset += characters
        cue_end = end if offset == total else start + (end - start) * offset / total
        duration = max(config.min_duration, min(config.max_duration, characters / config.target_cps))
        cues.append(Cue(tuple(lines), duration, cue_start, cue_end))
        cue_start = cue_end
    return cues


class PresentationQueue:
    """A deterministic FIFO. Only advance() can replace or clear the active cue."""

    def __init__(self, config):
        self.config = config
        self.pending = deque()
        self.backlog_seconds = 0.0
        self.active = None
        self.visible_until = None
        self.stats = PresentationStats()
        self._overloaded = False

    def enqueue(self, cues):
        notice = None
        for cue in cues:
            self.pending.append(cue)
            self.stats.submitted_cues += 1
            self.backlog_seconds += cue.duration
            if self.backlog_seconds > self.config.max_backlog_seconds:
                peak = self.backlog_seconds
                if self.config.overload_policy == "drop-oldest":
                    count = characters = 0
                    while self.backlog_seconds > self.config.max_backlog_seconds + 1e-9:
                        dropped = self._pop()
                        count += 1
                        characters += dropped.characters
                    if count:
                        self.stats.dropped_cues += count
                        self.stats.dropped_characters += characters
                        notice = self._merge_notice(notice, peak, count, characters)
                elif not self._overloaded:
                    self._overloaded = True
                    notice = self._merge_notice(notice, peak)
            self.stats.max_queue_depth = max(self.stats.max_queue_depth, len(self.pending))
            self.stats.max_backlog_seconds = max(self.stats.max_backlog_seconds, self.backlog_seconds)
        if notice is not None:
            self.stats.overload_events += 1
        return notice

    def _merge_notice(self, previous, backlog, count=0, characters=0):
        if previous is not None:
            backlog = max(backlog, previous.backlog_seconds)
            count += previous.dropped_cues
            characters += previous.dropped_characters
        return OverloadNotice(self.config.overload_policy, backlog, count, characters)

    def _pop(self):
        cue = self.pending.popleft()
        self.backlog_seconds = max(0.0, self.backlog_seconds - cue.duration) if self.pending else 0.0
        return cue

    def advance(self, now):
        """Return True only when a redraw is required, including a transition to blank."""
        if self.visible_until is not None and now < self.visible_until:
            return False
        was_visible = self.active is not None
        self.active = self._pop() if self.pending else None
        if self.active is not None and self.config.adaptive:
            self.active = self._pace(self.active, now)
        self.visible_until = now + self.active.duration if self.active is not None else None
        if self.backlog_seconds <= self.config.max_backlog_seconds:
            self._overloaded = False
        return was_visible or self.active is not None

    def _pace(self, cue, now):
        waited = now - cue.queued_at if cue.queued_at is not None else 0.0
        pressure = max(self.backlog_seconds, waited)
        if pressure >= self.config.catch_up_after_seconds:
            speed = self.config.catch_up_cps
        elif pressure >= self.config.busy_after_seconds:
            speed = self.config.busy_cps
        else:
            return cue
        duration = max(self.config.min_duration, cue.characters / speed)
        if duration >= cue.duration:
            return cue
        self.stats.accelerated_cues += 1
        if speed > self.config.busy_cps:
            self.stats.catch_up_cues += 1
        return replace(cue, duration=duration)


class SubtitlePresenter:
    """Receive translation on one thread and render complete cues on another."""

    def __init__(self, config, render, *, on_event=None, on_overload=None):
        self.config = config
        self._queue = PresentationQueue(config)
        self._render = render
        self._on_event = on_event
        self._on_overload = on_overload
        self._condition = Condition()
        self._segments = deque()
        self._segmentation_finished = False
        self._notice = None
        self._draining = False
        self._closed = False
        self._failure = None
        self._audio_seconds = 0.0
        self._audio_origin = None
        self._segmenter = Thread(target=self._segment, name="subtitle-segmentation", daemon=True)
        self._worker = Thread(target=self._run, name="subtitle-presentation", daemon=True)
        self._segmenter.start()
        self._worker.start()

    def submit(self, text, start, end):
        with self._condition:
            if self._closed or self._draining:
                raise RuntimeError("The subtitle presenter is closed.")
            self._segments.append((text, start, end, monotonic()))
            self._condition.notify_all()

    def _segment(self):
        try:
            while True:
                with self._condition:
                    self._condition.wait_for(lambda: self._closed or self._segments or self._draining)
                    if self._closed or not self._segments:
                        return
                    text, start, end, submitted = self._segments.popleft()
                began = monotonic()
                cues = make_cues(text, start, end, self.config)
                elapsed = monotonic() - began
                with self._condition:
                    if self._closed:
                        return
                    queued = monotonic()
                    cues = [replace(
                        cue, queued_at=queued, segmentation_seconds=elapsed,
                        segmentation_wait_seconds=began - submitted,
                    ) for cue in cues]
                    self._enqueue(cues)
                    self._condition.notify_all()
        except Exception as error:
            self._fail(error)
        finally:
            with self._condition:
                self._segmentation_finished = True
                self._condition.notify_all()

    def _enqueue(self, cues):
        notice = self._queue.enqueue(cues)
        if notice is not None:
            if self._notice is not None:
                notice = OverloadNotice(
                    notice.policy, max(self._notice.backlog_seconds, notice.backlog_seconds),
                    self._notice.dropped_cues + notice.dropped_cues,
                    self._notice.dropped_characters + notice.dropped_characters,
                )
            self._notice = notice

    def advance_audio(self, seconds):
        """Sync stream-relative timestamps to the arrival time of the latest audio packet."""
        with self._condition:
            self._audio_seconds += seconds
            self._audio_origin = monotonic() - self._audio_seconds

    def stats(self):
        with self._condition:
            return replace(self._queue.stats)

    def finish(self):
        """Finish queued cues after the translation source has closed."""
        with self._condition:
            self._draining = True
            self._condition.notify_all()
        self._segmenter.join()
        self._worker.join()
        if self._failure is not None:
            raise RuntimeError("Subtitle presentation failed.") from self._failure

    def close(self):
        """Stop promptly on cancellation and clear any visible cue."""
        with self._condition:
            self._closed = True
            self._segments.clear()
            self._condition.notify_all()
        self._segmenter.join()
        self._worker.join()

    def _run(self):
        visible = False
        try:
            while True:
                with self._condition:
                    if self._closed:
                        break
                    now = monotonic()
                    changed = self._queue.advance(now)
                    cue = self._queue.active
                    notice, self._notice = self._notice, None
                    if not changed and notice is None:
                        if self._draining and self._segmentation_finished and cue is None:
                            break
                        until = self._queue.visible_until
                        self._condition.wait(None if until is None else max(0, until - now))
                        continue
                if changed:
                    started = monotonic()
                    self._render(cue)
                    visible = cue is not None
                    event = self._record_display(cue, started, monotonic())
                    if self._on_event is not None:
                        self._on_event(event)
                if notice is not None and self._on_overload is not None:
                    self._on_overload(notice)
        except Exception as error:
            self._fail(error)
        finally:
            if visible:
                try:
                    self._render(None)
                except Exception as error:
                    self._fail(error)

    def _fail(self, error):
        with self._condition:
            if self._failure is None:
                self._failure = error
            self._closed = True
            self._condition.notify_all()

    def _record_display(self, cue, started, now):
        with self._condition:
            latency = None
            queue_wait = None
            if cue is not None:
                self._queue.visible_until = now + cue.duration
                stats = self._queue.stats
                stats.displayed_cues += 1
                if cue.queued_at is not None:
                    queue_wait = started - cue.queued_at
                    stats.peak_queue_wait_seconds = max(stats.peak_queue_wait_seconds, queue_wait)
                if self._audio_origin is not None:
                    latency = now - self._audio_origin - cue.audio_end
                    stats.peak_latency_seconds = max(stats.peak_latency_seconds or 0.0, latency)
                    stats.late_cues += latency > self.config.latency_budget_seconds
            return PresentationEvent(
                cue, now, len(self._queue.pending), self._queue.backlog_seconds, latency,
                queue_wait, now - started,
            )
