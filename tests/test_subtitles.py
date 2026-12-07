import io
import os
import sys
import unittest
from contextlib import ExitStack, redirect_stdout
from types import SimpleNamespace
from unittest.mock import Mock, patch

from run_subtitles import CaptionDisplay, main


CLEAR = "\033[H\033[2J"


def segment(text, start=0, end=3, completed=False):
    return {"text": text, "start": str(start), "end": str(end), "completed": completed}


class TestSubtitleCommand(unittest.TestCase):
    def test_finalization_threshold_is_forwarded_to_whisperlive(self):
        connected = Mock()

        class Client:
            def __init__(self, *args, **kwargs):
                connected(*args, **kwargs)

            def __call__(self):
                pass

        for flags, expected in (([], 10), (["--same-output-threshold", "4"], 4)):
            with self.subTest(flags=flags), patch.object(sys, "argv", ["run_subtitles.py", *flags]), \
                    patch.dict(sys.modules, {"whisper_live.client": SimpleNamespace(TranscriptionClient=Client)}):
                main()
                self.assertEqual(connected.call_args.kwargs["same_output_threshold"], expected)


class TestCaptionDisplay(unittest.TestCase):
    def setUp(self):
        contexts = ExitStack()
        self.addCleanup(contexts.close)
        self.output = contexts.enter_context(redirect_stdout(io.StringIO()))
        self.terminal_size = contexts.enter_context(patch(
            "run_subtitles.shutil.get_terminal_size", return_value=os.terminal_size((80, 24)),
        ))
        self.clock = contexts.enter_context(patch("run_subtitles.monotonic", return_value=100.0))
        self.timer = contexts.enter_context(patch("run_subtitles.Timer", side_effect=lambda *_: Mock()))
        self.display = CaptionDisplay()
        self.addCleanup(self.display.close)

    def update(self, *segments):
        self.display.update("", segments)

    def expire(self, call, when):
        self.clock.return_value = when
        _, callback, args = call.args
        callback(*args)

    def test_latest_caption_replaces_both_rows(self):
        self.update(segment("Old subtitle."), segment("a " * 70, start=3, end=6))
        self.clock.return_value = 102.0
        self.update(segment("A short reply.", start=6, end=7))
        _, long_caption, short_caption = self.output.getvalue().split(CLEAR)
        self.assertEqual(len(long_caption.splitlines()), 2)
        self.assertTrue(all(len(line) <= 42 for line in long_caption.splitlines()))
        self.assertNotIn("Old subtitle", long_caption)
        self.assertEqual(short_caption, "A short reply.")

    def test_wide_characters_fit_a_narrow_terminal(self):
        self.terminal_size.return_value = os.terminal_size((9, 24))
        self.update(segment("字幕中文字幕"))
        self.assertEqual(self.output.getvalue(), CLEAR + "字幕中文\n字幕")

    def test_duplicate_and_finalization_do_not_restart_an_expired_caption(self):
        self.update(segment("Same caption.", start=2, end=4))
        self.update(segment("  Same caption.  ", start=2, end=4.5))
        self.expire(self.timer.call_args, 102.0)
        self.update(segment("Same caption.", start=1.9, end=4, completed=True))
        self.timer.assert_called_once()
        self.assertEqual(self.output.getvalue(), CLEAR + "Same caption." + CLEAR)

    def test_old_history_and_timer_do_not_replace_current_caption(self):
        old = segment("Previous line.", completed=True)
        self.update(old)
        first_timer = self.timer.call_args
        self.clock.return_value = 101.0
        self.update(old, segment("New line.", start=3, end=5))
        self.update(old)
        self.expire(first_timer, 102.0)
        self.assertTrue(self.output.getvalue().endswith(CLEAR + "Previous line. New line."))
        self.expire(self.timer.call_args, 102.0)
        self.assertTrue(self.output.getvalue().endswith(CLEAR + "New line."))
        self.expire(self.timer.call_args, 103.0)
        self.assertTrue(self.output.getvalue().endswith("New line." + CLEAR))

    def test_identical_words_can_be_a_new_utterance(self):
        self.update(segment("Yes."))
        self.expire(self.timer.call_args, 102.0)
        self.update(segment("Yes.", start=10, end=11))
        self.assertEqual(self.timer.call_count, 2)
        self.assertEqual(self.output.getvalue(), CLEAR + "Yes." + CLEAR + CLEAR + "Yes.")

    def test_counting_words_expire_individually_even_during_revisions(self):
        self.update(segment("5"))
        self.assertEqual(self.timer.call_args.args[0], 2)
        self.clock.return_value = 100.5
        self.update(segment("5 6", end=3.5))
        self.clock.return_value = 101.0
        self.update(segment("5 6 7", end=4))
        self.clock.return_value = 101.5
        self.update(segment("5 6 Seven 8", end=4.5))

        for when, text in ((102.0, "6 Seven 8"), (102.5, "Seven 8"), (103.0, "8"), (103.5, "")):
            with self.subTest(when=when):
                self.expire(self.timer.call_args, when)
                self.assertEqual(self.output.getvalue().split(CLEAR)[-1], text)

    def test_late_revisions_during_silence_do_not_bring_words_back(self):
        self.display.advance_audio(1.0)
        self.update(segment("Well, you can write.", start=0, end=1))
        self.expire(self.timer.call_args, 102.0)
        self.clock.return_value = 103.0
        self.display.advance_audio(3.0)
        self.update(segment("Well, can you write something?", start=0, end=1.1))
        self.assertEqual(self.output.getvalue(), CLEAR + "Well, you can write." + CLEAR)
        self.update(segment("Hello again.", start=3, end=4))
        self.assertTrue(self.output.getvalue().endswith(CLEAR + "Hello again."))

    def test_close_clears_caption_and_ignores_late_updates(self):
        self.update(segment("Still here."))
        self.display.close()
        self.expire(self.timer.call_args, 102.0)
        self.update(segment("Late update.", start=4, end=7))
        self.timer.assert_called_once()
        self.assertEqual(self.output.getvalue(), CLEAR + "Still here." + CLEAR)
