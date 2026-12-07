import io
import unittest
from unittest.mock import patch, Mock

from utle_subtitles.terminal import TerminalSurface
from utle_subtitles.progressive import ProgressiveDisplay
from utle_subtitles.presentation import PresentationConfig, Cue
from utle_subtitles.whisper import WhisperSegments


class TTY(io.StringIO):
    def isatty(self):
        return True


class TestTerminalSurface(unittest.TestCase):
    def test_two_fixed_rows_and_restore(self):
        out = TTY()
        surface = TerminalSurface(out, refresh_seconds=0)
        surface.draw(('first', 'second'))
        surface.draw(('first', 'second'))
        surface.draw(('third',), immediate=True)
        surface.close()
        self.assertEqual(surface.frames, 2)
        self.assertEqual(out.getvalue().count('\x1b[?1049h'), 1)
        self.assertIn('\x1b[2;1H\x1b[2K', out.getvalue())
        self.assertNotIn('\n', out.getvalue())
        self.assertNotIn('\x1b[2J', out.getvalue())
        self.assertTrue(out.getvalue().endswith('\x1b[?25h\x1b[?1049l'))

    def test_non_tty_does_not_print_escape_codes(self):
        out = io.StringIO()
        surface = TerminalSurface(out)
        surface.draw(('preview',))
        surface.close()
        self.assertEqual(out.getvalue(), '')

    def test_latest_preview_coalesces_and_final_bypasses_timer(self):
        out = TTY()
        with patch('utle_subtitles.terminal.monotonic', return_value=10), \
             patch('utle_subtitles.terminal.Timer') as timer:
            surface = TerminalSurface(out)
            surface.draw(('first',))
            surface.draw(('~ second',))
            surface.draw(('~ third',))
            timer.assert_called_once()
            _, callback, args = timer.call_args.args
            surface.draw(('final',), immediate=True)
            callback(*args)  # stale timer cannot restore obsolete preview
            surface.close()
        self.assertEqual(surface.frames, 2)
        self.assertNotIn('~ second', out.getvalue())
        self.assertNotIn('~ third', out.getvalue())
        self.assertIn('final', out.getvalue())

    def test_timer_paints_latest_pending_frame(self):
        out = TTY()
        with patch('utle_subtitles.terminal.monotonic', return_value=10), \
             patch('utle_subtitles.terminal.Timer') as timer:
            surface = TerminalSurface(out)
            surface.draw(('first',))
            surface.draw(('~ second',))
            surface.draw(('~ third',))
            _, callback, args = timer.call_args.args
            callback(*args)
            surface.close()
        self.assertEqual(surface.frames, 2)
        self.assertNotIn('~ second', out.getvalue())
        self.assertIn('~ third', out.getvalue())

    def test_atomic_final_and_preview_snapshot(self):
        draw = Mock()
        d = ProgressiveDisplay(PresentationConfig(), draw, agreement=1)
        adapter = WhisperSegments(lambda text, start, end: d.final(Cue((text,), 0, start, end)), preview=d.update)
        def segment(text, start, end, completed=False):
            return dict(text=text, start=start, end=end, completed=completed)
        with d.batch():
            adapter.update('', [segment('Hello there', 0, 1)])
        draw.reset_mock()
        with d.batch():
            adapter.update('', [segment('Hello there.', 0, 1, True), segment('Next phrase', 1, 2)])
        draw.assert_called_once_with(('Hello there.', '~ Next phrase'))
        draw.reset_mock()
        with d.batch():
            adapter.update('', [segment('Hello there.', 0, 1, True), segment('Next phrase', 1, 2)])
        draw.assert_not_called()

    def test_earlier_final_preserves_later_preview_agreement(self):
        draw = Mock()
        d = ProgressiveDisplay(PresentationConfig(), draw, agreement=2)
        adapter = WhisperSegments(lambda text, start, end: d.final(Cue((text,), 0, start, end)), preview=d.update)
        def segment(text, start, end, completed=False):
            return dict(text=text, start=start, end=end, completed=completed)
        with d.batch():
            adapter.update('', [segment('Next phrase here', 2, 3)])
        with d.batch():
            adapter.update('', [segment('Next phrase here again', 2, 4)])
        with d.batch():
            adapter.update('', [segment('Earlier final.', 0, 2, True), segment('Next phrase here again', 2, 4)])
        self.assertEqual(d.preview, 'Next phrase here')
        self.assertNotIn('Earlier final.', d.final_lines)
        self.assertEqual(d.stats.stale_finals, 1)
