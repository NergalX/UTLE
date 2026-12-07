# Progressive V3 — Temporal synchronization

> Historical iteration record; superseded for daily use by [V5 golden](GOLDEN_BASELINE_V5.md) and [current status](STATUS.md).

Applies to the exported Progressive V2 checkout. Client-only change, no new packages, models, or server configuration. Preserve existing RAW/ROLLING/CINEMATIC modes.

## Changes

- A monotonic audio-start watermark advances when a final or an agreed preview is admitted. Earlier-starting finals and finals ending before the latest admitted final end do not enter the visible window. All newly received unique final intervals still flow through the existing transcript/acceptance path before the visual filter.
- Reject provisional intervals starting before the watermark, covered by a visible final, or regressing relative to the pending hypothesis. Revisions within the current interval remain possible.
- A nonempty snapshot consisting solely of intervals ending at or before the prior pending start cannot retract the newer draft. Empty snapshots retain their existing retraction behavior. This is a conservative interpretation of old-only snapshots.
- Retire finalized context rows once displaced by a visible draft; later shrinkage cannot resurrect those rows.
- Report history-only finals, stale preview events, and finals admitted to the display. Existing latency statistics are explicitly acceptance metrics, not terminal-paint latency. First preview timing remains approximate; no new general preview latency distribution is claimed.

## Run

```bash
.venv/bin/python run_subtitles.py --port 9090 --model small --lang es --mode progressive --agreement 2 --presentation-stats --transcript "/tmp/utle-v3-$(date +%Y%m%d-%H%M%S).txt"
```

Keep the transcript outside Git. The existing transcript writes finalized segments in arrival order, once per exact interval; it is not a timestamp-sorted or overlap-deduplicated archive. Do not use a global text-based duplicate filter, which could discard genuine repeated speech.

## Trade-offs and validation

The visual filter deliberately favors temporal continuity over displaying every late final. A merged final starting before the watermark can contain new content and is conservatively archived rather than shown; without translated word timestamps it cannot be safely trimmed by audio time. Same-segment revisions and recognition errors remain possible. A visible older context row may remain while there is space, but a displaced row is retired. This does not change WhisperLive inference or finalization speed, and does not guarantee word-level monotonicity. Confirm live behavior on the target workstation and compare identical recorded input before drawing latency conclusions.

Local validation: 66 subtitle tests and 6 subtests passed; Python compilation passed. Eight new temporal tests cover history preservation, stale snapshots, current final reconciliation, stale previews, watermark persistence, displaced rows, genuine repeated speech, and ambiguous merged finals. One V2 test expectation was intentionally revised to reflect the new history-only policy for earlier finals. No live microphone/GPU test was performed in the build environment.
