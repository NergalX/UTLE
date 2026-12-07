import unittest
from unittest.mock import Mock

from utle_subtitles.presentation import Cue, PresentationConfig
from utle_subtitles.progressive import ProgressiveDisplay
from utle_subtitles.whisper import WhisperSegments, _Segment


def raw(text, start, end, completed=False):
    return dict(text=text, start=start, end=end, completed=completed)


class TestTemporalDisplay(unittest.TestCase):
    def setUp(self):
        self.render = Mock()
        self.d = ProgressiveDisplay(PresentationConfig(), self.render, agreement=1)
        self.archive = []
        def final(text, start, end):
            self.archive.append((text, start, end))
            self.d.final(Cue((text,), 0, start, end))
        self.a = WhisperSegments(final, preview=self.d.update)

    def snapshot(self, *segments):
        with self.d.batch():
            self.a.update('', segments)

    def test_old_final_archived_without_resurrection(self):
        self.snapshot(raw('Newest draft', 4, 6))
        self.render.reset_mock()
        self.snapshot(raw('Old phrase.', 0, 3, True))
        self.assertEqual(self.archive, [('Old phrase.', 0, 3)])
        self.assertEqual(self.d.stats.stale_finals, 1)
        self.assertEqual(self.d.preview, 'Newest draft')
        self.render.assert_not_called()
        self.snapshot(raw('Old phrase.', 0, 3, True))
        self.render.assert_not_called()

    def test_current_final_replaces_preview(self):
        self.snapshot(raw('Newest draft', 4, 6))
        self.snapshot(raw('Corrected final.', 4, 6, True))
        self.assertEqual(self.d.lines, ('Corrected final.',))
        self.assertEqual(self.d.stats.visible_finals, 1)

    def test_old_preview_and_shorter_interval_ignored(self):
        self.d.update(_Segment('Newest draft', 4, 6))
        self.render.reset_mock()
        self.d.update(_Segment('Old draft', 1, 3))
        self.d.update(_Segment('Shorter draft', 4, 5))
        self.assertEqual(self.d.stats.stale_previews, 2)
        self.render.assert_not_called()

    def test_watermark_survives_retraction(self):
        self.d.update(_Segment('Newest draft', 4, 6))
        self.d.update(None)
        self.d.update(_Segment('Old draft', 1, 3))
        self.assertEqual(self.d.lines, ())
        self.assertEqual(self.d.watermark, 4)

    def test_hidden_context_never_reappears(self):
        self.d.final(Cue(('Old finalized phrase.',), 0, 0, 1))
        self.d.update(_Segment('A long new translation with enough words to fill two rows and displace old context entirely', 1, 4))
        self.assertEqual(self.d.final_lines, ())
        self.d.update(_Segment('New phrase', 1, 5))
        self.assertEqual(self.d.lines, ('~ New phrase',))
        self.d.update(None)
        self.assertEqual(self.d.lines, ())

    def test_genuine_repeated_speech_is_not_deduplicated_by_text(self):
        self.snapshot(raw('Yes indeed.', 0, 1, True))
        self.snapshot(raw('Yes indeed.', 1, 2, True))
        self.assertEqual(len(self.archive), 2)
        self.assertEqual(self.d.stats.visible_finals, 2)

    def test_ambiguous_merged_final_is_history_only(self):
        self.snapshot(raw('Newest draft', 4, 6))
        self.snapshot(raw('Earlier and newest combined.', 2, 7, True))
        self.assertEqual(len(self.archive), 1)
        self.assertEqual(self.d.stats.stale_finals, 1)
        self.assertNotIn('Earlier and newest combined.', self.d.lines)

    def test_new_segment_advances_after_old_final(self):
        self.snapshot(raw('Newest draft', 4, 6))
        self.snapshot(raw('Old phrase.', 0, 3, True), raw('Later draft', 6, 8))
        self.assertEqual(self.d.lines, ('~ Newest draft', '~ Later draft'))
        self.assertEqual(self.d.watermark, 6)
