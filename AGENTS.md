# UTLE repository instructions

- Read [the master project specification](docs/UTLE_PROJECT_SPEC.md) and [current status](docs/utle/STATUS.md) before work. The master defines scope, model storage and approvals, and the roadmap.
- Use the existing checkout on `utle-development` or an approved feature branch. Preserve the upstream history, source, documentation, and license notices. Obtain explicit owner approval for remote pushes, merges into `main`, upstream synchronization, and destructive Git operations.
- Reuse the WhisperLive audio and inference pipeline. Keep changes small and scoped to the active milestone. Measure before tuning or replacing existing behavior.
- Keep models, virtual environments, private recordings, transcripts, secrets, logs, and temporary files out of Git. Obtain explicit approval for each model download and for system-wide package or OS changes.
- For baseline runs use the [verified environment](docs/utle/ENVIRONMENT.md), a loopback listener, the pinned external Small snapshot, and CUDA FP16 preflight. Treat CPU or FP32 selection as a startup failure for the baseline.
- Record actual tests and measured results in the UTLE docs. Codex owns implementation. Claude Code can review when requested, with no simultaneous edits to the same files.
