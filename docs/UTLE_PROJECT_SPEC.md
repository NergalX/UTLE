# UTLE project specification

**Revision 3 · 2026-12-06**

## Objective

UTLE (Universal Translator Local Engine) is a local, low-latency application for speech transcription and translation. The first practical use case is Greek dialogue from *Sasmos* with near-real-time English subtitles. Validate the existing Collabora/WhisperLive fork on the workstation first. Preserve its streaming, ASR, buffering, and VAD implementations. Use local inference throughout.

## Repository and working practice

| Item | Configuration |
|---|---|
| Local checkout | `~/EIK/GIT/UTLE` |
| Origin | `git@github.com:NergalX/UTLE.git` |
| Upstream | `https://github.com/collabora/WhisperLive.git` |
| Development | `utle-development`, tracking `origin/utle-development` |
| Reference branch | `main` |
| Verified baseline | `209fc24911415930d166d3b405065f97b0f9b5ad`, WhisperLive `0.11.0` |
| Development tools | VS Code and Codex. Claude Code may independently review when requested. |

Use the existing checkout and develop on `utle-development` or an approved feature branch. Preserve upstream history, code, documentation, and license notices. Obtain explicit approval before pushing, merging to `main`, synchronizing upstream, or performing destructive Git operations. Keep changes small and avoid concurrent edits to the same files by multiple agents.

Prefer simple, incremental work that reuses existing components, keeps concerns separate, and preserves a working baseline. Measure before optimizing. Record the versions, fixtures, and commands needed to reproduce results.

## Target workstation

| Component | Initial verified configuration |
|---|---|
| Machine | Lenovo ThinkPad P16 Gen 2 |
| OS and desktop | Ubuntu 26.04.1 LTS, GNOME on Wayland, PipeWire 1.6.2 |
| CPU | Intel Core i9-13950HX, 24 physical cores, 32 logical processors |
| Memory | 45 GiB usable RAM, about 38 GiB initially available, 20 GiB swap |
| GPU | NVIDIA RTX 2000 Ada Generation Laptop, compute capability 8.9 |
| VRAM and power | 8,188 MiB dedicated VRAM, 12 MiB observed before testing, 50 W enforced limit |
| Driver | 595.112.07, reports CUDA driver support through 13.2 |
| Storage | 931.5 GiB NVMe, 472 GiB EXT4 filesystem, about 293 GiB initially free |
| System Python | 3.14.4 |

The driver supplies `libcuda.so.1`. Initial inspection found no `nvcc`, system toolkit, or loader-visible CUDA runtime, cuBLAS, or cuDNN. The baseline uses isolated CPython 3.12 and a CUDA 12 cuBLAS wheel. The selected Linux CTranslate2 build supplies its CUDA code and uses the existing driver. Recheck relevant hardware and free resources at each benchmark. Use the existing driver and system Python. Obtain approval for system-wide package installs or OS changes. A failed CUDA or FP16 preflight stops the baseline. See [Environment](utle/ENVIRONMENT.md) for validated versions and commands.

## Model storage and download approval

The centralized model root on this workstation is `/home/eik/EIK/AI/MODELS`. Select it through environment variables and keep weights physically outside the checkout. In this workstation’s Bash environment:

```bash
export AI_MODELS_HOME="$HOME/EIK/AI/MODELS"
export HF_HOME="$AI_MODELS_HOME/huggingface"
export HF_HUB_CACHE="$HF_HOME/hub"
```

Keep Hugging Face snapshots under `huggingface/hub`. The existing `whisper`, `ollama`, `translation`, `tts`, and `custom` directories can hold future approved assets. Verify the launch process inherits the cache variables. Resolve the effective physical destination and check disk space before each installation. Reuse compatible cached weights, document the identifier, revision, format, location, and disk usage, then verify the final files.

Obtain explicit owner approval before downloading any model. Approved snapshots are multilingual `Systran/faster-whisper-small` for the baseline and multilingual `Systran/faster-whisper-medium` for comparison. See [Environment](utle/ENVIRONMENT.md) for revisions and cache paths. Faster-Whisper’s bundled Silero v5 ONNX assets stay in the external virtual environment. The separate TensorRT VAD downloader, optional diarization, and SMALL100 translation path are outside this validation. Load pinned local snapshots and verify inference offline. Verify software and model licenses separately before distribution or commercialization.

## Native baseline

```text
Microphone or authorized test file → existing WhisperLive client → local WebSocket
→ existing audio buffer and VAD → Faster-Whisper / CTranslate2 (CUDA)
→ original-language transcription or native English translation → terminal
```

Validate continuous microphone input, explicit and automatic source language, original-language transcription, speech-to-English translation, terminal output, and offline CUDA FP16. Use separate sessions for each task. Whisper native translation produces English output. The server Python API accepts a loopback host. The checked-out server CLI binds to all interfaces. The client CLI supports explicit language and translation. Its Python API supports auto-detection through `lang=None`. Confirm listening addresses before sending audio, with REST and metrics disabled for initial testing. See [Architecture](utle/ARCHITECTURE.md) for the verified source paths.

For live English subtitles, the terminal client uses the [subtitle presentation specification](UTLE_SUBTITLE_PRESENTATION_SPEC.md). It presents finalized translations as stable cues with up to two rows and 42 characters per row. The default aims for 17 characters per second and preserves dialogue during overload. Adaptive pacing temporarily increases the speed of queued cues within the specification's limits. See [Environment](utle/ENVIRONMENT.md#watch-live-english-subtitles) for launch and configuration.

| Multilingual model | Role |
|---|---|
| Small | Initial functional baseline, CUDA FP16 |
| Medium | Approved quality and latency comparison on CUDA FP16 |
| Large-v3 | Future higher-quality comparison |
| Large-v3-turbo | Future transcription-only evaluation |

Use multilingual weights for native translation. Defer additional models, INT8/FP16 comparison, simultaneous original and English output, system capture, text translation, GUI, and TTS to the milestones below.

## Measurements and acceptance

Use identical authorized audio across comparisons. Include clear speech, silence, Greek dialogue with background sound, and additional language samples as appropriate. Track input identity and duration, commit, hardware, model and compute type, dependencies, language, VAD, buffers, warm-up, and steady state. Keep private and copyrighted fixtures and transcripts out of Git.

| Metric | Measurement |
|---|---|
| End-to-end delay | Capture to partial and finalized display, including buffering. Report median and p95. |
| Inference and throughput | Time actual decoding through result consumption. Calculate RTF as inference time divided by processed audio duration. Measure sustained throughput separately for overlapping windows. |
| Resources | CPU/GPU utilization, peak RAM and VRAM, model loading time. |
| Continuity | Queue depth, backlog, audio loss or duplication, segment revisions, crashes, and shutdown behavior. |
| Quality | Compute transcription accuracy using references where available. Review native English translation against the corresponding speech or a reference translation. |

The engineering targets are sustained RTF below 1, no growing backlog, subtitle end-to-end delay of 1–2 seconds median and under three seconds p95, 60 minutes of stable operation, offline inference, and clean shutdown. Record measured results and outstanding checks in [Benchmarks](utle/BENCHMARKS.md) and [Status](utle/STATUS.md). Model-size comparisons belong to V0.2.

## Roadmap

| Milestone | Deliverable |
|---|---|
| V0.0 | Read-only assessment, isolated environment, and local server/client validation. |
| V0.1 | Native Whisper Small microphone transcription and English translation, with explicit and automatic source language. |
| V0.2 | Reproducible benchmarks for model and compute-type comparisons after separate approval for additional weights. |
| V0.3 | Thin UTLE adapter for configuration, structured events, and metrics over existing WhisperLive functionality. |
| V0.4 | PipeWire system and per-application audio capture alongside the microphone. |
| V0.5 | Evaluate existing SMALL100/M2M100 integration first. Add independent source/destination selection and measure translation quality and latency. Prefer original-language ASR followed by direct source-to-target translation where supported. Measure CPU/GPU contention and error propagation. |
| V0.6 | PySide6/Qt interface with original, translated, and dual modes, floating subtitles, font size and transparency controls, and GNOME/Wayland validation. |
| V1.0 | Reproducible, installable offline application with stable streaming, configurable sources and models, and optional text and subtitle export. |
| V2.0 | Optional TTS, speech-to-speech, bidirectional conversations, and additional platforms and accelerators. |

Keep capture, inference, translation, presentation, and metrics separable as the project evolves. Use bounded queues and avoid blocking audio callbacks when introducing future integrations.
