# UTLE — Subtitle Presentation Engine

## Historical cinematic design (still supported)

The rules below apply to cinematic mode, not the current progressive golden mode. See the current progressive contract at the end.

## Objective
Present stable, readable, cinema-style subtitles for live speech translation. Supplement the existing UTLE project specification; reuse the current translation pipeline.

## Architecture
`Translation Engine → Subtitle Segmenter → Presentation Queue → Renderer`

- Keep inference independent of rendering; never block audio capture or translation while displaying subtitles.
- Segment translated text at natural linguistic boundaries. Prefer finalized segments; do not repeatedly rewrite visible text.

## Presentation rules
- Maximum 2 lines, 42 characters per line (configurable). Wrap at word boundaries and avoid splitting grammatical units where possible.
- Target reading speed: 17 characters/second (CPS); normal maximum: 20 CPS, counting spaces and punctuation.
- Optional adaptive pacing uses 17 CPS normally, up to 20 CPS for queued dialogue, and up to 23 CPS temporarily during catch-up. Choose the cue's duration before display. Keep a visible cue stable until that duration ends.
- Target display duration: `clamp(character_count / target_CPS, 1.0, 7.0)` seconds. Split oversized cues; never truncate text silently.
- Display one stable cue at a time. Replace it atomically when its display interval ends and the next cue is ready; clear it when its interval ends if no cue is pending.
- Use a monotonic clock and a FIFO queue. Track source audio timestamps and presentation latency.
- Measure audio packetization and buffering, inference, phrase finalization, cue segmentation, queue wait, and terminal output independently. Target 1–2 seconds median and under three seconds p95 from source audio end to display.
- If incoming dialogue exceeds reading capacity, prefer meaning-preserving condensation only if supported and validated. Otherwise preserve text, report backlog and latency, and do not silently discard dialogue. A configurable overload policy must be explicit; bounded latency and complete readable text cannot always coexist.
- Make reading speed, line length and duration limits configurable. Do not introduce a new AI model or modify the upstream inference engine for this milestone.

## Acceptance tests
- 68 characters: approximately 4 seconds at 17 CPS.
- No mid-display revisions, flickering, duplicated or silently lost text in normal operation.
- No more than two lines per cue; verify wrapping and sentence boundaries.
- Test pauses, rapid dialogue, long sentences and consecutive speakers.
- Measure CPS, cue duration, queue depth and end-to-end latency (median/p95); report overload separately.
- Run Spanish-to-English first, then Greek-to-English. Use deterministic unit tests with a simulated clock and a continuous real-world playback test.

## Implementation instruction
Inspect the existing UTLE code and integrate this as a small independent module, reusing existing components where possible. Document the integration and test results. The numerical defaults above are initial engineering choices inspired by conventional subtitle guidelines, not a claim of compliance with any broadcaster standard. Tune them using measured results.

## Current progressive contract (V5 golden)

The preferred validated live mode is progressive, not cinematic. Raw and rolling modes and the legacy per-word view remain available. Default CLI without an explicit mode is rolling (cinematic if --adaptive). Golden flags: `--mode progressive --agreement 2 --context-seconds 7 --silence-seconds 5 --reading-min-seconds 2.5 --target-cps 14 --same-output-threshold 10`. Default CLI values differ; always pass these explicitly for the reference.

Progressive accepts finalized text immediately and displays agreed provisional prefixes marked `~`; revisions are intentional. Two-row terminal surface, temporal watermark and independent context/idle expiration prevent old text reappearing. Reading grace is soft, not a guaranteed minimum dwell, and new content can displace context. No cinematic reading queue. Full finalized history may be saved independently. Idle is translation progress, not audio VAD. Noninteractive output prints finals only; no physical visual metrics can be derived from it.

Acceptance: preserve historical V5 user preference and regression tests; measure actual visual dwell, provisional-to-final consistency, visible coverage, median and p95 display delay and tail delivery on repeatable fixtures. Small T3 is a candidate only; its reward does not establish better visual presentation. See [Golden](utle/GOLDEN_BASELINE_V5.md), [V5 design](utle/PROGRESSIVE_DISPLAY_V5.md) and [Status](utle/STATUS.md).
