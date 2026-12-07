# UTLE benchmarks — historical and current

**2026-12-06 · WhisperLive 0.11.0 at 209fc24 · RTX 2000 Ada Laptop · CUDA FP16**

The baseline used the pinned multilingual Small snapshot and the 37-package [environment lock](../../requirements/utle-baseline.txt). The direct test loaded the checkout’s Faster-Whisper wrapper on CUDA with FP16 and bundled Silero VAD on CPU. OMP threads were set to 1. File and direct inference ran in a Linux network namespace with only loopback and no default routes. The server’s sole TCP listener in that namespace was `127.0.0.1:9090`.

## Fixtures and reproduction

- English connectivity check used the checkout’s [11-second JFK clip](../../assets/jfk.flac).
- Greek checks used the 23.446-second LibriVox reading of UDHR Article 1 by peaceuntoyou, with SHA-256 `00f7a6ef4f2f17c52e9da0da59ab50bf6295ffafa215a55a033ad0c2f8cc6055`. The source is available under a public domain dedication. The streaming auto-detect retry used a 16 kHz mono PCM copy starting at 6 seconds, SHA-256 `98ce05f7ebaf4208f6cb2d4ed4a6e89e9917981ebbd67bbbe7e9514c9d693a8b`. [Fixture and license](https://commons.wikimedia.org/wiki/File:Universal_Declaration_of_Human_Rights_-_grc_-_pi_-_Art1.ogg)
- The initial offline eSpeak NG synthetic clip produced poor translation and a wrong automatic language prediction. The reported timings use the LibriVox recording.

Save the original Greek file outside the repository as `greek-udhr.ogg`. Generate the auto-detect retry fixture with:

```bash
ffmpeg -ss 6 -i greek-udhr.ogg -ar 16000 -ac 1 -c:a pcm_s16le greek-udhr-from-6s.wav
```

Set the environment in [Environment](ENVIRONMENT.md). Start `unshare --user --map-root-user --net bash`, bring up `lo` with `ip link set lo up`, and confirm `ip -brief address` shows only loopback. Run the documented server and file clients in that same shell namespace. For auto-detect on a file, use `TranscriptionClient("127.0.0.1", 9090, lang=None, model="small", mute_audio_playback=True)(path)`. With one client allowed, wait for the server’s `connection closed` log before each subsequent connection. Keep all generated output in a scratch directory.

For the direct test, use `WhisperModel(UTLE_MODEL_DIR, device="cuda", compute_type="float16", local_files_only=True)` from `whisper_live.transcriber.transcriber_faster_whisper`. Decode the source with `faster_whisper.audio.decode_audio(path, sampling_rate=16000)`. Time from the call to `transcribe(audio, task=task, language=language, vad_filter=True)` through consumption of all segments. Use the same model instance and task order shown below.

## Measured results

| Direct decode on the full Greek fixture | Wall time | RTF |
|---|---:|---:|
| Greek transcription, first decode | 1.0499 s | 0.0448 |
| Native English translation | 0.4313 s | 0.0184 |
| Automatic language and transcription, detected Greek at 0.993 | 0.7299 s | 0.0311 |

Model initialization took 2.518 s. RTF uses the decoded audio duration of 23.446 seconds. VAD retained 23.206 seconds. These are single-clip wall times on one process, with differing tasks and first-use costs. The WebSocket server reached **1,072 MiB sampled process VRAM** across its file sessions, queried every 250 ms with `nvidia-smi`.

| Streaming check | Result |
|---|---|
| English file and explicit Greek file | The stock CLI produced expected English and recognizable Greek text. |
| Native English translation | The stock CLI produced English text. It mistranslated the passage about being born free and equal in dignity and rights. Treat this as a functional check with a failed quality example. |
| Automatic language on the full Greek recording | The service accepted Japanese at 0.506 on the first 1.024-second window and retained it for the session. The full-clip direct decode correctly detected Greek. |
| Automatic language on the trimmed Greek recording | The service detected Greek at 0.795 and returned Greek text. |
| Microphone and shutdown | The default PortAudio input opened at 16 kHz mono and delivered 81,920 frames over about 5.12 seconds. The existing CLI sent microphone audio to the local CUDA server. The client exited successfully 0.27 s after direct SIGINT, and the server closed its listener. This test discarded audio and subtitle output. |

The test did not measure capture-to-display latency, sustained RTF, queue depth, drop rate, peak system RAM, long-run stability, or translation quality across a representative sample. The one-hour test and spoken microphone transcription and translation remain pending. The short microphone test did not exercise spoken tail-segment delivery.

## Spanish-to-English Small and Medium smoke comparison

The 2026-12-06 comparison used explicit Spanish (`es`), native `translate`, CUDA FP16, default decode settings, and Silero VAD. The fixtures were two public domain LibriVox readings of UDHR Article 1. Marisela Riveros's 13.993-second clip has SHA-256 `972856c2607a6fa1d02da91536c24ebb1ee0a8b81b213940def5993f8842a39c`. Karen Savage's 11.627-second clip has SHA-256 `133c115382fef462ac0441e5dddf31fd8120b5efb695f3d2f7cb58414289c571`. [Riveros recording](https://commons.wikimedia.org/wiki/File:Universal_Declaration_of_Human_Rights_-_spa_-_mr_-_Art1.ogg), [Savage recording](https://commons.wikimedia.org/wiki/File:Universal_Declaration_of_Human_Rights_-_spn_-_krs_-_Art1.ogg)

Use the pinned snapshots in [Environment](ENVIRONMENT.md) and the direct decode procedure above. Run one warm-up per clip and model, then time five repeats through segment consumption. RTF below uses median decode time divided by full clip duration. Both models ran in a loopback-only network namespace with their actual device and compute type checked. The small repeat count makes these rough decode-time estimates.

| Model | Clip | Median | p95 | RTF |
|---|---|---:|---:|---:|
| Small | Riveros | 0.284 s | 0.305 s | 0.020 |
| Small | Savage | 0.245 s | 0.247 s | 0.021 |
| Medium | Riveros | 0.573 s | 0.581 s | 0.041 |
| Medium | Savage | 0.482 s | 0.482 s | 0.041 |

Medium preserved the meaning of both readings with some awkward phrasing. Small garbled the final clause in the Savage reading. Medium also produced recognizable English through the stock WebSocket client using `--lang es --translate` on the Riveros clip. The timings in the table measure direct inference. Live microphone translation quality and capture-to-display latency remain open.

### Terminal caption expiry

The previous per-word client, available in legacy mode, was tested in a loopback-only namespace with the Medium server. It received the Riveros clip, five seconds of silence, and the last 5.627 seconds of the Savage clip through a simulated microphone at 16 kHz and 4,096 samples per packet. With the two-second word limit, the client stayed within two rows, went blank during the gap, resumed on the second clip, and cleared again while the simulated microphone was running. Late server revisions left the display blank.

## Subtitle presentation engine validation

**2026-12-06 · WhisperLive `209fc24` · pinned multilingual Small · RTX 2000 Ada Laptop · CUDA FP16**

[The replay script](../../scripts/benchmark_subtitles.py) feeds 16 kHz mono audio to the existing WebSocket client in 4,096-sample packets paced at audio speed. It runs Spanish first with both LibriVox speakers separated by five seconds of silence. It then runs the two Spanish clips back to back at 1.7× speech speed before running the Greek fixture. Audio, translations, and logs remain local. The test server ran in a loopback-only namespace with no default routes.

With the pinned Small server and unchanged environment from [Environment](ENVIRONMENT.md), run from the checkout:

```bash
.venv/bin/python -B -m scripts.benchmark_subtitles --port 9090
.venv/bin/python -B -m scripts.benchmark_subtitles --port 9090 --scenario rapid --overload-policy drop-oldest
```

The headless renderer records cue transitions from the same scheduler as the terminal client. Reading speed includes spaces and punctuation. End-to-end latency runs from the source segment's audio end on the paced input clock to display. If a source segment becomes multiple cues, intermediate audio ends are estimated from cue character counts. These timings cover inference, finalization, and scheduling on local replay. They exclude microphone device latency and terminal paint time.

| Workload | Audio | Displayed / submitted | Max rows / columns | Cue duration median / p95 | Reading CPS median | Queue peak cues / reading time | Audio-end to display median / p95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Spanish with pause, preserve | 30.62 s | 8 / 8 | 2 / 32 | 2.91 / 3.71 s | 17.00 | 3 / 9.47 s | 3.55 / 7.52 s |
| Rapid Spanish, preserve | 15.10 s | 7 / 7 | 2 / 37 | 2.65 / 4.30 s | 17.00 | 4 / 11.18 s | 8.24 / 11.56 s |
| Greek, preserve | 23.45 s | 4 / 4 | 2 / 42 | 2.59 / 4.54 s | 17.00 | 2 / 6.65 s | 3.12 / 4.98 s |
| Rapid Spanish, drop oldest | 15.10 s | 6 / 7 | 2 / 37 | 2.68 / 4.31 s | 17.00 | 3 / 6.12 s | 5.75 / 8.98 s |

All four runs finished with a clear display. Each had zero premature transitions, clears with pending cues, duplicate cue identities, and cues above 20 CPS. The normal Spanish run displayed cues from 9 to 63 characters and split a 163-character source segment. The preserve runs displayed all text submitted by the adapter, after whitespace normalization. The presenter preserves the translated text it receives. Translation accuracy is outside this measurement.

A second Spanish preserve run explicitly timed the five-second pause. Earlier cues occupied the full pause in that run. The display cleared three times overall and after the last cue. Its queue peaked at 6.06 seconds of reading and its audio-end-to-display latency was 4.13 seconds median and 11.64 seconds p95. A pause clears the display when the queue is empty, with pending dialogue still shown for its full reading interval. The three-second latency target remains open with finalized translations and the preserve policy.

### Overload

The eight-second threshold counts waiting reading time and excludes the currently visible cue. Preserve reported one overload episode in the first Spanish run and two in rapid Spanish, and kept every submitted cue. The bounded rapid run dropped one waiting cue comprising 45 characters. Upstream finalization still contributed delay in that run. The bounded policy limits queued display time, while the preserve policy prioritizes complete text during sustained overload.

Deterministic clock tests cover the 68-character cue at exactly four seconds, full durations during rapid arrivals, atomic cue replacement, empty-queue clearing, sentence splits, FIFO ordering across consecutive results, and explicit drops. An asynchronous test verifies that translation can enqueue a new cue while the renderer is waiting.

The terminal launcher also passed a separate Spanish smoke test through its microphone entry point, using the Riveros recording and ten seconds of trailing silence as simulated input. It drew four cues within two rows and cleared the screen before the input stopped. All 212 targeted UTLE and upstream tests passed.

## Spanish subtitle latency tuning

The owner reported good translation in a live Spanish Small test and a peak audio-end-to-display delay of 7.33 seconds. All seven cues displayed. Up to two cues were queued with 5.24 seconds of reading time, and there were zero overload events and zero dropped cues.

The local comparison used the same pinned Small snapshot, CUDA FP16, explicit Spanish-to-English, and the two Spanish fixtures and timings above. A separate loopback server ran with Hugging Face offline mode enabled and REST and metrics disabled. Each setting combination replayed the same audio once with the preserve policy.

WhisperLive's client sends a repetition threshold of 10 by default. The server commits the last phrase when the number of consecutive identical outputs exceeds this threshold. A changed draft resets the count. Repetitions include a 100 ms wait as well as another inference pass. Earlier segments can commit as soon as a newer segment is available, and end of stream also commits pending text. Threshold 4 brought the first cue forward from 3.05 to 2.45 seconds with adaptive pacing on the normal replay. The median worsened and a separate fixed-speed trial produced different wording. The live command retains threshold 10.

| Replay | Pacing and repetition threshold | First cue | Audio end to display, median / p95 | Cues shown / queued | Peak queued reading at normal pace |
|---|---|---:|---:|---:|---:|
| Spanish with pause | Fixed 17 CPS, 10 | 3.04 s | 3.51 / 7.33 s | 8 / 8 | 9.47 s |
| Spanish with pause | Adaptive, 10 | 3.05 s | 3.93 / 6.74 s | 9 / 9 | 9.47 s |
| Spanish with pause | Adaptive, 4 | 2.45 s | 4.47 / 6.41 s | 8 / 8 | 9.00 s |
| Rapid Spanish | Fixed 17 CPS, 10 | 8.54 s | 8.24 / 11.55 s | 7 / 7 | 11.18 s |
| Rapid Spanish | Adaptive, 10 | 8.57 s | 7.33 / 8.58 s | 8 / 8 | 11.53 s |
| Rapid Spanish | Adaptive, 4 | 8.58 s | 7.00 / 8.11 s | 7 / 7 | 10.29 s |

The first-cue clock starts at audio replay. Display latency starts at each cue's source audio end. Intermediate audio boundaries for cues split from a single segment are estimated by character count. Variations in streaming decoder timing changed some segment boundaries between replays, even with the same threshold. The results above describe these individual runs.

The table below compares median / p95 by stage in seconds at threshold 10. Server timings are per finalized source segment and downstream timings are per displayed cue. Individual percentile values do not add up to the overall percentiles.

| Stage | Spanish fixed | Spanish adaptive | Rapid fixed | Rapid adaptive |
|---|---:|---:|---:|---:|
| Audio packetization | .112 / .210 | .154 / .237 | .092 / .119 | .152 / .184 |
| Server buffering until first covering decode | .127 / .176 | .153 / .297 | .047 / .241 | .091 / .277 |
| First inference pass | .144 / .228 | .153 / .223 | .191 / .244 | .169 / .276 |
| Inference including repeated covering passes | 1.187 / 2.860 | 1.520 / 2.865 | 1.428 / 3.317 | 2.118 / 3.875 |
| Phrase finalization excluding covering passes | .506 / .981 | .607 / 1.289 | .044 / .346 | .053 / .458 |
| WebSocket delivery | .001 / .001 | .001 / .001 | .001 / .001 | .001 / .001 |
| Wait for segmentation | <.001 / <.001 | <.001 / <.001 | <.001 / <.001 | <.001 / <.001 |
| Segmentation | <.001 / .001 | <.001 / .001 | <.001 / <.001 | <.001 / .001 |
| Presentation queue wait | <.001 / 5.543 | .089 / 4.180 | 6.540 / 10.795 | 5.101 / 7.785 |
| Terminal output | <.001 / <.001 | <.001 / <.001 | <.001 / <.001 | <.001 / <.001 |

Audio packetization measures capture on the paced input clock in 4,096-sample frames. Hardware microphone latency is outside the replay. Decoder timing covers VAD and each invocation whose audio window covers the source segment's end. The first inference pass is included in the total inference row. The finalization row measures the rest of the interval from first inference start to publication. Terminal output measures the normal ANSI renderer writing and flushing to a local pseudo-terminal, through to its output being read. VS Code's visual paint time is outside the replay.

Adaptive speed reached 23 CPS without changing a visible cue's duration. All six replays showed all submitted text and recorded zero premature transitions, duplicate cue identities, clears with pending cues, or drops. The Spanish median increased in the threshold-10 adaptive run, while p95 fell in both scenarios. Rapid speech still built a queue. The 1–2 second median and under-three-second p95 targets remain open.

The shadow partial trial looked for a sentence prefix of at least 12 characters that repeated in at least three snapshots over 350 ms. At threshold 10, two of five proposed cues matched the final text exactly and led their final segments by 2.27 and 2.46 seconds. The other three changed or went unmatched. Drafts therefore remain off the live display.

To reproduce, start the pinned Small server with `trace_latency=True` in the [loopback Python launch](ENVIRONMENT.md#start-the-local-baseline). Run both commands for `--scenario spanish` and repeat with `--scenario rapid`. Use `--same-output-threshold 4` to reproduce the earlier-finalization comparison.

```bash
.venv/bin/python -B -m scripts.benchmark_subtitles --scenario spanish
.venv/bin/python -B -m scripts.benchmark_subtitles --scenario spanish --adaptive --evaluate-partials
```

The adaptive terminal launcher also passed two simulated microphone runs on the first Spanish recording with ten seconds of trailing silence. Both stayed within two rows and cleared during silence. The final run displayed all four cues and reported 3.06 seconds median, 3.89 seconds p95, and 4.04 seconds peak latency with under 0.01 seconds of peak presentation queue wait. The earlier run displayed all five cues and peaked at 4.96 seconds of latency and 0.36 seconds of queue wait. The 218 targeted tests passed. Two additional upstream server test modules could not import in the isolated baseline environment because they require optional `jiwer` and `torch` packages.

## Phase II and III — December 7, 2026

Source: owner-posted terminal results in project conversation. Earlier detailed GPU and log analyses were reported in that conversation; raw experiment archives are not included in this documentation snapshot. Do not treat results as newly remeasured here.

| Test | Result |
|---|---|
| V5 golden mic | 23/23 final cues, no drops, median acceptance 3.11 s, p95 4.79 s; owner preferred presentation |
| TEST L system | 62/62 finals, 488 previews, 192 revisions, 0 retractions, median acceptance 1.97 s, p95 4.66 s, max 8.55 s; 2178 JSONL events |
| TEST M WAV / TEST N replay evaluation | 476.16 s sent, 76 finals, 2598 snapshots, 65 references; complete under supplied expected duration, clean_end false; reward 82.4345, chrF proxy 83.04%, coverage 97.85%, audio-clock median 1.752 s, p95 4.075 s |
| TEST O initial attempt | 0/6 due to missing local PortAudio loader path; fixed with LD_LIBRARY_PATH |
| TEST O1 | Small T10 reward 81.6775, chrF proxy 82.39%, audio-clock p95 4.2675 s; clean end accepted |
| TEST O | 6/6 ranked, same reference WAV, one repeat per configuration |

### TEST O exact ranking (owner terminal output)

| Model | Threshold | Reward | chrF proxy (%) | Audio-clock p95 (s) |
|---|---:|---:|---:|---:|
| Small | 3 | 84.3184 | 83.6645 | 3.1545 |
| Small | 6 | 81.4299 | 81.9712 | 4.3064 |
| Small | 10 | 81.4294 | 82.3134 | 4.3971 |
| Medium | 6 | 78.6764 | 86.4741 | 8.1040 |
| Medium | 10 | 77.2424 | 81.8087 | 5.9902 |
| Medium | 3 | 75.9667 | 86.7964 | 10.1812 |

Small T3 improved reward by 2.889 points and p95 by 28.26% relative to T10 in this sweep. Medium T3 had the highest text proxy but slower finalization. These are single runs, not statistically established improvements; the quality metric is not semantic accuracy.

Earlier analysis reported 480.293 s full WAV per O trial (M was shorter), GPU averages ~55% Small / ~80% Medium, peak VRAM 1200/2928 MiB and peak temperatures 60/64 °C. It also reported 22 Small T3 history-only finals out of 92. These secondary figures should be checked against the original TEST O archive before using as formal acceptance evidence. GPU utilization suggests compute contention but does not establish causality. Redirected benchmark output has zero terminal frames; no actual display-coverage conclusion can be drawn.

### Dataset and repeat protocol

Development: `$HOME/EIK/AI/DATASETS/UTLE/spanish/ser-humano/ser-humano.{wav,en.srt,es.srt}`. Independent candidate: `spanish/maquis/maquis.{wav,en.srt,es.srt}`; confirm references, permission, duration and aligned chunking before use. Do not commit media, subtitles or raw transcripts. Record manifest and individual results. TEST P proposed: Small T1–5 and T10, three repeats each; no results yet. Keep golden V5 tag untouched.
