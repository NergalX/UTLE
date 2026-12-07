# UTLE status

**2026-12-06 · Development branch `utle-development` · Upstream baseline `209fc24`**

V0.0 Phase A verified the checkout, workstation, audio devices, model cache, and dependency requirements. Phase B installed the isolated environment, verified the pinned multilingual Small model and CUDA FP16, and ran the unmodified WhisperLive server and client. The [environment guide](ENVIRONMENT.md) records the install and launch commands. The [smoke results](BENCHMARKS.md) contain the fixture, timings, and observed limitations.

- Verified offline English and explicit Greek file transcription, native English output, and short capture through the default microphone. A targeted subset of 179 upstream unit tests passed.
- The first streaming language decision can be wrong on short initial audio. The full clip was recognized as Greek in direct inference, and a trimmed version was recognized as Greek in streaming. Validate explicit Greek and auto-detect separately on live speech.
- Native English output contained semantic errors on the short Greek fixture. Test on authorized speech representative of *Sasmos* before evaluating quality.
- The approved Medium snapshot passed offline CUDA FP16 Spanish-to-English decoding and a stock-client Spanish file test. It preserved meaning more consistently than Small across two readings of the same Spanish article. The owner reported acceptable English during a live Spanish microphone check. [Spanish smoke comparison](BENCHMARKS.md#spanish-to-english-small-and-medium-smoke-comparison)
- The terminal subtitle client schedules stable, two-line cues from finalized translation. Offline Spanish and Greek replay verified wrapping, cue stability, text preservation, and explicit overload handling. The three-second latency target remains open. The previous per-word display remains available through `--max-caption-seconds`. [Live subtitle command](ENVIRONMENT.md#watch-live-english-subtitles), [Presentation measurements](BENCHMARKS.md#subtitle-presentation-engine-validation)
- Adaptive pacing reduced p95 audio-end-to-display latency from 7.33 to 6.74 seconds on normal Spanish replay and from 11.55 to 8.58 seconds on rapid Spanish replay. All finalized text in each run displayed. The normal Spanish median increased from 3.51 to 3.93 seconds. The repeated-phrase threshold remains 10, and stable partial phrases are evaluated in the benchmark only. The 1–2 second median and under-three-second p95 objectives remain open. [Stage timings](BENCHMARKS.md#spanish-subtitle-latency-tuning)
- Stock microphone Ctrl+C closed the client successfully in the direct-signal test. Spoken last-segment delivery and a 60-minute session remain unverified.

The next milestone is V0.1 validation with continuous spoken input. Follow the [master specification](../UTLE_PROJECT_SPEC.md) for acceptance targets and later work. Further model downloads require separate approval.
