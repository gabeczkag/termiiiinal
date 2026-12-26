"""Termiiiinal — prawdziwa sesja PTY (forkpty + pętla zdarzeń GLib)."""
from __future__ import annotations

import codecs
import fcntl
import os
import pty
import signal
import struct
import termios

from gi.repository import GLib

from . import VERSION


class PtySession:
    """Uruchamia proces w pseudoterminalu i asynchronicznie wymienia dane."""

    def __init__(self, argv, cwd=None, env=None, cols=80, rows=24,
                 on_data=None, on_exit=None):
        self.argv = list(argv)
        self.cwd = cwd or os.path.expanduser("~")
        self.extra_env = dict(env or {})
        self.cols = max(2, int(cols))
        self.rows = max(1, int(rows))
        self.px_w = 0
        self.px_h = 0
        self.on_data = on_data
        self.on_exit = on_exit

        self.pid = None
        self.fd = None
        self.exit_code = None
        self.exit_signal = None
        self._exited = False
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._outbuf = bytearray()
        self._in_id = None
        self._out_id = None
        self._child_id = None
        self._kill_id = None

    # ---------------------------------------------------------------- start
    def start(self) -> None:
        env = os.environ.copy()
        env.update({
            "TERM": "xterm-256color",
            "COLORTERM": "truecolor",
            "TERM_PROGRAM": "Termiiiinal",
            "TERM_PROGRAM_VERSION": VERSION,
            "TERMIIIINAL": "1",
        })
        if not (env.get("LANG") or env.get("LC_ALL") or env.get("LC_CTYPE")):
            env["LANG"] = "C.UTF-8"
        env.update(self.extra_env)

        pid, fd = pty.fork()
        if pid == 0:  # proces potomny
            # Ustaw rozmiar okna od razu w dziecku, zanim shell wystartuje
            # (inaczej np. fastfetch może zdążyć odczytać 0x0 lub stary rozmiar).
            try:
                fcntl.ioctl(0, termios.TIOCSWINSZ,
                            struct.pack("HHHH", self.rows, self.cols,
                                        self.px_w, self.px_h))
            except OSError:
                pass
            try:
                os.chdir(self.cwd)
            except OSError:
                pass
            try:
                os.execvpe(self.argv[0], self.argv, env)
            except Exception as exc:  # noqa: BLE001
                try:
                    os.write(2, f"termiiiinal: nie można uruchomić {self.argv[0]}: {exc}\r\n".encode())
                except OSError:
                    pass
                os._exit(127)

        self.pid = pid
        self.fd = fd
        os.set_blocking(fd, False)
        self._set_winsize(self.cols, self.rows, self.px_w, self.px_h)
        self._in_id = GLib.io_add_watch(
            fd, GLib.PRIORITY_DEFAULT,
            GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
            self._on_in,
        )
        self._child_id = GLib.child_watch_add(
            GLib.PRIORITY_DEFAULT, pid, self._on_child)

    # ---------------------------------------------------------------- I/O
    def _on_in(self, source, condition):
        if self.fd is None:
            return False
        if (condition & (GLib.IO_HUP | GLib.IO_ERR)) and not (condition & GLib.IO_IN):
            self._drain()
            return False
        total = 0
        while total < 262144:
            try:
                data = os.read(self.fd, 65536)
            except BlockingIOError:
                break
            except OSError:
                return False
            if not data:
                return False
            total += len(data)
            self._deliver(data)
            if len(data) < 65536:
                break
        return True

    def _drain(self) -> None:
        """Odczytuje resztkę danych wyjściowych przed zamknięciem PTY."""
        if self.fd is None:
            return
        while True:
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                break
            if not data:
                break
            self._deliver(data)

    def _deliver(self, data: bytes) -> None:
        text = self._decoder.decode(data)
        if text and self.on_data:
            self.on_data(text)

    def _on_child(self, pid, status):
        self._child_id = None
        self._drain()
        tail = self._decoder.decode(b"", final=True)
        if tail and self.on_data:
            self.on_data(tail)

        code = sig = 0
        if os.WIFEXITED(status):
            code = os.WEXITSTATUS(status)
        elif os.WIFSIGNALED(status):
            sig = os.WTERMSIG(status)
        self.exit_code = code
        self.exit_signal = sig
        self._exited = True

        if self._in_id is not None:
            GLib.source_remove(self._in_id)
            self._in_id = None
        if self._out_id is not None:
            GLib.source_remove(self._out_id)
            self._out_id = None
        if self._kill_id is not None:
            GLib.source_remove(self._kill_id)
            self._kill_id = None
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
        if self.on_exit:
            self.on_exit(code, sig)

    def write(self, data) -> None:
        if self._exited or self.fd is None:
            return
        if isinstance(data, str):
            data = data.encode("utf-8", "replace")
        if not data:
            return
        self._outbuf.extend(data)
        self._flush_out()

    def _flush_out(self, from_watch: bool = False) -> None:
        while self._outbuf and self.fd is not None:
            try:
                n = os.write(self.fd, self._outbuf)
            except BlockingIOError:
                if self._out_id is None:
                    self._out_id = GLib.io_add_watch(
                        self.fd, GLib.PRIORITY_DEFAULT, GLib.IO_OUT, self._on_out)
                return
            except OSError:
                self._outbuf.clear()
                break
            if n <= 0:
                return
            del self._outbuf[:n]
        if self._out_id is not None and not from_watch:
            GLib.source_remove(self._out_id)
            self._out_id = None

    def _on_out(self, source, condition):
        self._flush_out(from_watch=True)
        if not self._outbuf:
            self._out_id = None
            return False
        return True

    # ---------------------------------------------------------------- resize
    def _set_winsize(self, cols: int, rows: int, px_w: int = 0, px_h: int = 0) -> None:
        if self.fd is None:
            return
        try:
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ,
                        struct.pack("HHHH", rows, cols, px_w, px_h))
        except OSError:
            pass

    def resize(self, cols: int, rows: int, px_w: int = 0, px_h: int = 0) -> None:
        cols = max(2, int(cols))
        rows = max(1, int(rows))
        px_w, px_h = int(px_w), int(px_h)
        if (cols == self.cols and rows == self.rows
                and px_w == self.px_w and px_h == self.px_h):
            return
        self.cols = cols
        self.rows = rows
        self.px_w = px_w
        self.px_h = px_h
        self._set_winsize(cols, rows, px_w, px_h)

    # ---------------------------------------------------------------- koniec
    @property
    def alive(self) -> bool:
        return not self._exited and self.pid is not None

    def terminate(self) -> None:
        if self._exited or self.pid is None:
            return
        try:
            os.killpg(self.pid, signal.SIGHUP)
        except OSError:
            try:
                os.kill(self.pid, signal.SIGHUP)
            except OSError:
                return
        if self._kill_id is None:
            self._kill_id = GLib.timeout_add(500, self._force_kill)

    def _force_kill(self):
        self._kill_id = None
        if self._exited or self.pid is None:
            return False
        try:
            os.killpg(self.pid, signal.SIGKILL)
        except OSError:
            pass
        return False
