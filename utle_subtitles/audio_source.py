"""External PCM sources for UTLE; no changes to WhisperLive's transport."""
import os
import select
import subprocess
import time
import wave
from contextlib import contextmanager

RATE = 16000


def monitor_name(device=None):
    if device is None:
        device = subprocess.check_output(['pactl', 'get-default-sink'], text=True).strip()
    if not device:
        raise ValueError('No audio output selected')
    return device if device.endswith('.monitor') else device + '.monitor'


def validate_wave(path):
    with wave.open(str(path), 'rb') as f:
        if (f.getframerate(), f.getnchannels(), f.getsampwidth(), f.getcomptype()) != (RATE, 1, 2, 'NONE'):
            raise ValueError('WAV must be uncompressed PCM16, mono, 16000 Hz')


def wave_chunks(path, frames, active, *, clock=time.monotonic, sleep=time.sleep):
    validate_wave(path)
    with wave.open(str(path), 'rb') as f:
        deadline = clock()
        while active():
            data = f.readframes(frames)
            if not data:
                break
            deadline += len(data) / (2 * RATE)
            while active() and clock() < deadline:
                sleep(min(0.05, max(0, deadline - clock())))
            if active():
                yield data


@contextmanager
def system_chunks(device, frames, active):
    source = monitor_name(device)
    proc = subprocess.Popen(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error',
                             '-f', 'pulse', '-i', source, '-ar', str(RATE), '-ac', '1',
                             '-f', 's16le', '-c:a', 'pcm_s16le', 'pipe:1'], stdout=subprocess.PIPE)
    def chunks():
        pending = bytearray()
        size = frames * 2
        while active():
            if not select.select([proc.stdout], [], [], 0.2)[0]:
                continue
            data = os.read(proc.stdout.fileno(), size - len(pending))
            if not data:
                raise RuntimeError('FFmpeg system audio capture ended unexpectedly')
            pending.extend(data)
            if len(pending) == size:
                yield bytes(pending)
                pending.clear()
    try:
        yield chunks()
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        proc.stdout.close()


def stream_external(client, source, audio_file=None, device=None, *, ready_timeout=30, drain_timeout=15):
    """Keep native translate=True and route all PCM via the existing multicast hook."""
    active = lambda: any(c.recording for c in client.clients)
    try:
        deadline = time.monotonic() + ready_timeout
        while not active():
            if any(c.waiting or c.server_error for c in client.clients):
                raise RuntimeError('WhisperLive rejected session')
            if time.monotonic() >= deadline:
                raise TimeoutError('WhisperLive readiness timeout')
            time.sleep(0.05)
        print('[INFO]: Server Ready!', flush=True)
        def send(chunks):
            for data in chunks:
                client.multicast_packet(client.bytes_to_float_array(data).tobytes())
        try:
            if source == 'file':
                send(wave_chunks(audio_file, client.chunk, active))
            else:
                with system_chunks(device, client.chunk, active) as chunks:
                    send(chunks)
        except KeyboardInterrupt:
            client.interrupted = True
        if not active():
            raise RuntimeError('WhisperLive disconnected before end of input')
        client.multicast_packet(b'END_OF_AUDIO', True)
        deadline = time.monotonic() + drain_timeout
        while active() and time.monotonic() < deadline:
            time.sleep(0.05)
        if active():
            raise TimeoutError('WhisperLive end-of-stream drain timed out')
    finally:
        try:
            client.close_all_clients()
        finally:
            client.p.terminate()
