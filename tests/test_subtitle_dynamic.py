import unittest
from unittest.mock import Mock, patch

from utle_subtitles.presentation import Cue, PresentationConfig
from utle_subtitles.progressive import ProgressiveDisplay
from utle_subtitles.whisper import _Segment


class TestDynamicWindow(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        clock = patch('utle_subtitles.progressive.monotonic', side_effect=lambda: self.now)
        timer = patch('utle_subtitles.progressive.Timer')
        clock.start()
        self.timer = timer.start()
        self.addCleanup(clock.stop)
        self.addCleanup(timer.stop)
        self.d = ProgressiveDisplay(PresentationConfig(), Mock(), agreement=1)
        self.addCleanup(self.d.close)

    def tick(self, seconds):
        self.now += seconds
        if self.d._timer is not None:
            _, callback, args = self.timer.call_args.args
            callback(*args)

    def test_upper_final_expires_while_lower_changes(self):
        self.d.final(Cue(('Old final.',), 0, 0, 1))
        self.now += 2
        self.d.update(_Segment('New draft', 1, 2))
        self.now += 1
        self.d.update(_Segment('New draft growing', 1, 3))
        self.tick(2.1)
        self.assertEqual(self.d.lines, ('~ New draft growing',))
        self.assertEqual(self.d.stats.expired_context_rows, 1)

    def test_no_new_events_clears_display(self):
        self.d.update(_Segment('Current draft', 1, 2))
        self.tick(5.1)
        self.assertEqual(self.d.lines, ())
        self.assertEqual(self.d.stats.expired_draft_rows, 1)

    def test_duplicate_does_not_renew_lifetime(self):
        segment = _Segment('Current draft', 1, 2)
        self.d.update(segment)
        self.now += 3
        self.d.update(segment)
        self.tick(2.1)
        self.assertEqual(self.d.lines, ())
        self.d.update(_Segment('Current draft', 1, 3))
        self.assertEqual(self.d.lines, ())

    def test_promotion_preserves_label_and_reading_grace(self):
        self.d.update(_Segment('First draft', 1, 2))
        self.now += 4.8
        self.d.update(_Segment('Second draft', 2, 3))
        self.assertEqual(self.d.lines, ('~ First draft', '~ Second draft'))
        self.tick(0.3)
        self.assertEqual(self.d.lines, ('~ First draft', '~ Second draft'))
        self.tick(1.3)
        self.assertEqual(self.d.lines, ('~ Second draft',))
        self.assertEqual(self.d.stats.promoted_rows, 1)

    def test_changed_text_after_expiry_can_appear(self):
        self.d.update(_Segment('Current draft', 1, 2))
        self.tick(5.1)
        self.d.update(_Segment('Corrected draft', 1, 3))
        self.assertEqual(self.d.lines, ('~ Corrected draft',))

    def test_old_final_does_not_reappear(self):
        self.d.update(_Segment('First draft', 1, 2))
        self.d.update(_Segment('Second draft', 2, 3))
        self.tick(5.1)
        self.d.final(Cue(('Old confirmed.',), 0, 1, 2))
        self.assertEqual(self.d.lines, ())
        self.assertEqual(self.d.stats.stale_finals, 1)

    def test_close_invalidates_timer(self):
        self.d.update(_Segment('Current draft', 1, 2))
        _, callback, args = self.timer.call_args.args
        self.d.close()
        self.d.render.reset_mock()
        self.now += 5
        callback(*args)
        self.d.render.assert_not_called()

    def test_unchanged_upper_draft_expires_separately(self):
        self.d.close()
        self.d = ProgressiveDisplay(PresentationConfig(line_width=12), Mock(), agreement=1)
        self.d.update(_Segment('One two three four', 1, 2))
        upper = self.d.lines[0]
        self.now += 3
        self.d.update(_Segment('One two three five', 1, 3))
        self.assertEqual(self.d.lines[0], upper)
        self.tick(2.1)
        self.assertEqual(self.d.lines, ('~ three five',))

    def test_latest_draft_survives_unchanged_prefix_during_progress(self):
        self.d.agreement = 2
        from collections import deque
        self.d.history = deque(maxlen=2)
        self.d.update(_Segment('Current draft one', 1, 2))
        self.d.update(_Segment('Current draft two', 1, 3))
        self.now += 4.8
        self.d.update(_Segment('Current draft three', 1, 4))
        self.tick(0.4)
        self.assertEqual(self.d.lines, ('~ Current draft',))
        self.tick(4.7)
        self.assertEqual(self.d.lines, ())

    def test_single_row_becoming_upper_gets_reading_grace(self):
        self.d.close()
        self.d = ProgressiveDisplay(PresentationConfig(line_width=12), Mock(), agreement=1)
        self.d.update(_Segment('One two', 1, 2))
        self.now += 4.8
        self.d.update(_Segment('One two three four', 1, 3))
        self.tick(0.3)
        self.assertEqual(self.d.lines, ('~ One two', '~ three four'))
        self.tick(1.3)
        self.assertEqual(self.d.lines, ('~ three four',))
        self.assertEqual(self.d.stats.reading_extensions, 1)

    def test_longer_context_gets_longer_reading_target(self):
        self.assertAlmostEqual(self.d._reading_target('~ short'), 1.5)
        self.assertAlmostEqual(self.d._reading_target('~ ' + 'x' * 40), 40 / 17)

    def test_stale_events_do_not_renew_idle(self):
        self.d.update(_Segment('Current draft', 2, 3))
        self.now += 4.8
        self.d.update(_Segment('Old draft', 0, 1))
        self.tick(0.3)
        self.assertEqual(self.d.lines, ())
        self.assertEqual(self.d.stats.idle_clears, 1)

    def test_new_content_can_replace_before_reading_target(self):
        self.d.update(_Segment('First draft', 1, 2))
        self.d.update(_Segment('Second draft', 2, 3))
        self.d.update(_Segment('Third draft', 3, 4))
        self.assertEqual(self.d.lines, ('~ Second draft', '~ Third draft'))

    def test_idle_separate_from_context_timeout(self):
        self.d.close()
        self.d = ProgressiveDisplay(PresentationConfig(), Mock(), agreement=1,
                                    context_seconds=2, silence_seconds=5)
        self.d.update(_Segment('Current draft', 1, 2))
        self.tick(2.1)
        self.assertEqual(self.d.lines, ('~ Current draft',))
        self.tick(3)
        self.assertEqual(self.d.lines, ())

    def test_first_agreement_after_long_wait_is_visible(self):
        from collections import deque
        self.d.agreement = 2
        self.d.history = deque(maxlen=2)
        self.d.update(_Segment('Current draft', 1, 2))
        self.now += 6
        self.d.update(_Segment('Current draft', 1, 3))
        self.assertEqual(self.d.lines, ('~ Current draft',))
        self.tick(5.1)
        self.assertEqual(self.d.lines, ())

    def test_invalid_timeouts(self):
        for option in ('context_seconds', 'silence_seconds', 'reading_min_seconds'):
            for value in (0, -1, float('nan'), float('inf')):
                with self.subTest(option=option, value=value), self.assertRaises(ValueError):
                    ProgressiveDisplay(PresentationConfig(), Mock(), **{option: value})
