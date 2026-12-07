import unittest
from dataclasses import replace
from threading import Event, Thread
from unittest.mock import patch

from utle_subtitles.presentation import (
    PresentationConfig,
    PresentationQueue,
    SubtitlePresenter,
    make_cues,
)
from utle_subtitles.whisper import WhisperSegments
from whisper_live.backend.latency import LatencyTrace


def result(text, start=0, end=1, completed=True):
    return dict(text=text, start=start, end=end, completed=completed)


class TestPresentationQueue(unittest.TestCase):
    def setUp(self):
        self.config = PresentationConfig()
        self.queue = PresentationQueue(self.config)

    def test_sixty_eight_characters_hold_for_four_seconds(self):
        text = "123456789 " * 6 + "12345678"
        cue, = make_cues(text, 2, 5, self.config)
        self.assertEqual(cue.characters, 68)
        self.assertEqual(cue.duration, 4.0)
        self.assertEqual((cue.audio_start, cue.audio_end), (2, 5))

    def test_consecutive_cues_replace_atomically_and_clear_after_a_pause(self):
        a, = make_cues("Hello.", 0, 0.5, self.config)
        b, = make_cues("Good evening.", 0.5, 1, self.config)
        self.queue.enqueue([a])
        self.assertTrue(self.queue.advance(10))
        self.assertEqual(self.queue.active, a)
        self.queue.enqueue([b])
        self.assertFalse(self.queue.advance(10.99))
        self.assertEqual(self.queue.active, a)
        self.assertTrue(self.queue.advance(11))
        self.assertEqual(self.queue.active, b)
        self.assertTrue(self.queue.advance(12))
        self.assertIsNone(self.queue.active)
        self.assertFalse(self.queue.advance(13))
        self.queue.enqueue([a])
        self.assertTrue(self.queue.advance(15))

    def test_long_translation_is_split_at_configured_reading_speed(self):
        config = PresentationConfig(line_width=26, target_cps=10, max_duration=3)
        text = "Bring your coat before we leave, because it is cold outside tonight."
        cues = make_cues(text, 10, 14, config)
        self.assertGreater(len(cues), 1)
        self.assertEqual(" ".join(line for cue in cues for line in cue.lines), text)
        self.assertTrue(all(cue.duration <= 3 and cue.characters / cue.duration <= 10 for cue in cues))
        self.assertTrue(all(len(cue.lines) <= 2 and max(map(len, cue.lines)) <= 26 for cue in cues))
        self.assertEqual(cues[0].audio_start, 10)
        for current, following in zip(cues, cues[1:]):
            self.assertLess(current.audio_start, current.audio_end)
            self.assertEqual(current.audio_end, following.audio_start)
        self.assertEqual(cues[-1].audio_end, 14)

    def test_adaptive_cues_speed_up_when_waiting_and_leave_the_visible_cue_alone(self):
        config = PresentationConfig(adaptive=True)
        queue = PresentationQueue(config)
        text = "123456789 " * 6 + "12345678"
        first, second, third = [make_cues(text, i, i + 1, config)[0] for i in range(3)]
        queue.enqueue([first])
        queue.advance(0)
        queue.enqueue([replace(second, queued_at=0.2), third])
        self.assertFalse(queue.advance(3.9))
        self.assertEqual(queue.active.duration, 4.0)
        queue.advance(4)
        self.assertAlmostEqual(queue.active.duration, 68 / 23)
        queue.advance(7)
        self.assertEqual(queue.active.duration, 4.0)
        self.assertEqual(queue.stats.accelerated_cues, 1)
        self.assertEqual(queue.stats.catch_up_cues, 1)

    def test_adaptive_busy_pace_uses_twenty_characters_per_second(self):
        config = PresentationConfig(adaptive=True)
        queue = PresentationQueue(config)
        cue, = make_cues("123456789 " * 6 + "12345678", 0, 2, config)
        next_cue, = make_cues("123456789 " * 3 + "1234", 2, 3, config)
        queue.enqueue([cue, next_cue])
        queue.advance(0)
        self.assertAlmostEqual(queue.active.duration, 68 / 20)
        self.assertEqual(queue.stats.catch_up_cues, 0)

    def test_preserve_policy_warns_on_overload_and_retains_all_text(self):
        config = PresentationConfig(max_backlog_seconds=2.0)
        queue = PresentationQueue(config)
        cues = [make_cues(f"Short {index}.", index, index + 1, config)[0] for index in range(5)]
        notice = queue.enqueue(cues)
        self.assertEqual(notice.policy, "preserve")
        self.assertEqual(notice.dropped_cues, 0)
        self.assertEqual(queue.stats.max_queue_depth, 5)
        self.assertEqual(queue.stats.max_backlog_seconds, 5)
        for index, cue in enumerate(cues):
            self.assertTrue(queue.advance(index))
            self.assertEqual(queue.active, cue)
        self.assertEqual(queue.stats.overload_events, 1)

    def test_drop_oldest_bounds_waiting_time_preserves_active_and_reports_loss(self):
        config = PresentationConfig(max_duration=2, max_backlog_seconds=2, overload_policy="drop-oldest")
        queue = PresentationQueue(config)
        cues = [make_cues(f"Cue {index}.", index, index + 1, config)[0] for index in range(5)]
        queue.enqueue([cues[0]])
        queue.advance(0)
        notice = queue.enqueue(cues[1:])
        self.assertEqual(queue.active, cues[0])
        self.assertEqual(list(queue.pending), cues[3:])
        self.assertEqual(queue.backlog_seconds, 2.0)
        self.assertEqual(notice.dropped_cues, 2)
        self.assertEqual(notice.dropped_characters, sum(cue.characters for cue in cues[1:3]))
        self.assertEqual(queue.stats.dropped_cues, 2)

    def test_only_committed_dialogue_reaches_a_running_presentation(self):
        adapter = WhisperSegments(lambda text, start, end: self.queue.enqueue(
            make_cues(text, start, end, self.config)
        ))
        first = result("Wait for me.")
        adapter.update("", [result("An unfinished thought.", completed=False)])
        self.assertFalse(self.queue.advance(0))
        adapter.update("", [first, result("Changing text", 1, 2, completed=False)])
        self.assertTrue(self.queue.advance(1))
        adapter.update("", [first, result("I'm coming.", 1, 2)])
        self.assertFalse(self.queue.advance(1.5))
        self.assertEqual(self.queue.active.lines, ("Wait for me.",))
        self.assertTrue(self.queue.advance(2))
        self.assertEqual(self.queue.active.lines, ("I'm coming.",))
        self.assertEqual(self.queue.stats.submitted_cues, 2)


class TestSubtitlePresenter(unittest.TestCase):
    def test_a_slow_segmenter_does_not_block_translation_input(self):
        entered, release, submitted = Event(), Event(), Event()

        def split(*args):
            entered.set()
            release.wait(timeout=5)
            return make_cues(*args)

        def submit():
            presenter.submit("First cue.", 0, 1)
            submitted.set()

        with patch("utle_subtitles.presentation.make_cues", side_effect=split):
            presenter = SubtitlePresenter(PresentationConfig(), lambda cue: None)
            publisher = Thread(target=submit)
            try:
                publisher.start()
                self.assertTrue(entered.wait(timeout=3))
                self.assertTrue(submitted.wait(timeout=1))
            finally:
                release.set()
                publisher.join()
                presenter.close()

    def test_a_slow_renderer_does_not_block_translation_input(self):
        entered, release, submitted = Event(), Event(), Event()

        def render(cue):
            if cue is not None:
                entered.set()
                release.wait(timeout=5)

        presenter = SubtitlePresenter(PresentationConfig(), render)

        def submit_next():
            presenter.submit("Second cue.", 1, 2)
            submitted.set()

        publisher = Thread(target=submit_next)
        try:
            presenter.submit("First cue.", 0, 1)
            self.assertTrue(entered.wait(timeout=3))
            publisher.start()
            self.assertTrue(submitted.wait(timeout=1))
        finally:
            release.set()
            if publisher.ident is not None:
                publisher.join()
            presenter.close()


class TestLatencyTrace(unittest.TestCase):
    def test_decoding_and_finalization_are_reported_separately(self):
        trace = LatencyTrace()
        committed = result("Hello.", end=2)
        partial = result("Goodbye.", start=2, end=3, completed=False)
        with patch("whisper_live.backend.latency.monotonic", side_effect=[10, 10.25, 10.5, 10.75, 11]):
            trace.decode(lambda samples: [], None, 0, 2)
            trace.decode(lambda samples: [], None, 0, 3)
            annotated, draft = trace.segments_at_send([committed, partial])
        self.assertEqual(annotated["latency"], {
            "first_decode_at": 10,
            "first_decode_seconds": 0.25,
            "inference_seconds": 0.5,
            "finalization_seconds": 0.5,
            "sent_at": 11,
        })
        self.assertNotIn("latency", committed)
        self.assertIs(draft, partial)
