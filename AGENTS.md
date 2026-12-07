# UTLE repository instructions

- Read [the master project specification](docs/UTLE_PROJECT_SPEC.md) and [current status](docs/utle/STATUS.md) before work. The master defines scope, model storage and approvals, and the roadmap.
- Use the existing checkout on `utle-development` or an approved feature branch. Preserve the upstream history, source, documentation, and license notices. Obtain explicit owner approval for remote pushes, merges into `main`, upstream synchronization, and destructive Git operations.
- Reuse the WhisperLive audio and inference pipeline. Keep changes small and scoped to the active milestone. Measure before tuning or replacing existing behavior.
- Keep models, virtual environments, private recordings, transcripts, secrets, logs, and temporary files out of Git. Obtain explicit approval for each model download and for system-wide package or OS changes.
- For baseline runs use the [verified environment](docs/utle/ENVIRONMENT.md), a loopback listener, the pinned external Small snapshot, and CUDA FP16 preflight. Treat CPU or FP32 selection as a startup failure for the baseline.
- Record actual tests and measured results in the UTLE docs. The owner may delegate implementation to Codex or ChatGPT; Claude Code can review when requested. No simultaneous edits to the same files.

- Read [architecture](docs/utle/ARCHITECTURE.md), [environment](docs/utle/ENVIRONMENT.md), [Phase III](docs/utle/PHASE_III.md) and [benchmarks](docs/utle/BENCHMARKS.md) before changing capture, inference or evaluation.
- Preserve `utle-v5-golden-baseline` and exact golden flags. Small T3 is experimental; do not promote it or change default threshold 10 without owner approval and repeated/holdout/visual validation.
- Use the existing `.venv` and initialize loader paths in every fresh shell. Run the 91 targeted unittest tests; record actual outcomes and distinguish unit tests from integration. Never claim an unexecuted test passed.
- Treat reward as a provisional proxy; distinguish audio-clock lag from physical visual latency. Keep trial artifacts outside Git and preserve manifests. Do not fabricate statistics from missing logs.
- Update STATUS and relevant specifications when behavior changes. Historical iteration notes and upstream docs are not current launch instructions.
