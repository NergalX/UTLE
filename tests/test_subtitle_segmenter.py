import unittest

from utle_subtitles.segmenter import split_cues


class TestSubtitleSegmenter(unittest.TestCase):
    def split(self, text, width=42, lines=2, characters=119):
        cues = split_cues(text, line_width=width, max_lines=lines, max_characters=characters)
        for cue in cues:
            self.assertTrue(1 <= len(cue) <= lines)
            self.assertTrue(all(1 <= len(line) <= width for line in cue))
            self.assertLessEqual(len(" ".join(cue)), characters)
        return cues

    @staticmethod
    def text(cues):
        return " ".join(line for cue in cues for line in cue)

    def test_wraps_a_complete_sentence_without_losing_words(self):
        source = "Please bring the drink for your brother when you come to the theater."
        cues = self.split(source)
        self.assertEqual(len(cues), 1)
        self.assertEqual(len(cues[0]), 2)
        self.assertEqual(self.text(cues), source)

    def test_prefers_a_sentence_boundary(self):
        source = "We can wait. I would prefer to ask the driver to take us back before sunrise."
        cues = self.split(source, width=24)
        self.assertEqual(cues[0], ("We can wait.",))
        self.assertEqual(self.text(cues), source)

    def test_splits_a_long_sentence_at_a_clause(self):
        source = "I brought the keys, but she forgot the map at home."
        cues = self.split(source, width=18)
        self.assertEqual(" ".join(cues[0]), "I brought the keys,")
        self.assertEqual(" ".join(cues[1]), "but she forgot the map at home.")

    def test_abbreviation_does_not_end_the_cue(self):
        source = "I know Dr. Rivera will meet us shortly at the theater door."
        cues = self.split(source, width=19)
        self.assertIn("Dr. Rivera", " ".join(cues[0]))
        self.assertEqual(self.text(cues), source)

    def test_short_sentences_can_share_one_cue(self):
        self.assertEqual(self.split("Yes.\n\nNo.\tGo!"), [("Yes. No. Go!",)])
        self.assertEqual(self.split(" \t\n"), [])

    def test_character_budget_includes_spaces_and_punctuation(self):
        source = "One, two, three, four, five, six, seven, eight, nine, ten."
        cues = self.split(source, lines=1, characters=15)
        self.assertGreater(len(cues), 1)
        self.assertEqual(self.text(cues), source)

    def test_splits_an_oversized_token_without_truncation(self):
        token = "abcdefghijklmno123456789123456789"
        self.assertEqual(self.text(self.split(token, width=7)).replace(" ", ""), token)

    def test_accounts_for_wide_terminal_glyphs(self):
        self.assertEqual(self.split("漢字漢字", width=4), [("漢字", "漢字")])
        self.assertEqual(self.split("漢字", width=4, characters=2), [("漢字",)])
