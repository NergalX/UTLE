# Progressive display v2

> Historical iteration record; superseded for daily use by [V5 golden](GOLDEN_BASELINE_V5.md) and [current status](STATUS.md).

Apply after UTLE_LOW_LATENCY_UPDATE and UTLE_PROGRESSIVE_UPDATE. This update changes the client only. No new dependencies, models, or server restart required.

```bash
.venv/bin/python run_subtitles.py --port 9090 --model small --lang es --mode progressive --agreement 2 --presentation-stats
```

The interactive terminal uses an alternate screen with two fixed rows, restores the original screen on exit, and marks provisional text with `~`. Each server snapshot reconciles finalized segments and its trailing hypothesis before painting. Identical frames are ignored; preview-only frames are coalesced within 100 ms (latest frame wins), while final-containing frames bypass that delay. No reading-time FIFO is introduced. In redirected or non-TTY output, only finalized text is printed; use an integrated terminal rather than an output panel for previews. Use `--transcript` with a new file to retain all final text.

The preview may still revise as recognition changes. Genuine repeated spoken words are preserved; upstream overlapping final intervals are not blindly deduplicated by text. Long hypotheses can exceed the two-row visible window. This patch does not change inference or finalization latency. The existing final latency metrics reflect presenter acceptance, not terminal paint, and preview metrics are approximate. Frame and coalescing counts are reported separately. Actual terminal behavior and microphone/GPU performance must be validated on the target workstation.

Validation: 58 subtitle tests passed (plus 6 subtests), including six new tests for the terminal surface and atomic snapshots. Python compilation passed. No live microphone or GPU test performed in the build environment.
