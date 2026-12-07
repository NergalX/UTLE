# Phase III V1 — evaluation and sequential parameter sweep

Implemented and validated on the owner's workstation through TEST O (2026-12-07). No additional packages or models required. Initialize the runtime and verify local servers per [Environment](ENVIRONMENT.md).

## Evaluation

```bash
DATA="$HOME/EIK/AI/DATASETS/UTLE/spanish/ser-humano"
.venv/bin/python -m utle_subtitles.evaluation \
  --events /tmp/utle-file-20261207-010845.jsonl \
  --reference "$DATA/ser-humano.en.srt" --expected-seconds 476.16 \
  --output "/tmp/utle-evaluation-$(date +%Y%m%d-%H%M%S).json"
```

This historical TEST N reproduction uses the amount sent in TEST M, not the actual full WAV duration. For new runs obtain duration from WAV frame count/sample rate. `complete` checks file source and audio sent within 0.5 s of expected duration; `clean_end` requires the complete session-end event. A standalone score can exist without clean end; benchmark ranking requires both plus matching model.

Reward = 100 × (0.65 × quality + 0.20 × coverage + 0.15 × max(0, 1 − max(0,p95)/10)).
Quality is global character n-gram F2 proxy (n=1–6, normalized case/words, whitespace removed), not standard SacreBLEU chrF or semantic accuracy. Coverage is the intersection of unioned final and reference intervals divided by reference duration. Lag is audio_sent minus final end timestamp, not physical wall-clock/display latency. Groups are connected overlap components; group scores are diagnostic, not the global reward. Offset defaults to zero and is manual, not estimated automatically.

## Benchmark

```bash
DATA="$HOME/EIK/AI/DATASETS/UTLE/spanish/ser-humano"
OUT="$HOME/EIK/AI/DATASETS/UTLE/results/experiment-$(date +%Y%m%d-%H%M%S)"
.venv/bin/python -m utle_subtitles.benchmark \
  --audio "$DATA/ser-humano.wav" --reference "$DATA/ser-humano.en.srt" \
  --out "$OUT" --models small medium --thresholds 10 6 3 --repeats 1
```

The runner uses local servers Small 9090 / Medium 9091; it does not launch them. It preserves explicit V5 settings and varies model and same-output threshold. It executes one trial at a time, with timeout duration+90 s. It requires a new output directory and rejects audio >=3850 s because the existing server session limit is 3900 s. It records input hashes, Git HEAD/status, commands, console, event logs, transcript and evaluation for successful trials, errors in results.json, and ranks successful individual trials by reward. It does not aggregate repeats, randomize order, resume automatically, or modify defaults.

For TEST P (proposed) use `--models small --thresholds 1 2 3 4 5 10 --repeats 3` and a fresh output directory. Approx. 144 minutes of audio if full WAV is 480.293 s. Keep machine awake, AC connected and GPU monitoring separate. The benchmark does not measure physical rendering: redirected output is noninteractive. Compare mean/spread and failures per configuration before promotion. Use independent holdout material, split/aligned if longer than server limit.

## V2 priorities (not implemented)

1. Runtime preflight and clear dependency errors; retain raw failure artifacts.
2. Repeated-trial aggregation, random/interleaved ordering, and robust comparisons.
3. Visible/provisional text coverage, dwell, revision and omission metrics; distinguish real display from final history.
4. Reference quality and semantic metric validation; explicit owner approval before model downloads.
5. Server decode/buffer timing, then additional parameters and adaptive search. This V1 is grid search, not reinforcement learning or Bayesian optimization.

See [Benchmarks](BENCHMARKS.md#phase-ii-and-iii--december-7-2026) for measured results and [Status](STATUS.md) for open limitations.
