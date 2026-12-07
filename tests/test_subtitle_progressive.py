import unittest
from unittest.mock import Mock

from utle_subtitles.presentation import PresentationConfig, Cue
from utle_subtitles.progressive import ProgressiveDisplay
from utle_subtitles.whisper import WhisperSegments, _Segment


def raw(text, start, end, completed=False):
    return dict(text=text, start=start, end=end, completed=completed)


class TestProgressive(unittest.TestCase):
    def setUp(self):
        self.render = Mock()
        self.display = ProgressiveDisplay(PresentationConfig(), self.render)
        self.finals = []
        def final(text, start, end):
            self.finals.append(text)
            self.display.final(Cue((text,), 0, start, end))
        self.adapter = WhisperSegments(final, preview=self.display.update)

    def update(self, *segments):
        self.adapter.update('', segments)

    def test_prefix_during_continuous_speech(self):
        self.update(raw('We are testing', 0, 1))
        self.assertEqual(self.render.call_count, 0)
        self.update(raw('We are testing the microphone', 0, 2))
        self.assertEqual(self.render.call_args.args[0], ('~ We are testing',))
        self.assertEqual(self.finals, [])

    def test_duplicate_snapshot_does_not_confirm(self):
        a = raw('We are testing', 0, 1)
        self.update(a)
        self.update(a)
        self.assertEqual(self.render.call_count, 0)

    def test_revision_and_final_once(self):
        self.update(raw('We are testing', 0, 1))
        self.update(raw('We are testing audio', 0, 2))
        self.update(raw('They are testing audio', 0, 3))
        self.assertEqual(self.display.preview, '')
        final = raw('They are testing audio.', 0, 3, True)
        self.update(final)
        self.update(final)
        self.assertEqual(self.finals, ['They are testing audio.'])
        self.assertEqual(self.render.call_args.args[0], ('They are testing audio.',))

    def test_draft_never_exported_at_eof(self):
        self.update(raw('We are testing', 0, 1))
        self.update(raw('We are testing audio', 0, 2))
        self.adapter.finish()
        self.assertEqual(self.finals, [])

    def test_new_interval_requires_fresh_agreement(self):
        self.update(raw('We are testing', 0, 1))
        self.update(raw('We are testing again', 0, 2))
        self.update(raw('We are testing again', 3, 4))
        self.assertEqual(self.display.preview, '')

    def test_immediate_preview(self):
        d = ProgressiveDisplay(PresentationConfig(), self.render, agreement=1)
        d.update(_Segment('One two three', 0, 1))
        self.assertEqual(self.render.call_args.args[0], ('~ One two three',))

    def test_width_and_label(self):
        d = ProgressiveDisplay(PresentationConfig(line_width=12), self.render, agreement=1)
        d.update(_Segment('One two three four five six seven eight', 0, 1))
        lines = self.render.call_args.args[0]
        self.assertEqual(len(lines), 2)
        self.assertTrue(all(line.startswith('~ ') and len(line) <= 12 for line in lines))

    def test_final_only_retracts_preview(self):
        self.update(raw('We are testing', 0, 1))
        self.update(raw('We are testing again', 0, 2))
        self.update()
        self.assertEqual(self.display.preview, '')
        self.assertEqual(self.display.stats.retractions, 1)
