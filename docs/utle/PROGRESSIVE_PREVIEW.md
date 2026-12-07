# Progressive preview experiment

> Historical iteration record; superseded for daily use by [V5 golden](GOLDEN_BASELINE_V5.md) and [current status](STATUS.md).

Baseline owner microphone test (Small, Spanish to English, RAW): 7/7 finalized updates, zero presentation queue, median audio-end-to-display 2.24 s, p95 4.86 s, peak 4.91 s. Small sample, not a controlled replay. Owner observed a roughly five-second pause before display.

WhisperLive sends incomplete segments with completed=false. RAW deliberately ignores these during streaming. Progressive mode consumes the same snapshots, previews an exact common word prefix across two distinct successive hypotheses, and never commits preview text to the transcript. A tilde marks provisional text; corrections and retractions are allowed. Only upstream finalized segments are written to the transcript. An unfinalized tail is not exported at EOF in this mode. The two-line display can hide older words; use a transcript to preserve finalized output. The last display remains until replacement or exit; silence expiry is not implemented for this experiment.

No changes to inference, server, audio offsets, models, or dependencies. Existing modes remain available. Agreement 1 shows immediate drafts (minimum two words), for diagnostic comparison only. Distinct snapshots are required for agreement 2, so repeated identical snapshots alone do not produce a preview. This is a heuristic, not a guarantee of translation correctness.

Run with existing loopback server:

```bash
.venv/bin/python run_subtitles.py --port 9090 --model small --lang es --mode progressive --agreement 2 --presentation-stats
```

Repeat with agreement 1. Compare perceived first display, preview revisions/retractions, and final latency with RAW. First-preview timing is relative to an approximate packet clock and the hypothesis interval, not word-level timing; final metrics remain separate. Use identical speech and pauses where possible. If neither mode previews early, inspect server-side snapshot cadence and finalization next; do not lower thresholds blindly.

Validation in the source-copy environment: 52 subtitle unit tests passed, including 8 new preview tests; Python compilation passed. No live GPU or microphone run performed. No dependency installation or model download.
