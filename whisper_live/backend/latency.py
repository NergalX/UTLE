"""Optional timing for audio windows decoded by a localhost server."""

from collections import deque
from time import monotonic
from typing import NamedTuple


class DecodePass(NamedTuple):
    audio_start: float
    audio_end: float
    started: float
    finished: float


class LatencyTrace:
    def __init__(self):
        self.passes = deque(maxlen=512)

    def decode(self, transcribe, samples, audio_start, duration):
        started = monotonic()
        try:
            return transcribe(samples)
        finally:
            self.passes.append(DecodePass(audio_start, audio_start + duration, started, monotonic()))

    def segments_at_send(self, segments):
        sent = monotonic()
        return [self._annotate(segment, sent) for segment in segments]

    def _annotate(self, segment, sent):
        if not segment.get("completed"):
            return segment
        end = float(segment["end"])
        passes = [
            attempt for attempt in self.passes
            if attempt.audio_start <= end <= attempt.audio_end + 0.001
        ]
        if not passes:
            return segment

        first = passes[0]
        inference = sum(attempt.finished - attempt.started for attempt in passes)
        return {
            **segment,
            "latency": {
                "first_decode_at": first.started,
                "inference_seconds": inference,
                "first_decode_seconds": first.finished - first.started,
                "finalization_seconds": max(0.0, sent - first.started - inference),
                "sent_at": sent,
            },
        }
