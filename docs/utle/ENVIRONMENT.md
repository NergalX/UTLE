# UTLE environment and execution guide

Validated on 2026-12-06 on the ThinkPad P16 Gen 2 with Ubuntu 26.04.1 LTS, PipeWire 1.6.2, and NVIDIA driver 595.112.07. The baseline uses the source at `209fc24` directly. The virtual environment contains the 37 packages pinned with hashes in [utle-baseline.txt](../../requirements/utle-baseline.txt). Its direct dependencies are in [utle-baseline.in](../../requirements/utle-baseline.in).

| Component | Installed version |
|---|---|
| Bootstrap and Python | uv 0.13.13, CPython 3.12.16 |
| Inference | Faster-Whisper 1.2.0, CTranslate2 4.9.2, CUDA 12 cuBLAS 12.8.4.1 |
| VAD | ONNX Runtime 1.32.0 on CPU, bundled Silero v5 assets |
| Audio | PyAV 18.0.0, PyAudio 0.2.14, PortAudio Ubuntu packages `19.7.0+git20260206.e1b70d33-0ubuntu1` |
| Networking | websockets 17.4, websocket-client 1.9.2, FastAPI 0.165.2, Uvicorn 0.55.0 |
| Hub and tokenizer | huggingface-hub 0.36.2, tokenizers 0.22.2 |

The Linux x86-64 CTranslate2 wheel uses the installed NVIDIA driver and its own CUDA code. It dynamically loads cuBLAS 12. This build has cuDNN disabled and succeeds without a separate CUDA runtime wheel or system toolkit. The packaged WhisperLive extras, including Torch and OpenVINO, are outside this baseline environment. [CTranslate2 release build](https://github.com/OpenNMT/CTranslate2/blob/v4.9.2/python/tools/prepare_build_environment_linux.sh)

## Reproduce the isolated install

For a fresh setup, run the following from the repository root in Bash. The virtual environment lives under the user’s data directory, with an ignored `.venv` symlink for VS Code. This keeps the bundled Silero model assets physically outside the checkout.

```bash
set -euo pipefail
repo=$(git rev-parse --show-toplevel)
runtime="${XDG_DATA_HOME:-$HOME/.local/share}/utle/209fc24"
export UV_PYTHON_INSTALL_DIR="$runtime/python"
mkdir -p "$runtime/bin" "$runtime/portaudio"

archive="$runtime/uv-x86_64-unknown-linux-gnu.tar.gz"
curl -fsSL https://github.com/astral-sh/uv/releases/download/0.13.13/uv-x86_64-unknown-linux-gnu.tar.gz -o "$archive"
printf '%s  %s\n' f5721ccf97321af0b405ca7d615a830a332848e3dfb293bcd93e95c829ab37a9 "$archive" | sha256sum -c
tar -xzf "$archive" --strip-components=1 -C "$runtime/bin" uv-x86_64-unknown-linux-gnu/uv
uv="$runtime/bin/uv"
"$uv" python install --no-bin 3.12.16
"$uv" venv --python 3.12.16 "$runtime/venv"
ln -sT "$runtime/venv" "$repo/.venv"

pa_version=19.7.0+git20260206.e1b70d33-0ubuntu1
(
  cd "$runtime/portaudio"
  apt download "libportaudio2=$pa_version" "portaudio19-dev=$pa_version"
  printf '%s  %s\n' \
    2c6290fe3730f63569a0f3ee4b24ffcaede479611af608f5f9f643336e0df16d "libportaudio2_${pa_version}_amd64.deb" \
    8fef7921f47cee6e627ba02a767ff45b8c5ded19b65d5b2e9ccb3d0b002a36ef "portaudio19-dev_${pa_version}_amd64.deb" | sha256sum -c
  dpkg-deb -x "libportaudio2_${pa_version}_amd64.deb" .
  dpkg-deb -x "portaudio19-dev_${pa_version}_amd64.deb" .
)

pa="$runtime/portaudio/usr"
export CPPFLAGS="-I$pa/include"
export LDFLAGS="-L$pa/lib/x86_64-linux-gnu"
export LD_LIBRARY_PATH="$pa/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
printf '%s\n' 'setuptools==80.9.0' 'wheel==0.45.1' > "$runtime/pyaudio-build.txt"
"$uv" pip sync --python "$repo/.venv/bin/python" --require-hashes \
  --build-constraint "$runtime/pyaudio-build.txt" "$repo/requirements/utle-baseline.txt"
"$uv" pip check --python "$repo/.venv/bin/python"
```

To regenerate the lock when changing a dependency, use `uv pip compile --python .venv/bin/python --generate-hashes --build-constraint "$runtime/pyaudio-build.txt" --no-header requirements/utle-baseline.in -o requirements/utle-baseline.txt`.

## Model storage

The approved model is [Systran/faster-whisper-small at 536b066](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120), multilingual Whisper Small in CTranslate2 format. The four files total 486,212,372 bytes and occupy about 464 MiB. They reside under `$HF_HUB_CACHE/models--Systran--faster-whisper-small/snapshots/536b0662742c02347bc0e980a01041f333bce120`, with snapshot links into the hub’s blobs directory. The repository and model filesystem had 291 GiB available after installation.

Use the exports from the [master specification](../UTLE_PROJECT_SPEC.md) if the launch shell does not inherit the centralized cache variables. The VS Code integrated Bash terminal and Codex process inherited them. The VS Code GUI parent process had no cache variables in its initial environment.

Verify disk space and the effective destination before a download, and reuse this snapshot when available. For an approved installation into an empty cache:

```bash
df -h "${HF_HUB_CACHE:?Set HF_HUB_CACHE first}"
HF_HUB_OFFLINE=0 HF_HUB_DISABLE_XET=1 .venv/bin/hf download \
  Systran/faster-whisper-small config.json model.bin tokenizer.json vocabulary.txt \
  --revision 536b0662742c02347bc0e980a01041f333bce120 --cache-dir "$HF_HUB_CACHE"
```

Confirm the resolved blobs are under the centralized root. The expected SHA-256 for `model.bin` is `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671`. Allow about 3 GiB for setup and cache staging. Further model downloads require owner approval.

The owner also approved [multilingual Systran/faster-whisper-medium at 08e178d](https://huggingface.co/Systran/faster-whisper-medium/tree/08e178d48790749d25932bbc082711ddcfdfbc4f) for comparison. The MIT-licensed CTranslate2 snapshot contains four verified files totaling 1,530,571,735 bytes (1.53 GB) and occupies about 1.43 GiB. It is under `$HF_HUB_CACHE/models--Systran--faster-whisper-medium/snapshots/08e178d48790749d25932bbc082711ddcfdfbc4f`. The `model.bin` SHA-256 is `9b45e1009dcc4ab601eff815b61d80e60ce3fd8c74c1a14f4a282258286b51ae`. Set `UTLE_MODEL_DIR` to this snapshot for a Medium session. Use `--lang es --translate` for native Spanish-to-English translation.

## Start the local baseline

In each new Bash terminal, set the paths from the checkout before starting a server or client:

```bash
repo=$(git rev-parse --show-toplevel)
runtime="${XDG_DATA_HOME:-$HOME/.local/share}/utle/209fc24"
py="$repo/.venv/bin/python"
site_packages=$("$py" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
export LD_LIBRARY_PATH="$site_packages/nvidia/cublas/lib:$runtime/portaudio/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export HF_HUB_OFFLINE=1 OMP_NUM_THREADS=1
export UTLE_MODEL_DIR="${HF_HUB_CACHE:?Set HF_HUB_CACHE first}/models--Systran--faster-whisper-small/snapshots/536b0662742c02347bc0e980a01041f333bce120"
```

Start the server from the repository root. It verifies the model files and CUDA FP16 before opening the loopback listener. Check with `ss -ltnp 'sport = :9090'`.

```bash
"$py" - <<'PY'
import ctypes
import os
from pathlib import Path

from whisper_live.backend.faster_whisper_backend import select_device_and_compute_type
from whisper_live.server import TranscriptionServer

model = Path(os.environ["UTLE_MODEL_DIR"]).resolve(strict=True)
for name in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"):
    (model / name).resolve(strict=True)
ctypes.CDLL("libcublas.so.12")
ctypes.CDLL("libcublasLt.so.12")
if select_device_and_compute_type() != ("cuda", "float16"):
    raise SystemExit("CUDA FP16 is required for this baseline")
try:
    TranscriptionServer().run(
        "127.0.0.1", port=9090, backend="faster_whisper",
        faster_whisper_custom_model_path=str(model),
        max_clients=1, max_connection_time=3900,
        enable_rest=False, metrics_port=0,
    )
except KeyboardInterrupt:
    print("WhisperLive server stopped.")
PY
```

Use a private scratch directory for each client pass because the CLI writes `output.srt`. Omit the recording flag to avoid saving microphone audio.

```bash
wl_client() (
  cd "$(mktemp -d)" || exit
  "$py" "$repo/run_client.py" --server 127.0.0.1 --model small "$@"
)

wl_client --lang en --mute_audio_playback --files "$repo/assets/jfk.flac"
wl_client --lang el --mute_audio_playback --files "$greek_clip"
wl_client --lang el --translate --mute_audio_playback --files "$greek_clip"
wl_client --lang el
wl_client --lang el --translate
```

Use the Python client for automatic source-language detection. Run from the checkout with `PYTHONPATH="$repo"` if working in a scratch directory:

```bash
(
  cd "$(mktemp -d)" || exit
  PYTHONPATH="$repo" "$py" -c \
    'from whisper_live.client import TranscriptionClient; TranscriptionClient("127.0.0.1", 9090, lang=None, model="small")()'
)
```

Use `nvidia-smi --query-compute-apps=pid,used_memory --format=csv` during decoding to confirm GPU activity for the server PID. See [Benchmarks](BENCHMARKS.md) for the offline file test and its fixture.

## Historical cinematic and rolling subtitle commands

With the local model server running, start [run_subtitles.py](../../run_subtitles.py) in a separate terminal. Use the client environment exports above for PyAudio. This example connects to the pinned Small server and uses Spanish input. Set `--lang el` for Greek.

```bash
"$py" "$repo/run_subtitles.py" --port 9090 --model small --lang es --adaptive --presentation-stats
```

With `--adaptive` the cinematic client presents finalized translations in two stable rows with at most 42 characters per row, or fewer for a narrow terminal. The default duration is the cue's character count divided by 17, limited to one through seven seconds. Each cue is replaced in one redraw or cleared when the queue is empty. Finalization adds some delay before a cue becomes eligible for display.

`--adaptive` uses the normal 17 CPS pace, 20 CPS under backlog, and up to 23 CPS for catch-up. Set the pace with `--target-cps`, `--busy-cps`, and `--catch-up-cps`, and the backlog triggers with `--busy-after-seconds` and `--catch-up-after-seconds`. The defaults are 1.5 and 3 seconds. The triggers use the elapsed wait of the next cue or the remaining queue's projected reading time at the normal pace, whichever is longer. `--latency-budget-seconds` defaults to three seconds and sets the threshold for counting late cues in the exit summary.

`--same-output-threshold` configures the WhisperLive trailing phrase repetition threshold. The default is 10. Lower values can release a phrase earlier, with less context for translation. [Spanish latency comparison](BENCHMARKS.md#spanish-subtitle-latency-tuning)

Use `--target-cps`, `--line-width`, `--max-lines`, `--min-duration`, and `--max-duration` to adjust cue presentation. Keep the terminal at least as wide as when the client starts. `--max-backlog-seconds` sets the overload threshold in seconds of waiting captions. The default `--overload-policy preserve` keeps all finalized dialogue and reports overload in the exit summary. `--overload-policy drop-oldest` bounds waiting playback by dropping the oldest pending cues, reports the dropped cue and character counts, and leaves the visible cue in place for its full duration. With that policy, set the backlog limit at least as high as the maximum cue duration. `--presentation-stats` prints the summary even without overload. Press Ctrl+C to exit and discard any still-queued cues.

For the previous per-word display, pass `--max-caption-seconds 2`. The temporary subtitle file is removed on exit in either mode.

## Current daily launch (existing installation)

Run in Bash (GNOME Terminal or VS Code). Do not recreate a working environment. Initialize each new shell:

```bash
cd ~/EIK/GIT/UTLE
runtime="${XDG_DATA_HOME:-$HOME/.local/share}/utle/209fc24"
py="$PWD/.venv/bin/python"
site_packages=$("$py" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
export LD_LIBRARY_PATH="$site_packages/nvidia/cublas/lib:$runtime/portaudio/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export AI_MODELS_HOME="$HOME/EIK/AI/MODELS"
export HF_HOME="$AI_MODELS_HOME/huggingface"
export HF_HUB_CACHE="$HF_HOME/hub"
export HF_HUB_OFFLINE=1
"$py" -c 'import pyaudio; print("PyAudio OK")'
ss -ltnp | grep -E ':9090|:9091'
```

Small is on 9090; Medium on 9091. For Medium startup use the same verified Python server block above with `port=9091` and `UTLE_MODEL_DIR` pointing to the Medium snapshot. Verify actual model config, not just listening ports. Keep one trial at a time. Do not restart functioning servers unnecessarily.

### Golden progressive microphone

```bash
"$py" run_subtitles.py --port 9090 --model small --lang es --source mic \
  --mode progressive --agreement 2 --context-seconds 7 --silence-seconds 5 \
  --reading-min-seconds 2.5 --target-cps 14 --same-output-threshold 10 \
  --presentation-stats --transcript "/tmp/utle-mic-$(date +%Y%m%d-%H%M%S).txt"
```

For system audio use `--source system` instead of `--source mic`; optional `--audio-device SINK_OR_MONITOR`. Requires FFmpeg and pactl (pulseaudio-utils) on PipeWire. Start playback after readiness. For WAV use `--source file --audio-file "$DATA/ser-humano.wav"`; uncompressed PCM16 mono 16000 Hz. Optional `--events-jsonl NEW_PATH` for all modes. Output files must not already exist. Use an interactive terminal for visual evaluation; the non-TTY warning mentions VS Code but GNOME Terminal also works.

### Regression tests and benchmark

```bash
"$py" -m unittest discover -s tests -p 'test_subtitle*.py' -q
"$py" -m unittest tests.test_utle_audio_source tests.test_utle_evaluation -v
```

91 tests expected for the archived working tree; pytest is not required. See [Phase III](PHASE_III.md) for evaluation and full benchmark commands.

### Troubleshooting

`ImportError: libportaudio.so.2` means the loader cannot find the local runtime. Use the exports above; verify with `ldd .venv/lib/python3.12/site-packages/pyaudio/_portaudio*.so`. No global reinstall was required in TEST O. ALSA/JACK messages during initialization did not prevent TEST L; investigate if readiness or capture fails. Check trial console logs and results.json for empty rankings. A normal WebSocket 1000 closure may be labeled ERROR.
