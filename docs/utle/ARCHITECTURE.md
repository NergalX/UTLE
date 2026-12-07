# WhisperLive architecture at the UTLE baseline

The baseline is WhisperLive 0.11.0 at `209fc24`. UTLE currently uses the checkout’s server and client APIs and the stock client CLI.

| Component | Current behavior |
|---|---|
| [Client](../../whisper_live/client.py) | `TranscriptionClient` opens the default microphone through PyAudio, tries 16 kHz mono, and resamples from the device’s default rate on an unsupported-rate error. File mode decodes and resamples with PyAV. The client sends a JSON session request and streams binary float32 PCM over WebSocket. |
| [Server](../../whisper_live/server.py) | `TranscriptionServer.run(host, ...)` binds WebSocket and any enabled REST or metrics listener to the supplied address. The stock [CLI](../../run_server.py) passes `0.0.0.0`. Baseline uses `127.0.0.1`, one client, and disabled REST and metrics. |
| [Streaming backend](../../whisper_live/backend/base.py) | Buffers audio per session, starts inference when at least one second is available, and exchanges partial and finalized segment JSON. The buffer trims 30 seconds when it exceeds 45 seconds. Keep the client connection limit above the planned run length. |
| [Faster-Whisper backend](../../whisper_live/backend/faster_whisper_backend.py) | Loads the existing CTranslate2 model for the requested task and language. The baseline launch checks for CUDA FP16 before listening. The backend itself can select CPU INT8 when no CUDA device is present. |
| [Faster-Whisper transcriber](../../whisper_live/transcriber/transcriber_faster_whisper.py) | Uses Faster-Whisper’s bundled Silero v5 ONNX encoder and decoder through CPU ONNX Runtime. CTranslate2 performs Whisper language detection and inference. Native `translate` selects English output. With `lang=None`, the streaming backend accepts a detected language over 0.5 confidence and keeps it for that session. |
| [Output and finalization](../../whisper_live/client.py) | Renders terminal text and writes SRT. The microphone Ctrl+C handler closes the socket directly. `StreamingTranscriptionClient.close()` uses `END_OF_AUDIO` and waits for server finalization. Test tail delivery before accepting microphone shutdown behavior. |

The client CLI defaults to English and offers `--lang el` and `--translate`. Use the Python client with `lang=None` for auto-detection. Loading the full pinned Small snapshot supplies `tokenizer.json` and avoids a fallback Hugging Face request for a Whisper Tiny tokenizer. The server’s `cache_path` configures output for conversion of Hugging Face models to CTranslate2 format. Standard aliases use the Hugging Face hub cache.

The [optional translation worker](../../whisper_live/backend/translation_backend.py) uses `alirezamsh/small100` with an M2M100 model class and queues finalized source segments. The client enables this with `--enable_translation` and `--target_language`. A failed load or decode can return the source text. The [standalone VAD downloader](../../whisper_live/vad.py) used by TensorRT fetches a different Silero ONNX asset into `~/.cache/whisper-live/`. TensorRT, OpenVINO, SMALL100, diarization, and batched inference are outside the baseline run.

## Subtitle presentation

The earlier terminal client displayed the trailing partial segment immediately. Its per-word timers could remove words mid-sentence, and keeping only the last two wrapped lines could discard the beginning of a translation. Revisions caused frequent redraws, and overlapping updates could carry earlier text into a later display.

- [WhisperLive adapter](../../utle_subtitles/whisper.py) reads finalized segments from each WebSocket snapshot and deduplicates echoed intervals. It holds a trailing hypothesis for normal end of stream only. Repeated speech at a different audio interval can still appear.
- [Segmenter](../../utle_subtitles/segmenter.py) prefers sentence and clause boundaries, wraps at word boundaries, and splits long text into complete cues. A segmentation worker processes finalized text independently from the WebSocket callback and renderer. The scheduler uses source timestamps and estimates the intermediate boundaries of split cues from their relative lengths.
- [Presentation queue](../../utle_subtitles/presentation.py) uses a monotonic clock. Its worker renders outside the queue lock. Adaptive pacing sets the next cue's duration from its wait and the projected reading time remaining in the queue. Each cue stays visible for its full interval. The worker then draws the next cue or clears the display in one operation. The queue records backlog, latency, and overload.
- [Latency trace](../../whisper_live/backend/latency.py) optionally annotates finalized segments with the timing of decoder passes and finalization. Local replay combines the trace with packet timing and the terminal presentation events. The model and inference settings are shared with the baseline.
- [Terminal client](../../run_subtitles.py) wires these components into the existing microphone and translation path. The `--max-caption-seconds` option selects the previous per-word display for compatibility.
