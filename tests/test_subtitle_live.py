import unittest
from unittest.mock import Mock, patch

from utle_subtitles.live import LivePresenter
from utle_subtitles.presentation import PresentationConfig
from utle_subtitles.whisper import WhisperSegments


class TestLivePresentation(unittest.TestCase):
    def make(self, mode='rolling', **kwargs):
        render = Mock()
        events = []
        presenter = LivePresenter(PresentationConfig(**kwargs), render, mode=mode, on_event=events.append)
        self.addCleanup(presenter.close)
        return presenter, render, events

    def test_immediate_rolling_without_waiting(self):
        p, r, e = self.make()
        p.submit('First sentence.', 0, 1)
        p.submit('Second sentence.', 1, 2)
        p.submit('Third sentence.', 2, 3)
        self.assertEqual(r.call_count, 3)
        self.assertEqual(r.call_args.args[0].lines, ('Second sentence.', 'Third sentence.'))
        self.assertTrue(all(x.queue_wait_seconds == 0 for x in e))
        self.assertEqual(p.stats().max_queue_depth, 0)

    def test_raw_preserves_full_segment(self):
        p, r, e = self.make('raw', line_width=10)
        text = 'A long sentence that should not be truncated.'
        p.submit(text, 0, 2)
        self.assertEqual(r.call_args.args[0].lines, (text,))
        p.close()
        self.assertEqual(r.call_count, 1)

    def test_overflow_reported_and_finalized_history_preserved(self):
        p, r, e = self.make(line_width=8)
        history = []
        def submit(text, start, end):
            history.append(text)
            p.submit(text, start, end)
        adapter = WhisperSegments(submit)
        segment = dict(text='one two three four five six seven', start=0, end=2, completed=True)
        adapter.update('', [segment])
        adapter.update('', [segment])
        self.assertEqual(history, [segment['text']])
        self.assertGreater(p.unshown_lines, 0)
        self.assertEqual(len(r.call_args.args[0].lines), 2)
        self.assertTrue(all(len(x) <= 8 for x in r.call_args.args[0].lines))

    def test_stale_timer_cannot_clear_new_text(self):
        with patch('utle_subtitles.live.Timer') as timer:
            p, r, e = self.make()
            p.submit('First.', 0, 1)
            old = timer.call_args.args[2][0]
            p.submit('Second.', 1, 2)
            new = timer.call_args.args[2][0]
            p._expire(old)
            self.assertEqual(r.call_count, 2)
            p._expire(new)
            self.assertIsNone(r.call_args.args[0])
            p.submit('Third.', 3, 4)
            self.assertEqual(r.call_args.args[0].lines, ('Third.',))

    def test_latency_uses_segment_end(self):
        with patch('utle_subtitles.live.monotonic', return_value=100):
            p, r, e = self.make('raw')
            p.advance_audio(5)
            p.submit('Hello.', 1, 3)
            self.assertEqual(e[0].latency_seconds, 2)
            self.assertEqual(e[0].queue_wait_seconds, 0)

    def test_control_characters_removed(self):
        p, r, e = self.make('raw')
        p.submit('Hello\x1bworld', 0, 1)
        self.assertEqual(r.call_args.args[0].lines, ('Helloworld',))
