# UTLE V5 - GOLDEN BASELINE

BEST VERSION SO FAR - USER VALIDATED

## Optimal configuration

- Backend: faster_whisper
- Model: small
- Translation: Spanish to English
- Mode: progressive
- Agreement: 2
- Context seconds: 7
- Silence seconds: 5
- Reading minimum seconds: 2.5
- Target CPS: 14

## Experimental results

- First preview from audio start: 1.94s
- First preview from audio end: 150ms
- Median final acceptance latency: 3.11s
- P95 final acceptance latency: 4.79s
- Maximum final acceptance latency: 4.91s
- Presentation queue: 0.00s
- Finalized cues processed: 23/23
- Dropped cues: 0
- Expired draft rows: 0

## User evaluation

Best version by far.
Minimal perceived translation latency.
Best visual presentation and reading experience.

## Development policy

Preserve this version as the golden regression baseline.
Future implementations must not degrade this experience.


## Reference identity and launch

Reported golden tag `utle-v5-golden-baseline`, commit `9cd65cc` (verify against local Git; archive lacks .git). Explicit `--source mic --same-output-threshold 10` for current CLI; all other flags as above. Use [Environment](ENVIRONMENT.md#golden-progressive-microphone) for launch. The experimental Small T3 result in TEST O does not replace this user-validated reference. Preserve the tag and do not rewrite historical measurements.
