# Progressive V4 — Dynamic Rolling Window

> Historical iteration record; superseded for daily use by [V5 golden](GOLDEN_BASELINE_V5.md) and [current status](STATUS.md).

Baseline: V2 source archive plus the V3 temporal synchronization overlay.

## Problem
V3 keeps finalized context rows until displaced by the active draft. A short
one-line draft can therefore leave an old upper row on screen indefinitely.

## Changes
- Independent four-second default lifetime for retained context and unchanged
  draft rows, configurable with `--context-seconds` (positive finite seconds).
- Row age uses a monotonic clock; identical snapshots and changes to another
  row do not renew the lifetime of an unchanged row.
- A daemon timer expires rows even if the server sends no further messages;
  it is cancelled when the progressive client closes. Receive callbacks and
  timer callbacks share a lock. No reading-time queue is introduced.
- When a strictly later, non-overlapping partial interval begins, the last
  visible provisional row may be retained as context with its original expiry
  and `~` marker. This is not a final commitment or a transcript entry.
- V3 timestamp watermark and finalized transcript handling remain unchanged.
- Statistics distinguish expired context rows, expired draft rows, and
  promoted provisional rows. Expired draft rows are tracked even if outside the
  visible tail; promotion counts transitions, not final transcript entries.

## Test
```sh
.venv/bin/python -m pytest -q tests/test_subtitle*.py
.venv/bin/python run_subtitles.py --port 9090 --model small --lang es \
  --mode progressive --agreement 2 --context-seconds 4 --presentation-stats \
  --transcript "/tmp/utle-v4-$(date +%Y%m%d-%H%M%S).txt"
```

Speak naturally for 60–120 seconds, then pause for five seconds. Observe both
rows and check that unchanged rows vanish. Compare 3 seconds if 4 is too long.
No server restart or new dependencies are needed. The duration is a maximum
unchanged-row lifetime, not a minimum display duration or a latency target.

## Limitations
A changed or resegmented hypothesis may renew a row. Late authoritative text
for the current interval may appear even after its preview has expired. V3's
historical-final filter is still applied; no guarantee of semantic deduplication
or complete visual coverage. Actual microphone/GPU timing has not been tested
in the development container. Expiration affects only the screen, never the
finalized transcript.
