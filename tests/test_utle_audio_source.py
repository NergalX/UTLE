import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

from utle_subtitles.audio_source import monitor_name, validate_wave, wave_chunks, stream_external


class TestAudioSources(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'input.wav'

    def make_wave(self, rate=16000):
        with wave.open(str(self.path), 'wb') as f:
            f.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
            f.writeframes(b'\x01\x00' * 4100)

    def test_monitor(self):
        with patch('utle_subtitles.audio_source.subprocess.check_output', return_value='sink\n'):
            self.assertEqual(monitor_name(), 'sink.monitor')
        self.assertEqual(monitor_name('other.monitor'), 'other.monitor')

    def test_reject_wrong_rate(self):
        self.make_wave(48000)
        with self.assertRaises(ValueError):
            validate_wave(self.path)

    def test_paced_wave_and_short_tail(self):
        self.make_wave()
        now = [0.0]
        def sleep(n):
            now[0] += n
        chunks = list(wave_chunks(self.path, 4096, lambda: True, clock=lambda: now[0], sleep=sleep))
        self.assertEqual([len(c) for c in chunks], [8192, 8])
        self.assertAlmostEqual(now[0], 4100 / 16000)

    def test_external_sends_end_then_closes(self):
        c = Mock()
        peer = Mock(recording=True)
        c.clients = [peer]
        c.bytes_to_float_array.return_value.tobytes.return_value = b'float'
        def send(data, unconditional=False):
            if unconditional:
                peer.recording = False
        c.multicast_packet.side_effect = send
        with patch('utle_subtitles.audio_source.wave_chunks', return_value=[b'\x00\x00']):
            stream_external(c, 'file', self.path)
        self.assertEqual(c.multicast_packet.call_args_list[0].args, (b'float',))
        self.assertEqual(c.multicast_packet.call_args_list[1].args, (b'END_OF_AUDIO', True))
        c.close_all_clients.assert_called_once()
        c.p.terminate.assert_called_once()

    def test_readiness_failure_cleans_up(self):
        c = Mock()
        c.clients = [Mock(recording=False, waiting=True)]
        with self.assertRaises(RuntimeError):
            stream_external(c, 'file', self.path)
        c.close_all_clients.assert_called_once()
        c.p.terminate.assert_called_once()
