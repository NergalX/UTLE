"""Turn WhisperLive result snapshots into stable translation segments."""

import logging
import math
from typing import NamedTuple


class _Segment(NamedTuple):
    text: str
    start: float
    end: float


def _read_segment(segment):
    try:
        text = " ".join(segment["text"].split())
        start = float(segment["start"])
        end = float(segment["end"])
        if not (0 <= start <= end and math.isfinite(end)):
            raise ValueError("invalid audio interval")
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        logging.getLogger(__name__).warning("Skipping malformed WhisperLive segment")
        return None
    return _Segment(text, start, end)


def _word_keys(words):
    return ["".join(char for char in word.casefold() if char.isalnum()) or word for word in words]


def _after_commit(partial, committed):
    """Remove any identifiable committed prefix from the trailing hypothesis."""
    if committed is None or partial.start >= committed.end:
        return partial
    if partial.end <= committed.end:
        return None

    words = partial.text.split()
    pending_keys = _word_keys(words)
    final_keys = _word_keys(committed.text.split())
    for count in range(min(len(pending_keys), len(final_keys)), 0, -1):
        if pending_keys[:count] == final_keys[-count:]:
            remaining = " ".join(words[count:])
            return _Segment(remaining, committed.end, partial.end) if remaining else None
    # The trailing segment represents later speech even if its start overlaps a final slightly.
    return _Segment(partial.text, committed.end, partial.end)


class WhisperSegments:
    """Forward finalized segments to ``emit(text, start, end)`` once per stream.

    WhisperLive repeats a window of previous commitments with each update.
    Track their audio intervals for this connection, so repeated words in new
    intervals still appear and edits to a displayed segment stay invisible.
    """

    def __init__(self, emit, *, preview=None):
        self._emit = emit
        self._preview = preview
        self._committed = set()
        self._last_commit = None
        self._pending = None
        self._finished = False

    def update(self, _text, segments):
        """Process one callback snapshot on the WhisperLive receive thread."""
        if self._finished:
            return
        # A snapshot without a trailing hypothesis retracts the previous draft.
        previous_pending = self._pending
        self._pending = None
        newest_end = None
        for raw in segments:
            segment = _read_segment(raw)
            if segment is None:
                continue
            newest_end = segment.end if newest_end is None else max(newest_end, segment.end)
            if not raw.get("completed", False):
                self._pending = _after_commit(segment, self._last_commit) if segment.text else None
                continue
            interval = (segment.start, segment.end)
            if not segment.text or interval in self._committed:
                continue
            self._emit(*segment)
            self._committed.add(interval)
            if self._last_commit is None or segment.end >= self._last_commit.end:
                self._last_commit = segment

        if self._preview is not None:
            # An old-only snapshot is not evidence that a newer draft vanished.
            if (previous_pending is not None and newest_end is not None
                    and newest_end <= previous_pending.start):
                self._pending = previous_pending
            self._preview(self._pending)

    def finish(self):
        """After the stream has stopped, forward any remaining uncommitted text."""
        if self._pending is not None and self._preview is None:
            self._emit(*self._pending)
            self._pending = None
        self._finished = True
