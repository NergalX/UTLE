"""Present live English subtitles from a local WhisperLive server."""

import argparse
import json
import math
import shutil
import textwrap
from difflib import SequenceMatcher
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from threading import Lock, Timer
from time import monotonic
from typing import NamedTuple
from unicodedata import east_asian_width

from utle_subtitles.audio_source import stream_external, validate_wave
from utle_subtitles.presentation import PresentationConfig, SubtitlePresenter
from utle_subtitles.whisper import WhisperSegments
from utle_subtitles.live import LivePresenter
from utle_subtitles.progressive import ProgressiveDisplay
from utle_subtitles.terminal import TerminalSurface


def draw_terminal(lines, *, file=None):
    print("\033[H\033[2J" + "\n".join(lines), end="", flush=True, file=file)


class TimedWord(NamedTuple):
    text: str
    expires_at: float


def word_key(text):
    return "".join(char for char in text.casefold() if char.isalnum()) or text


def revise_words(previous, incoming, deadline, new_audio):
    """Keep the original display time when Whisper repeats or revises a word."""
    matcher = SequenceMatcher(
        None, [word_key(word.text) for word in previous],
        [word_key(word) for word in incoming], autojunk=False,
    )
    revised = []
    for _, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        for index, text in enumerate(incoming[new_start:new_end]):
            old_index = old_start + index
            if old_index < old_end:
                expires_at = previous[old_index].expires_at
            elif not new_audio and previous:
                expires_at = previous[min(old_start, len(previous) - 1)].expires_at
            else:
                expires_at = deadline
            revised.append(TimedWord(text, min(expires_at, deadline)))
    return revised


class CaptionDisplay:
    """Draw two rows and expire each word even when updates stop."""

    def __init__(self, max_seconds=2.0):
        self.max_seconds = max_seconds
        self._lock = Lock()
        self._timer = None
        self._generation = 0
        self._audio_seconds = 0.0
        self._audio_origin = None
        self._segment = None
        self._words = []
        self._earlier_words = []
        self._lines = []
        self._closed = False

    def advance_audio(self, seconds):
        """Align the server's stream-relative timestamps to the capture clock."""
        with self._lock:
            self._audio_seconds += seconds
            self._audio_origin = monotonic() - self._audio_seconds

    def update(self, _text, segments):
        if not segments:
            return
        segment = segments[-1]
        text = " ".join(segment["text"].split())
        text = "".join(char for char in text if char.isprintable())
        if not text:
            return
        start = float(segment["start"])
        end = float(segment["end"])

        with self._lock:
            if self._closed:
                return
            now = monotonic()
            deadline = now + self.max_seconds
            if self._audio_origin is not None:
                speech_end = self._audio_origin + min(end, self._audio_seconds)
                deadline = min(deadline, speech_end + self.max_seconds)
                if deadline <= now:
                    return  # A late decode of old audio cannot bring a caption back.

            new_audio = True
            if self._segment is not None:
                last_start, last_end = self._segment
                if start < last_start and end <= last_start:
                    return  # The server can echo history when a partial disappears.
                if start >= last_end and start > last_start:
                    self._earlier_words.extend(self._words)
                    self._words = []
                else:
                    new_audio = end > last_end
                    start, end = min(start, last_start), max(end, last_end)

            self._segment = start, end
            revised = revise_words(self._words, text.split(), deadline, new_audio)
            if revised != self._words:
                self._words = revised
                self._refresh(now)

    def _refresh(self, now):
        self._earlier_words = [word for word in self._earlier_words if word.expires_at > now]
        # Keep expired words in the current segment to match subsequent revisions.
        visible = self._earlier_words + [word for word in self._words if word.expires_at > now]
        text = " ".join(word.text for word in visible)
        columns = shutil.get_terminal_size().columns
        # Reserve the last column to avoid the terminal wrapping text again.
        character_width = 2 if any(east_asian_width(char) in {"F", "W"} for char in text) else 1
        width = min(42, (columns - 1) // character_width)
        lines = textwrap.wrap(text, width=width)[-2:] if width > 0 else []
        if lines != self._lines:
            self._lines = lines
            draw_terminal(lines)

        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if visible:
            deadline = min(word.expires_at for word in visible)
            self._generation += 1
            delay = max(0.0, deadline - monotonic())
            self._timer = Timer(delay, self._expire, (self._generation,))
            self._timer.daemon = True
            self._timer.start()

    def _expire(self, generation):
        with self._lock:
            if generation == self._generation and self._timer is not None:
                self._timer = None
                self._refresh(monotonic())

    def close(self):
        with self._lock:
            self._closed = True
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if self._lines:
                self._lines = []
                draw_terminal(())


def add_pacing_options(parser):
    parser.add_argument("--target-cps", type=float, default=17.0, help="Normal reading speed in characters per second.")
    parser.add_argument("--adaptive", action="store_true", help="Speed up pending cues when dialogue backs up.")
    parser.add_argument("--busy-cps", type=float, default=20.0, help="Reading speed for queued dialogue.")
    parser.add_argument("--catch-up-cps", type=float, default=23.0, help="Maximum temporary reading speed.")
    parser.add_argument("--busy-after-seconds", type=float, default=1.5, help="Backlog threshold for busy pacing.")
    parser.add_argument("--catch-up-after-seconds", type=float, default=3.0, help="Backlog threshold for catch-up pacing.")
    parser.add_argument("--latency-budget-seconds", type=float, default=3.0, help="Report displayed cues over this latency.")


def pacing_options(args):
    return dict(
        target_cps=args.target_cps, adaptive=args.adaptive, busy_cps=args.busy_cps,
        catch_up_cps=args.catch_up_cps, busy_after_seconds=args.busy_after_seconds,
        catch_up_after_seconds=args.catch_up_after_seconds,
        latency_budget_seconds=args.latency_budget_seconds,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=9090, help="Loopback server port (default: 9090).")
    parser.add_argument("--lang", help="Source language, such as el or es. Omit for auto-detection.")
    parser.add_argument("--model", default="small", help="Whisper model name (default: small).")
    parser.add_argument(
        "--same-output-threshold", type=int, default=10,
        help="WhisperLive repetition threshold for finalizing a phrase. Lower values can finalize sooner.",
    )
    parser.add_argument(
        "--max-caption-seconds", type=float,
        help="Use the legacy word-by-word display with this many seconds per word.",
    )
    parser.add_argument("--mode", choices=("raw", "rolling", "cinematic", "progressive"),
                        help="Presentation mode (default rolling; --adaptive retains cinematic behavior).")
    parser.add_argument("--agreement", type=int, default=2, help="Progressive mode: number of distinct hypotheses to agree on a prefix (1 = immediate preview).")
    parser.add_argument("--context-seconds", type=float, default=5.0, help="Progressive mode: maximum context lifetime in seconds.")
    parser.add_argument("--silence-seconds", type=float, default=5.0, help="Progressive mode: clear after this many seconds without translation progress (not audio VAD).")
    parser.add_argument("--reading-min-seconds", type=float, default=1.5, help="Progressive mode: soft minimum reading target for rows becoming context; never queues new text.")
    parser.add_argument("--transcript", type=Path, help="Optional new text file for all finalized segments; never overwrites.")
    add_pacing_options(parser)
    parser.add_argument("--line-width", type=int, default=42, help="Maximum characters per line.")
    parser.add_argument("--max-lines", type=int, default=2, help="Maximum number of subtitle lines.")
    parser.add_argument("--min-duration", type=float, default=1.0, help="Minimum cue duration in seconds.")
    parser.add_argument("--max-duration", type=float, default=7.0, help="Maximum cue duration in seconds.")
    parser.add_argument(
        "--max-backlog-seconds", type=float, default=8.0,
        help="Queued display seconds that trigger the overload policy.",
    )
    parser.add_argument(
        "--overload-policy", choices=("preserve", "drop-oldest"), default="preserve",
        help="Preserve dialogue by default, or discard oldest waiting cues to bound the backlog.",
    )
    parser.add_argument("--presentation-stats", action="store_true", help="Report presentation metrics on exit.")
    parser.add_argument("--source", choices=("mic", "system", "file"), default="mic")
    parser.add_argument("--audio-file", type=Path)
    parser.add_argument("--audio-device", help="Pulse sink or monitor name for system capture")
    parser.add_argument("--events-jsonl", type=Path, help="New file for timestamped translation events")
    args = parser.parse_args()
    if (args.source == "file") != (args.audio_file is not None):
        parser.error("--audio-file is required for --source file only")
    if args.audio_device and args.source != "system":
        parser.error("--audio-device requires --source system")
    if args.events_jsonl and args.max_caption_seconds is not None:
        parser.error("--events-jsonl requires a non-legacy presenter")
    if args.audio_file:
        try:
            validate_wave(args.audio_file)
        except Exception as error:
            parser.error(str(error))
    if args.same_output_threshold < 0:
        parser.error("--same-output-threshold must be nonnegative")
    if not math.isfinite(args.context_seconds) or args.context_seconds <= 0:
        parser.error("--context-seconds must be positive and finite")
    for name in ("silence_seconds", "reading_min_seconds"):
        value = getattr(args, name)
        if not math.isfinite(value) or value <= 0:
            parser.error(f"--{name.replace('_', '-')} must be positive and finite")
    if args.agreement < 1:
        parser.error("--agreement must be positive")
    mode = args.mode or ("cinematic" if args.adaptive else "rolling")
    if args.max_caption_seconds is not None and (args.mode or args.transcript):
        parser.error("Legacy display cannot be combined with --mode or --transcript")
    progressive = None
    surface = None
    snapshot_has_final = False
    presenter = None
    adapter = None
    if args.max_caption_seconds is not None:
        if not math.isfinite(args.max_caption_seconds) or args.max_caption_seconds <= 0:
            parser.error("--max-caption-seconds must be a positive finite number")
        display = CaptionDisplay(max_seconds=args.max_caption_seconds)
        on_translation = display.update
    else:
        try:
            if not 1 <= args.line_width <= 42:
                raise ValueError("Set a line width of 1–42.")
            config = PresentationConfig(
                line_width=min(args.line_width, max(1, shutil.get_terminal_size().columns - 1)),
                max_lines=args.max_lines,
                min_duration=args.min_duration, max_duration=args.max_duration,
                max_backlog_seconds=args.max_backlog_seconds, overload_policy=args.overload_policy,
                **pacing_options(args),
            )
        except ValueError as error:
            parser.error(str(error))

    from whisper_live.client import TranscriptionClient

    latencies = []
    transcript = None
    events = None
    event_origin = monotonic()
    audio_sent = 0.0
    event_lock = Lock()
    def log_event(kind, **fields):
        if events is not None:
            with event_lock:
                events.write(json.dumps(dict(kind=kind, elapsed=monotonic()-event_origin,
                                             audio_sent=audio_sent, **fields), ensure_ascii=False) + "\n")
                events.flush()
    if args.transcript is not None:
        try:
            transcript = args.transcript.open("x", encoding="utf-8")
        except OSError as error:
            parser.error(str(error))
    if args.events_jsonl is not None:
        try:
            events = args.events_jsonl.open("x", encoding="utf-8")
        except OSError as error:
            if transcript is not None:
                transcript.close()
            parser.error(str(error))
        log_event("session", source=args.source, model=args.model, lang=args.lang, port=args.port)
    if args.max_caption_seconds is None:
        if mode == "progressive":
            if config.line_width < 4:
                parser.error("Progressive mode requires a line width of at least 4")
            surface = TerminalSurface()
            if not surface.interactive:
                print("[Progressive] Non-interactive output: finalized text only. Run in a VSCode terminal for live previews.", flush=True)
            progressive = ProgressiveDisplay(
                config, lambda lines: surface.draw(lines, immediate=snapshot_has_final),
                agreement=args.agreement, context_seconds=args.context_seconds,
                silence_seconds=args.silence_seconds, reading_min_seconds=args.reading_min_seconds,
            )

        def render(cue):
            if progressive is not None:
                progressive.final(cue)
            elif mode == "raw":
                if cue is not None:
                    print(" ".join(cue.lines), flush=True)
            else:
                draw_terminal(cue.lines if cue is not None else ())

        def record_latency(event):
            if event.latency_seconds is not None:
                latencies.append(event.latency_seconds)

        options = dict(on_event=record_latency if args.presentation_stats else None)
        presenter = display = (SubtitlePresenter(config, render, **options) if mode == "cinematic"
                               else LivePresenter(config, render, mode="raw" if progressive else mode, **options))

        def submit(text, start, end):
            nonlocal snapshot_has_final
            snapshot_has_final = True
            log_event("final", text=text, start=start, end=end)
            if surface is not None and not surface.interactive:
                print(text, flush=True)
            if transcript is not None:
                transcript.write(text + "\n")
                transcript.flush()
            presenter.submit(text, start, end)

        adapter = WhisperSegments(submit, preview=progressive.update if progressive else None)
        def on_translation(text, segments):
            nonlocal snapshot_has_final
            snapshot_has_final = False
            log_event("snapshot", segments=segments)
            if progressive is None:
                adapter.update(text, segments)
            else:
                with progressive.batch():
                    adapter.update(text, segments)

    class SubtitleClient(TranscriptionClient):
        interrupted = False

        def multicast_packet(self, packet, unconditional=False):
            nonlocal audio_sent
            if packet and not unconditional:
                audio_sent += len(packet) / (4 * self.rate)
                # WhisperLive sends one float32 value per mono PCM sample.
                display.advance_audio(len(packet) / (4 * self.rate))
                if progressive is not None and progressive.audio_origin is None:
                    progressive.audio_origin = monotonic() - len(packet) / (4 * self.rate)
            super().multicast_packet(packet, unconditional)

        def finalize_recording(self, n_audio_file):
            self.interrupted = True
            super().finalize_recording(n_audio_file)

    with TemporaryDirectory(prefix="utle-subtitles-") as scratch:
        try:
            client = SubtitleClient(
                "127.0.0.1", args.port, lang=args.lang, translate=True, model=args.model,
                same_output_threshold=args.same_output_threshold,
                transcription_callback=on_translation, log_transcription=False,
                output_transcription_path=str(Path(scratch) / "output.srt"),
            )
            if args.source == "mic":
                client()
            else:
                stream_external(client, args.source, args.audio_file, args.audio_device)
            if adapter is not None and not client.interrupted:
                adapter.finish()
                presenter.finish()
            if not client.interrupted:
                log_event("session_end", status="complete")
        except KeyboardInterrupt:
            pass
        finally:
            display.close()
            if progressive is not None:
                progressive.close()
            if surface is not None:
                surface.close()
            if progressive is not None:
                print("\n", flush=True)
            if transcript is not None:
                transcript.close()
            if events is not None:
                events.close()
    if presenter is not None:
        stats = presenter.stats()
        if progressive is not None:
            ps = progressive.stats
            print(f"[Progressive] {ps.updates} preview updates; {ps.revisions} revisions; {ps.retractions} retractions. ~ marks provisional text.")
            if ps.first_preview_seconds is not None:
                print(f"[Progressive] First preview {ps.first_preview_seconds:.2f}s after audio stream start (includes initial silence).")
                print(f"[Progressive] First preview: {ps.first_preview_seconds - ps.first_preview_audio_start:.2f}s from hypothesis audio start; {ps.first_preview_seconds - ps.first_preview_audio_end:.2f}s from hypothesis audio end (approximate capture clock).")
            print(f"[Progressive] {ps.stale_finals} older/overlapping finals kept out of display; {ps.stale_previews} stale preview events ignored; {ps.visible_finals} finals admitted to display.")
            print(f"[Progressive] {ps.expired_context_rows} expired context rows; {ps.expired_draft_rows} expired draft rows; {ps.promoted_rows} provisional rows promoted.")
            print(f"[Progressive] {ps.reading_extensions} context reading extensions; {ps.idle_clears} idle clears (translation-progress timeout).")
            print(f"[Progressive] {surface.frames} terminal frames; {surface.coalesced} preview refresh requests coalesced.")
            print("[Progressive] Latency below refers to finalized text accepted by the presenter, including history-only finals, not actual terminal paint or previews.")
        if mode != "cinematic":
            print(f"[Subtitles] {mode}: {stats.displayed_cues} finalized segment updates processed; no reading-time queue.")
            if mode == "rolling":
                print(f"[Subtitles] {presenter.unshown_lines} incoming lines ({presenter.unshown_characters} characters) exceeded the visible window. Use --transcript to retain all finalized text.")
        if args.presentation_stats or stats.overload_events or (config.adaptive and stats.late_cues):
            latency = stats.peak_latency_seconds
            peak_latency = f"{latency:.2f}s" if latency is not None else "unavailable"
            print(
                f"[Subtitles] {stats.displayed_cues}/{stats.submitted_cues} cues {'processed' if progressive is not None else 'displayed'}. "
                f"Peak queue {stats.max_queue_depth} cues ({stats.max_backlog_seconds:.2f}s of reading). "
                f"Peak audio-end-to-{'acceptance' if progressive is not None else 'display'} latency {peak_latency}. "
                f"Overload events {stats.overload_events} ({config.overload_policy}). "
                f"Dropped {stats.dropped_cues} cues ({stats.dropped_characters} characters)."
            )
            if config.adaptive:
                print(f"[Subtitles] {stats.accelerated_cues} cues paced faster, "
                      f"including {stats.catch_up_cues} at catch-up speed. "
                      f"{stats.late_cues} cues exceeded {config.latency_budget_seconds:g}s latency. "
                      f"Peak presentation queue wait {stats.peak_queue_wait_seconds:.2f}s.")
            if latencies:
                p95 = quantiles(latencies, n=20, method="inclusive")[-1] if len(latencies) > 1 else latencies[0]
                print(f"[Subtitles] Median audio-end-to-{'acceptance' if progressive is not None else 'display'} {median(latencies):.2f}s. p95 {p95:.2f}s.")


if __name__ == "__main__":
    main()
