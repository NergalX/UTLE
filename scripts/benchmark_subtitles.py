"""Replay local speech recordings through a running UTLE server at audio speed.

Run from the repository root with ``python -m scripts.benchmark_subtitles``.
The renderer writes to a private pseudo-terminal and reports transitions without saving dialogue.
The rapid scenario uses FFmpeg to speed up recorded speech without raising pitch.
"""

import argparse
import json
import os
import subprocess
import sys
from contextlib import contextmanager, redirect_stdout, suppress
from math import ceil
from pathlib import Path
from statistics import median, quantiles
from time import monotonic, sleep

import numpy as np
from faster_whisper.audio import decode_audio

from run_subtitles import add_pacing_options, draw_terminal, pacing_options
from utle_subtitles.presentation import PresentationConfig, SubtitlePresenter
from utle_subtitles.segmenter import ends_sentence
from utle_subtitles.whisper import WhisperSegments
from utle_subtitles.live import LivePresenter


SAMPLE_RATE = 16_000
PACKET_SAMPLES = 4_096
FIXTURES = (
    Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    / "utle" / "209fc24" / "validation"
)


def read_audio(path, rapid=False):
    if not rapid:
        return decode_audio(path, sampling_rate=SAMPLE_RATE)
    # Accelerate the input while maintaining pitch. Network playback still runs in real time.
    pcm = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-af", "atempo=1.7",
         "-ar", str(SAMPLE_RATE), "-ac", "1", "-f", "f32le", "pipe:1"],
        stdout=subprocess.PIPE, check=True,
    ).stdout
    return np.frombuffer(pcm, dtype="<f4")


def replay(client, presenter, samples):
    ready_by = monotonic() + 30
    while not client.recording:
        if client.waiting:
            raise RuntimeError("The subtitle benchmark server is full")
        if client.server_error or not client.ws_thread.is_alive():
            raise RuntimeError("WhisperLive closed the connection before it was ready")
        if monotonic() >= ready_by:
            raise TimeoutError("WhisperLive did not become ready in 30 seconds")
        sleep(0.05)

    audio_start = monotonic()
    sent_packets = []
    for offset in range(0, len(samples), PACKET_SAMPLES):
        packet = samples[offset:offset + PACKET_SAMPLES]
        deadline = audio_start + (offset + len(packet)) / SAMPLE_RATE
        sleep(max(0, deadline - monotonic()))
        if not client.recording:
            raise RuntimeError("WhisperLive disconnected before all audio was sent")
        presenter.advance_audio(len(packet) / SAMPLE_RATE)
        sent_packets.append(monotonic())
        client.send_packet_to_server(packet.tobytes())

    client.send_packet_to_server(client.END_OF_AUDIO.encode("utf-8"))
    client.ws_thread.join(timeout=30)
    if client.ws_thread.is_alive():
        raise TimeoutError("WhisperLive did not finish processing the final packet")
    # websocket-client 1.9 also reports the normal server CLOSE as on_error.
    if client.server_error and getattr(client.error_message, "status_code", None) != client.NORMAL_CLOSURE:
        raise RuntimeError("WhisperLive reported an error during playback")
    return audio_start, sent_packets


def distribution(samples):
    if not samples:
        return {"min": None, "median": None, "p95": None, "max": None}
    p95 = samples[0] if len(samples) == 1 else quantiles(samples, n=20, method="inclusive")[-1]
    return {
        "min": round(min(samples), 3), "median": round(median(samples), 3),
        "p95": round(p95, 3), "max": round(max(samples), 3),
    }


class PartialAudit:
    """Evaluate a possible early cue without sending draft text to the presenter."""

    def __init__(self, confirmations, min_stable_seconds):
        self.confirmations = confirmations
        self.min_stable_seconds = min_stable_seconds
        self.draft = None
        self.proposed = None
        self.lead_times = []
        self.revised = 0
        self.last_commit_end = 0.0

    def commit(self, text, start, end, received):
        self.last_commit_end = end
        self.draft = None
        if self.proposed is None:
            return
        words, proposed_start, proposed_at = self.proposed
        if end <= proposed_start:
            return
        self.proposed = None
        if start <= proposed_start and text.split()[:len(words)] == words:
            self.lead_times.append(received - proposed_at)
        else:
            self.revised += 1

    def observe(self, segment, received):
        if segment is None or self.proposed is not None:
            self.draft = None
            return
        start = float(segment["start"])
        words = segment["text"].split()
        boundary = next((i for i, word in enumerate(words, 1) if ends_sentence(word)), 0)
        prefix = words[:boundary]
        # Omit very short prefixes and snapshots that overlap a committed phrase.
        if len(" ".join(prefix)) < 12 or start < self.last_commit_end - 0.001:
            self.draft = None
            return
        if self.draft is not None and prefix == self.draft[0]:
            _, first_start, first_seen, count = self.draft
            if abs(start - first_start) <= 0.25:
                self.draft = (prefix, first_start, first_seen, count + 1)
                if count + 1 >= self.confirmations and received - first_seen >= self.min_stable_seconds:
                    self.proposed = prefix, start, received
                return
        self.draft = (prefix, start, received, 1)

    def report(self):
        return {
            "proposed_cues": len(self.lead_times) + self.revised + int(self.proposed is not None),
            "exact_final_prefixes": len(self.lead_times),
            "changed_or_unmatched_prefixes": self.revised + int(self.proposed is not None),
            "lead_over_final_seconds": distribution(self.lead_times),
        }


@contextmanager
def terminal_renderer(mode="cinematic"):
    master, slave = os.openpty()
    try:
        os.set_blocking(master, False)
        with os.fdopen(slave, "w", encoding="utf-8") as terminal:
            def render(cue):
                if mode == "raw":
                    if cue is not None:
                        print(" ".join(cue.lines), file=terminal, flush=True)
                else:
                    draw_terminal(cue.lines if cue is not None else (), file=terminal)
                with suppress(BlockingIOError):
                    os.read(master, 4096)

            yield render
    finally:
        os.close(master)


def stage_timings(audio_start, packets, submissions, events):
    traced = [(end, received, trace) for end, received, trace in submissions if trace]
    stages = {
        "audio_packetization": [],
        "audio_buffering": [],
        "first_inference_pass": [],
        "inference_including_repeated_passes": [],
        "phrase_finalization_excluding_inference": [],
        "websocket_delivery": [],
    }
    for end, received, trace in traced:
        index = min(len(packets) - 1, max(0, ceil(end * SAMPLE_RATE / PACKET_SAMPLES - 1e-9) - 1))
        packet_sent = packets[index]
        stages["audio_packetization"].append(packet_sent - audio_start - end)
        stages["audio_buffering"].append(trace["first_decode_at"] - packet_sent)
        stages["first_inference_pass"].append(trace["first_decode_seconds"])
        stages["inference_including_repeated_passes"].append(trace["inference_seconds"])
        stages["phrase_finalization_excluding_inference"].append(trace["finalization_seconds"])
        stages["websocket_delivery"].append(received - trace["sent_at"])
    displayed = [event for event in events if event.cue is not None]
    stages["segmentation_wait"] = [event.cue.segmentation_wait_seconds for event in displayed]
    stages["segmentation"] = [event.cue.segmentation_seconds for event in displayed]
    stages["presentation_queue_wait"] = [event.queue_wait_seconds for event in displayed]
    stages["terminal_render"] = [event.render_seconds for event in displayed]
    return {stage: distribution(values) for stage, values in stages.items()}, len(traced)


def compact(text):
    return "".join(text.split())


def blank_during(events, start, end):
    active = None
    previous = start
    blank = 0.0
    for event in events:
        if event.at >= end:
            break
        if event.at > start:
            if active is None:
                blank += event.at - previous
            previous = event.at
        active = event.cue
    return blank + (end - previous if active is None else 0.0)


def summarize(events, submitted_text, stats, overload, samples, config, pause):
    displayed = [event for event in events if event.cue is not None]
    intervals = [(event.cue, next_event.at - event.at)
                 for event, next_event in zip(events, events[1:]) if event.cue is not None]
    durations = [seconds for _, seconds in intervals]
    rates = [cue.characters / seconds for cue, seconds in intervals if seconds > 0]
    latencies = [event.latency_seconds for event in displayed if event.latency_seconds is not None]
    display_text = " ".join(" ".join(event.cue.lines) for event in displayed)
    identities = [(event.cue.audio_start, event.cue.audio_end, event.cue.lines) for event in displayed]
    interior = events[1:-1]
    return {
        "audio_seconds": round(len(samples) / SAMPLE_RATE, 3),
        "pause_seconds": round(pause[1] - pause[0], 3) if pause is not None else None,
        "blank_during_pause_seconds": round(blank_during(events, *pause), 3) if pause is not None else None,
        "caption_duration_seconds": distribution(durations),
        "characters_per_cue": distribution([event.cue.characters for event in displayed]),
        "characters_per_submitted_segment": distribution([len(text) for text in submitted_text]),
        "reading_cps": distribution(rates),
        "cues_above_20_cps": sum(rate > 20 for rate in rates),
        "cues_above_23_cps": sum(rate > 23 for rate in rates),
        "accelerated_cues": stats.accelerated_cues,
        "catch_up_cues": stats.catch_up_cues,
        "late_cues": stats.late_cues,
        "latency_budget_seconds": config.latency_budget_seconds,
        "source_end_to_display_seconds": distribution(latencies),
        "cues_with_latency": len(latencies),
        "submitted_cues": stats.submitted_cues,
        "displayed_cues": stats.displayed_cues,
        "max_queue_depth": stats.max_queue_depth,
        "max_backlog_seconds": round(stats.max_backlog_seconds, 3),
        "max_lines": max((len(event.cue.lines) for event in displayed), default=0),
        "max_characters_per_line": max((len(line) for event in displayed for line in event.cue.lines), default=0),
        "premature_transitions": sum(seconds < cue.duration - 0.01 for cue, seconds in intervals),
        "duplicate_cues": len(identities) - len(set(identities)),
        "interior_clears": sum(event.cue is None for event in interior),
        "clears_with_pending_cues": sum(event.cue is None and event.queue_depth > 0 for event in events),
        "display_cleared_at_end": bool(events) and events[-1].cue is None,
        "all_submitted_text_displayed": compact(" ".join(submitted_text)) == compact(display_text),
        "overload": {
            "policy": config.overload_policy,
            "backlog_limit_seconds": config.max_backlog_seconds,
            "events": stats.overload_events,
            "max_reported_backlog_seconds": round(max((event.backlog_seconds for event in overload), default=0), 3),
            "dropped_cues": stats.dropped_cues,
            "dropped_characters": stats.dropped_characters,
        },
    }


def benchmark(samples, language, port, config, pause=None, *, same_output_threshold=10, audit=None, mode="cinematic"):
    with terminal_renderer(mode) as render:
        return _benchmark(samples, language, port, config, pause, same_output_threshold, render, audit, mode)


def _benchmark(samples, language, port, config, pause, same_output_threshold, render, audit, mode):
    from whisper_live.client import _HookedClient

    events, overload, submitted_text, submission_times = [], [], [], []
    presenter = (SubtitlePresenter(config, render, on_event=events.append, on_overload=overload.append)
                 if mode == "cinematic" else LivePresenter(config, render, mode=mode, on_event=events.append))
    snapshot_timing = {}
    in_snapshot = False

    def submit(text, start, end):
        received, trace = snapshot_timing.get((start, end), (monotonic(), None))
        submission_times.append((end, received, trace))
        submitted_text.append(text)
        if audit is not None and in_snapshot:
            audit.commit(text, start, end, received)
        presenter.submit(text, start, end)

    adapter = WhisperSegments(submit)
    callback_errors = []

    def on_segments(text, segments):
        nonlocal in_snapshot
        try:
            in_snapshot = True
            received = monotonic()
            snapshot_timing.clear()
            for segment in segments:
                if segment.get("completed") and "latency" in segment:
                    interval = (float(segment["start"]), float(segment["end"]))
                    snapshot_timing[interval] = received, segment["latency"]
            adapter.update(text, segments)
            if audit is not None:
                trailing = segments[-1] if segments and not segments[-1].get("completed") else None
                audit.observe(trailing, received)
        except Exception as error:
            callback_errors.append(error)
            raise
        finally:
            in_snapshot = False

    try:
        client = _HookedClient(
            "127.0.0.1", port, lang=language, model="small", translate=True, log_transcription=False,
            transcription_callback=on_segments, same_output_threshold=same_output_threshold,
        )
        try:
            start, packets = replay(client, presenter, samples)
        finally:
            if client.ws_thread.is_alive():
                client.close_websocket()
        if callback_errors:
            raise RuntimeError("Subtitle callback failed during playback") from callback_errors[0]
        snapshot_timing.clear()
        adapter.finish()
        presenter.finish()
        if mode != "cinematic":
            presenter.close()
        stats = presenter.stats()
        if not stats.displayed_cues:
            raise RuntimeError(f"WhisperLive produced no displayable {language} subtitles")
        display_pause = (start + pause[0], start + pause[1]) if pause is not None else None
        first_display = next(event for event in events if event.cue is not None)
        stages, traced = stage_timings(start, packets, submission_times, events)
        summary = summarize(events, submitted_text, stats, overload, samples, config, display_pause)
        if mode != "cinematic":
            # Rolling frames repeat prior lines; cinematic cue metrics do not apply.
            for key in ("all_submitted_text_displayed", "duplicate_cues", "reading_cps",
                        "cues_above_20_cps", "cues_above_23_cps", "premature_transitions",
                        "caption_duration_seconds"):
                summary[key] = None
            summary["incoming_lines_not_visible"] = presenter.unshown_lines
            summary["incoming_characters_not_visible"] = presenter.unshown_characters
        return {
            **summary,
            "mode": mode,
            "latency_unit": "split cue (estimated source end)" if mode == "cinematic" else "finalized segment (server source end)",
            "same_output_threshold": same_output_threshold,
            "target_cps": config.target_cps,
            "adaptive": config.adaptive,
            "first_display_seconds": round(first_display.at - start, 3),
            "source_end_to_submit_seconds": distribution(
                [at - start - end for end, at, _ in submission_times]
            ),
            "traced_segments": traced,
            "submitted_segments": len(submission_times),
            "pipeline_stage_seconds": stages,
            "stable_partial_trial": audit.report() if audit is not None else None,
        }
    finally:
        presenter.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=9090, help="Loopback port of the pinned Small server")
    parser.add_argument("--spanish", nargs=2, type=Path, default=(
        FIXTURES / "spanish-medium" / "spanish-riveros.ogg", FIXTURES / "spanish-medium" / "spanish-savage.ogg",
    ), metavar=("SPEAKER1", "SPEAKER2"), help="Two Spanish audio recordings in playback order")
    parser.add_argument("--greek", type=Path, default=FIXTURES / "greek-udhr.ogg", help="A Greek audio recording")
    parser.add_argument("--scenario", choices=("all", "spanish", "rapid", "greek"), default="all")
    parser.add_argument("--same-output-threshold", type=int, default=10, help="WhisperLive repetition threshold")
    parser.add_argument("--evaluate-partials", action="store_true", help="Measure stable draft sentences without displaying them")
    parser.add_argument("--partial-confirmations", type=int, default=3)
    parser.add_argument("--partial-min-stable-seconds", type=float, default=0.35)
    parser.add_argument("--mode", choices=("raw", "rolling", "cinematic"), default="cinematic")
    add_pacing_options(parser)
    parser.add_argument("--overload-policy", choices=("preserve", "drop-oldest"), default="preserve")
    parser.add_argument("--max-backlog-seconds", type=float, default=8.0)
    args = parser.parse_args()
    if args.same_output_threshold < 0:
        parser.error("--same-output-threshold must be nonnegative")
    if args.partial_confirmations < 2 or not 0 <= args.partial_min_stable_seconds < float("inf"):
        parser.error("Use at least two partial confirmations and a finite, nonnegative stability time")
    config = PresentationConfig(
        overload_policy=args.overload_policy, max_backlog_seconds=args.max_backlog_seconds,
        **pacing_options(args),
    )

    for scenario, language in (("spanish", "es"), ("rapid", "es"), ("greek", "el")):
        if args.scenario not in ("all", scenario):
            continue
        paths = args.spanish if language == "es" else [args.greek]
        parts = [read_audio(path, rapid=scenario == "rapid") for path in paths]
        pause = None
        if scenario == "spanish":
            # Real speech from two speakers, with a pause before the second speaker.
            first_end = len(parts[0]) / SAMPLE_RATE
            pause = (first_end, first_end + 5)
            parts.insert(1, np.zeros(5 * SAMPLE_RATE, dtype=np.float32))
        samples = np.concatenate(parts)
        print(f"Replaying {scenario} ({len(samples) / SAMPLE_RATE:.1f}s)", file=sys.stderr, flush=True)
        with redirect_stdout(sys.stderr):
            audit = PartialAudit(args.partial_confirmations, args.partial_min_stable_seconds) if args.evaluate_partials else None
            results = benchmark(
                samples, language, args.port, config, pause, same_output_threshold=args.same_output_threshold,
                audit=audit, mode=args.mode,
            )
        print(json.dumps({"scenario": scenario, "language": language, **results}), flush=True)


if __name__ == "__main__":
    main()
