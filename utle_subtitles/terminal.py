"""Persistent two-row terminal surface; never clear the entire screen per update."""
import sys
from threading import RLock, Timer
from time import monotonic


class TerminalSurface:
    """Coalesce preview frames; final frames bypass the refresh interval.

    Non-TTY streams deliberately receive no frames; callers log final text once.
    An alternate screen prevents subtitle updates from growing scrollback.
    """
    def __init__(self, file=None, *, refresh_seconds=0.1):
        self.file = sys.stdout if file is None else file
        self.interactive = bool(self.file.isatty())
        self.refresh_seconds = refresh_seconds
        self._lock = RLock()
        self._last = None
        self._last_time = float('-inf')
        self._pending = None
        self._timer = None
        self._generation = 0
        self._opened = False
        self._closed = False
        self.frames = 0
        self.coalesced = 0

    def _cancel(self):
        self._generation += 1
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self._pending = None

    def _paint(self, lines):
        if lines == self._last:
            return
        if not self._opened:
            self.file.write('\x1b[?1049h\x1b[?25l')
            self._opened = True
        rows = tuple(lines[:2]) + ('',) * (2 - len(lines[:2]))
        # Absolute positions; no newline, scroll, or full-screen clear.
        self.file.write(''.join(f'\x1b[{i};1H\x1b[2K{line}' for i, line in enumerate(rows, 1)))
        self.file.flush()
        self._last = lines
        self._last_time = monotonic()
        self.frames += 1

    def _flush(self, generation):
        with self._lock:
            if self._closed or generation != self._generation:
                return
            lines = self._pending
            self._cancel()
            if lines is not None:
                self._paint(lines)

    def draw(self, lines, *, immediate=False):
        with self._lock:
            if self._closed or not self.interactive:
                return
            lines = tuple(lines)
            if lines == self._last:
                self._cancel()
                return
            remaining = self.refresh_seconds - (monotonic() - self._last_time)
            if immediate or remaining <= 0 or not lines:
                self._cancel()
                self._paint(lines)
            else:
                self.coalesced += 1
                self._pending = lines
                if self._timer is None:
                    self._timer = Timer(remaining, self._flush, (self._generation,))
                    self._timer.daemon = True
                    self._timer.start()

    def close(self):
        with self._lock:
            self._closed = True
            self._cancel()
            if self._opened:
                self.file.write('\x1b[?25h\x1b[?1049l')
                self.file.flush()
                self._opened = False
