# UTLE project specification

**Revision 4 · 2026-12-07**

## Objective

UTLE (Universal Translator Local Engine) is a local, low-latency application for speech transcription and translation. The initial engineering and optimization language is Spanish-to-English; the first intended end-user use case is Greek dialogue from *Sasmos* with near-real-time English subtitles. Preserve its streaming, ASR, buffering, and VAD implementations. Use local inference throughout.

## Repository and working practice

| Item | Configuration |
|---|---|
| Local checkout | `~/EIK/GIT/UTLE` |
| Origin | `git@github.com:NergalX/UTLE.git` |
| Upstream | `https://github.com/collabora/WhisperLive.git` |
| Development | `utle-development`, tracking `origin/utle-development` |
| Reference branch | `main` |
| Verified baseline | `209fc24911415930d166d3b405065f97b0f9b5ad`, WhisperLive `0.11.0` |
| Development tools | VS Code, Codex and ChatGPT-assisted development. Claude Code may independently review when requested. |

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
| VRAM and power | 8,188 MiB dedicated VRAM, 12 MiB observed before testing, 50 W initially reported limit; recheck power configuration before comparisons |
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

## Current scope and architecture

See [Architecture](utle/ARCHITECTURE.md) and [Status](utle/STATUS.md) for implementation and validation evidence.

```text
Microphone / PipeWire output monitor / paced PCM WAV
 → existing WhisperLive client and loopback WebSocket
 → existing server buffering, VAD and Faster-Whisper CUDA FP16
 → native English translation snapshots
 → final-segment adapter + progressive terminal presentation
 → optional finalized transcript and JSONL events
 → offline reference evaluator → sequential parameter sweep/ranking
```

Native Whisper translation targets English only. The stock client also supports original-language transcription; UTLE's subtitle CLI requests translation. Explicit Spanish is the principal validated live language; Greek smoke tests are not production-quality validation. Independent target languages, dual subtitles, per-application capture, GUI, speech output and autonomous learned optimization remain future work. Do not infer validation of inherited upstream features from their presence in the fork.

## Acceptance and experimental practice

- Preserve the [V5 GOLDEN](utle/GOLDEN_BASELINE_V5.md) tag and its exact explicit presentation flags. The CLI's defaults are not the golden configuration.
- Engineering targets: 1–2 s median and below 3 s p95 actual audio-end-to-display latency; sustained real-time processing without growing backlog; 60-minute stable offline operation and clean shutdown. These are targets, not completed acceptance criteria.
- Distinguish audio-clock final lag, presenter acceptance, first provisional preview and actual paint/readability. A redirected benchmark has no visual frames.
- Track audio/reference identity and duration, model snapshot, compute type, Git state, parameters, quality, coverage, stability, queue, GPU and shutdown. Use authorized fixtures outside Git.
- The V1 reward is a provisional text/coverage/latency score, not semantic accuracy. Compare repeated trials and independent holdout material before promoting configurations. [Evaluation protocol](utle/PHASE_III.md).
- Small T3 leads TEST O (84.32 reward, p95 3.15 s), but the current threshold default remains 10. Verify visual coverage and replicate before promotion.

## Roadmap

| Phase | Status / scope |
|---|---|
| I — baseline and presentation | Implemented; isolated offline CUDA baseline, progressive V1–V5; V5 golden user-validated. |
| II — capture and logging | Implemented; microphone, default/selected output monitor, paced PCM WAV, transcripts and JSONL. System and WAV validated in Spanish. |
| III V1 — evaluation | Implemented and validated: reference SRT scoring, sequential model/threshold sweep, six successful TEST O trials. |
| III V2 — refinement | Planned: repeated TEST P, statistical aggregation, robust preflight, actual visible text instrumentation, semantic scoring and server timing. |
| IV — language validation | Planned: independent Spanish holdout, representative Greek dialogue, explicit vs automatic source language. |
| V — application | Planned: floating Wayland-compatible GUI, source controls, packaging, optional separate text translation/dual subtitles. |
| Later | Approved additional models/compute types, Bayesian search or learning, per-app audio routing, TTS, other platforms. |

Earlier V0.x milestones are superseded by the phase labels above; historical measurements remain in [Benchmarks](utle/BENCHMARKS.md).
