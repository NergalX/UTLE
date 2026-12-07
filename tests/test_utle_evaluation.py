import json
import tempfile
import unittest
from pathlib import Path
from utle_subtitles.evaluation import chrf, evaluate, union, percentile

class EvaluationTests(unittest.TestCase):
    def test_identical(self):
        self.assertAlmostEqual(chrf('Hello world','hello WORLD!'),1)
        self.assertEqual(chrf('hello',''),0)
    def test_union(self):
        self.assertEqual(union([(0,2),(1,3),(4,5)]),[(0,3),(4,5)])
    def test_percentile(self):
        self.assertAlmostEqual(percentile([0,10],.95),9.5)
    def test_evaluation(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d)/'ref.srt'; e=Path(d)/'events.jsonl'
            r.write_text('1\n00:00:00,000 --> 00:00:02,000\nHello world\n')
            events=[dict(kind='session',audio_sent=0,source='file',model='small'),dict(kind='final',audio_sent=3,start=0,end=2,text='Hello world')]
            e.write_text('\n'.join(map(json.dumps,events)))
            result=evaluate(e,r,expected_seconds=3)
            self.assertTrue(result['complete']); self.assertEqual(result['temporal_coverage'],1)
            self.assertAlmostEqual(result['reward'],98.5)
            self.assertIsNone(evaluate(e,r,expected_seconds=5)['reward'])
            self.assertEqual(len(result['groups']),1)
