# Progressive V5 — Adaptive Reading Window

Baseline: owner-supplied `UTLE_V4_FULL_SOURCE.tar.gz`, including uncommitted
V4 changes. No changes to WhisperLive, model, server, transcript adapter,
CUDA, or presentation queue.

## Behavior

- Separate retained context lifetime (`--context-seconds`, default 5) from
  the latest provisional line's inactivity timeout (`--silence-seconds`,
  default 5). A changing hypothesis can keep a still-supported current
  prefix visible. Earlier rows expire independently.
- When a provisional row becomes older context within the same hypothesis,
  or is promoted on a strictly later non-overlapping segment, extend its
  deadline if necessary to provide a soft reading target from that transition:
  `min(context_seconds, max(reading_min_seconds, characters / target_cps))`.
  Default minimum target 1.5 s; default CPS 17. The extension cannot exceed
  the context limit measured from the transition. New finalized context has
  the configured context lifetime from admission. New text and genuine
  corrections can always displace old text immediately; no minimum dwell
  is enforced against them.
- Exact repeated snapshots, stale events, and repeated text with only an
  extended interval end do not renew inactivity. Changed hypothesis text,
  newly agreed prefixes, new intervals, and admitted finals can renew it.
  Inactivity is inferred from translation progress, not actual microphone VAD.
- Maintain V3 temporal filtering and the independent authoritative transcript.
  Promoted draft rows remain marked `~`; overlapping segments are not newly
  promoted by this change. No forced commitment, no new dependencies.
- New diagnostics: `context reading extensions` and `idle clears`. The first
  counts retirement deadline extensions, not guaranteed visual dwell time;
  the second counts nonempty windows cleared on inactivity. Timing is at
  presenter admission, not physical terminal paint.

## Validation

In the isolated development container, `python -m pytest -q tests/test_subtitle*.py`
passed 82 tests and 18 subtests (eight new tests). Six old time-based assertions
were updated for V5's intentional five-second default and reading grace.
`python -m compileall -q run_subtitles.py utle_subtitles` passed. CLI help
contains the new options. Real microphone/GPU latency and comfort remain
unverified; no model or dependency download performed.

## Live test

```bash
.venv/bin/python run_subtitles.py --port 9090 --model small --lang es \
  --mode progressive --agreement 2 --context-seconds 5 \
  --silence-seconds 5 --reading-min-seconds 1.5 --target-cps 17 \
  --presentation-stats \
  --transcript "/tmp/utle-v5-$(date +%Y%m%d-%H%M%S).txt"
```

Speak continuously and pause naturally, including a pause over five seconds.
Compare premature disappearances, upper-row persistence and perceived latency
with V4. A longer reading target can be tested separately without adding a
queue. The two-line limit means rapid speech or revised hypotheses may still
replace lines before the target. Backend finalization delays (including the
V4 observed 15.80 s maximum acceptance latency) are outside this change.

## Subsequent validation

The preceding development-container and live-test instructions are historical. Owner later validated the tuned V5 configuration (context 7, silence 5, reading minimum 2.5, CPS 14, agreement 2) as preferred. See [Golden baseline](GOLDEN_BASELINE_V5.md) for its metrics and [Environment](ENVIRONMENT.md#golden-progressive-microphone) for the current launch. Local regression suite subsequently passed 82 presentation tests, and Phase II/III added nine tests without replacing the presentation contract.
