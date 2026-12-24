from __future__ import annotations

import base64
import io
import json
import os
import shutil
import signal
import threading
import urllib.parse

from . import webapi
import contextlib


#  Web Configuration Server

class MockStdin:
    """Stdin replacement that feeds pre-defined answers to input() calls."""
    def __init__(self, responses):
        self.responses = list(responses)
        self._buffer = ""
    def readline(self):
        if self.responses:
            return str(self.responses.pop(0)) + "\n"
        return "\n"
    def read(self, n=-1):
        return self.readline()
    def isatty(self):
        return False
    def fileno(self):
        raise io.UnsupportedOperation("MockStdin has no fileno")

_ZM_TERM_MAX_BUF = 300_000          # bytes of scrollback kept for reconnects
_ZM_TERM_POLL_WAIT = 12.0           # seconds a /stream request may park


class _TermSession:
    """One long-lived PTY shell shared by all Web UI clients."""

    def __init__(self):
        self.lock = threading.Lock()
        self.cond = threading.Condition(self.lock)
        self.proc = None
        self.fd = None
        self.buf = bytearray()
        self.base = 0          # bytes dropped before buf[0]; keeps cursors absolute
        self.alive = False
        self.cols = 80
        self.rows = 24
        self.spawn_error = ""

    # lifecycle
    def start(self):
        with self.lock:
            if self.alive:
                return True
            try:
                import pty
            except Exception as exc:
                self.spawn_error = f"terminal needs a Unix host ({exc})"
                return False
            shell = os.environ.get("SHELL") or ""
            if not shell or not shutil.which(shell):
                shell = shutil.which("bash") or shutil.which("sh") or "/bin/sh"
            # reap a previous zombie, if any
            if self.proc:
                with contextlib.suppress(Exception):
                    os.waitpid(self.proc, os.WNOHANG)
            pid, fd = pty.fork()
            if pid == 0:                       # child: login shell on the pty
                try:
                    os.environ["TERM"] = "xterm-256color"
                    os.execv(shell, [shell, "--login"])
                except Exception:
                    os._exit(1)
            self.proc = pid
            self.fd = fd
            self.alive = True
            self.spawn_error = ""
            self.base += len(self.buf)
            self.buf.clear()
            self._apply_size_locked()
            threading.Thread(target=self._reader, daemon=True).start()
            return True

    def _apply_size_locked(self):
        if self.fd is None:
            return
        try:
            import struct, termios, fcntl as _fcntl
            winsize = struct.pack("HHHH", self.rows, self.cols, 0, 0)
            _fcntl.ioctl(self.fd, termios.TIOCSWINSZ, winsize)
        except Exception:
            pass

    def resize(self, cols, rows):
        with self.lock:
            try:
                self.cols = max(20, min(500, int(cols or self.cols)))
                self.rows = max(5, min(200, int(rows or self.rows)))
            except Exception:
                return
            self._apply_size_locked()

    def _reader(self):
        """Drain the pty into the shared buffer until the shell exits."""
        try:
            while True:
                try:
                    chunk = os.read(self.fd, 65536)
                except OSError:
                    chunk = b""
                with self.cond:
                    if not chunk:
                        self.alive = False
                        with contextlib.suppress(Exception):
                            os.close(self.fd)
                        self.fd = None
                        self.cond.notify_all()
                        return
                    self._append_locked(chunk)
        except Exception:
            with self.cond:
                self.alive = False
                self.cond.notify_all()

    def _append_locked(self, chunk: bytes):
        """Add shell output, trimming old scrollback. Caller holds self.cond."""
        self.buf.extend(chunk)
        excess = len(self.buf) - _ZM_TERM_MAX_BUF
        if excess > 0:
            del self.buf[:excess]
            self.base += excess
        self.cond.notify_all()

    def read_new(self, after: int, timeout: float):
        """Wait up to `timeout` for output past absolute stream offset `after`."""
        with self.cond:
            end = self.base + len(self.buf)
            if after < 0:
                after = max(self.base, end + after)
            elif after >= end:
                after = end
                if timeout > 0 and self.alive:
                    self.cond.wait(timeout)
            data = bytes(self.buf[max(0, after - self.base):])
            return data, self.base + len(self.buf), self.alive

    def write(self, data: str):
        if not data:
            return
        with self.lock:
            fd = self.fd if self.alive else None
        if fd is None:
            if not self.start():
                return
            with self.lock:
                fd = self.fd
        with contextlib.suppress(OSError):
            os.write(fd, data.encode("utf-8"))

    def stop(self):
        with self.lock:
            pid, fd = self.proc, self.fd
            self.proc = None
        if pid:
            with contextlib.suppress(Exception):
                os.kill(pid, signal.SIGHUP)
        if fd is not None:
            with contextlib.suppress(Exception):
                os.close(fd)


_ZM_TERM = _TermSession()


def _handle_terminal_get(handler, parsed) -> bool:
    """GET routes for the web terminal (streaming, so it bypasses handle_api_get)."""
    if parsed.path == "/api/terminal/state":
        webapi._web_json(handler, {
            "ok": True,
            "alive": _ZM_TERM.alive,
            "error": _ZM_TERM.spawn_error,
            "cols": _ZM_TERM.cols,
            "rows": _ZM_TERM.rows,
        })
        return True

    if parsed.path == "/api/terminal/stream":
        query = urllib.parse.parse_qs(parsed.query)
        try:
            after = int((query.get("after") or ["0"])[0] or 0)
        except ValueError:
            after = 0
        wait = _ZM_TERM_POLL_WAIT if after >= 0 else 0.0
        try:
            data, nxt, alive = _ZM_TERM.read_new(after, wait)
        except Exception:
            data, nxt, alive = b"", after, _ZM_TERM.alive
        payload = {
            "ok": True,
            "data": base64.b64encode(data).decode("ascii"),
            "next": nxt,
            "alive": alive,
        }
        body = json.dumps(payload).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(body)
        return True

    return False


def _handle_terminal_post(handler, parsed) -> None:
    body = {}
    try:
        body = webapi._web_read_json(handler)
    except Exception:
        body = {}
    path = parsed.path

    if path == "/api/terminal/input":
        data = str(body.get("data", ""))
        if not _ZM_TERM.alive and not _ZM_TERM.start():
            webapi._web_json(handler, {"ok": False, "error": _ZM_TERM.spawn_error or "shell not running"}, 503)
            return
        _ZM_TERM.write(data)
        webapi._web_json(handler, {"ok": True})
        return

    if path == "/api/terminal/size":
        _ZM_TERM.resize(body.get("cols"), body.get("rows"))
        webapi._web_json(handler, {"ok": True})
        return

    if path == "/api/terminal/start":
        started = _ZM_TERM.start()
        webapi._web_json(handler, {
            "ok": started,
            "alive": _ZM_TERM.alive,
            "error": "" if started else (_ZM_TERM.spawn_error or "could not start the shell"),
        })
        return

    if path == "/api/terminal/stop":
        _ZM_TERM.stop()
        webapi._web_json(handler, {"ok": True})
        return

    webapi._web_json(handler, {"ok": False, "error": "unknown terminal endpoint"}, 404)
