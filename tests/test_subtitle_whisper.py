import unittest

from utle_subtitles.whisper import WhisperSegments


def segment(text, start, end, completed=True):
    return {"text": text, "start": str(start), "end": str(end), "completed": completed}


class TestWhisperSegments(unittest.TestCase):
    def setUp(self):
        self.emitted = []
        self.adapter = WhisperSegments(lambda *entry: self.emitted.append(entry))

    def update(self, *segments):
        self.adapter.update("Concatenated snapshot text is ignored.", segments)

    def test_cumulative_history_emits_every_new_commit_in_order(self):
        first = segment("First sentence.", 0, 1)
        second = segment("Second sentence.", 1, 2)
        third = segment("Third sentence.", 2, 3)
        self.update(first, segment("Tentative", 1, 1.5, completed=False))
        self.update(first, second, third, segment("Another guess", 3, 3.4, completed=False))
        self.update(second, third)
        self.assertEqual(self.emitted, [
            ("First sentence.", 0.0, 1.0),
            ("Second sentence.", 1.0, 2.0),
            ("Third sentence.", 2.0, 3.0),
        ])

    def test_repeated_words_at_new_audio_intervals_are_preserved(self):
        first = segment("Yes.", 0, 1)
        second = segment("Yes.", 1, 2)
        self.update(first)
        self.update(first, second)
        self.assertEqual(self.emitted, [("Yes.", 0.0, 1.0), ("Yes.", 1.0, 2.0)])

    def test_displayed_interval_is_not_rewritten(self):
        self.update(segment("Already presented.", 0, 1))
        self.update(segment("An edit to the same interval.", 0, 1))
        self.assertEqual(self.emitted, [("Already presented.", 0.0, 1.0)])

    def test_eof_emits_latest_partial_once(self):
        self.update(segment("Guessed something", 0, 1, completed=False))
        self.update(segment("Latest partial.", 0, 1.5, completed=False))
        self.assertEqual(self.emitted, [])
        self.adapter.finish()
        self.adapter.finish()
        self.update(segment("Later than EOF.", 1.5, 2))
        self.assertEqual(self.emitted, [("Latest partial.", 0.0, 1.5)])

    def test_eof_does_not_duplicate_a_covered_partial(self):
        self.update(segment("A different early guess", 1, 2, completed=False))
        self.update(segment("Final text here.", 0.9, 2))
        self.adapter.finish()
        self.assertEqual(self.emitted, [("Final text here.", 0.9, 2.0)])

    def test_eof_can_trim_committed_prefix_from_pending_tail(self):
        self.update(segment("Hello world.", 0, 2),
                    segment("Hello, world with extra words.", 0, 4, completed=False))
        self.adapter.finish()
        self.assertEqual(self.emitted, [
            ("Hello world.", 0.0, 2.0),
            ("with extra words.", 2.0, 4.0),
        ])

    def test_final_only_snapshot_retracts_previous_partial(self):
        final = segment("Hello world.", 0, 2)
        self.update(final, segment("Speculative ending.", 2, 4, completed=False))
        self.update(final)
        self.adapter.finish()
        self.assertEqual(self.emitted, [("Hello world.", 0.0, 2.0)])

    def test_eof_preserves_a_distinct_trailing_partial_despite_timing_overlap(self):
        self.update(segment("Final first phrase.", 0, 2), segment("New ending.", 1.9, 3, completed=False))
        self.adapter.finish()
        self.assertEqual(self.emitted, [
            ("Final first phrase.", 0.0, 2.0),
            ("New ending.", 2.0, 3.0),
        ])

    def test_empty_partial_retracts_the_previous_hypothesis(self):
        self.update(segment("Unstable phrase", 0, 1, completed=False))
        self.update(segment(" ", 0, 1.5, completed=False))
        self.adapter.finish()
        self.assertEqual(self.emitted, [])

    def test_malformed_segments_leave_adjacent_valid_segments_intact(self):
        first = segment("Hello.", 0, 1)
        malformed = segment("Broken", "nan", 2)
        second = segment(" Goodbye.\n  See you. ", 2, 3)
        with self.assertLogs("utle_subtitles.whisper", level="WARNING"):
            self.update(first, malformed, second)
        self.assertEqual(self.emitted, [("Hello.", 0.0, 1.0), ("Goodbye. See you.", 2.0, 3.0)])


if __name__ == "__main__":
    unittest.main()
