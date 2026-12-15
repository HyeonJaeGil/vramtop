"""One long-running collector process per host: start, stop, reconnect."""

from __future__ import annotations

import os
import signal
import time
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING

from .config import Host
from .parser import Sample, StreamParser

if TYPE_CHECKING:
    from gi.repository import Gio

SCRIPT = Path(__file__).with_name("collector.sh").read_bytes()

# Set by the app to an askpass.Broker: ssh's questions then go to a window. Without one
# (the command line), ssh must never ask.
broker = None

MAX_STDERR_LINES = 200
READ_CHUNK = 4096
MAX_LINE_BYTES = 64 * 1024  # longer lines are cut; `ps -ww` lines can be long

BATCH = ["-o", "BatchMode=yes"]
SSH_OPTIONS = [
    "-T",
    "-o", "ConnectTimeout=10",
    "-o", "ServerAliveInterval=15",
    "-o", "ServerAliveCountMax=3",
    # Monitoring connections must not bind user port forwards, forward X11/agent,
    # run LocalCommand hooks, or collide with RemoteCommand in ~/.ssh/config.
    "-o", "ClearAllForwardings=yes",
    "-o", "ForwardX11=no",
    "-o", "ForwardAgent=no",
    "-o", "PermitLocalCommand=no",
    "-o", "RemoteCommand=none",
]  # fmt: skip


def command_for(host: Host | None, batch: bool = True) -> list[str]:
    """Argument list for the collector shell. Never a shell string: user input stays inert."""
    if host is None:
        return ["sh"]
    argv = ["ssh", *SSH_OPTIONS, *(BATCH if batch else [])]
    if host.port:
        argv += ["-p", str(host.port)]
    if host.identity_file:
        argv += ["-i", os.path.expanduser(host.identity_file)]
    return [*argv, "--", host.target, "sh"]


def classify(stderr: str) -> str:
    """Decide from ssh's stderr whether retrying makes sense."""
    text = stderr.lower()
    if "host key verification failed" in text or "host identification has changed" in text:
        return "hostkey"
    auth_markers = (
        "permission denied",
        "too many authentication failures",
        "no more authentication methods",
        "authentication failed",
        "unprotected private key file",
    )
    if any(marker in text for marker in auth_markers):
        return "auth"
    return "network"


class Session:
    """Runs the collector for one host (None = this computer) and keeps it running.

    `on_change` is called on the GLib main loop whenever state, sample or error changes.
    """

    def __init__(self, host: Host | None, interval: int, on_change, askpass_broker=None):
        self.host = host
        self.interval = interval
        self.on_change = on_change
        self._broker = askpass_broker
        self.state = "connecting"  # connecting | connected | disconnected
        self.sample: Sample | None = None
        self.sample_time: float | None = None  # time.monotonic() of the last sample
        self.error = ""  # last line ssh printed
        self.error_kind = ""  # network | auth | hostkey | noproc | cancelled
        self.attempt = 0  # failed attempts in a row
        self.retry_at: float | None = None  # time.monotonic() of the next automatic retry
        self._proc: Gio.Subprocess | None = None
        self._cancel: Gio.Cancellable | None = None
        self._timer = 0
        self._exit_timer = 0
        self._run = ""  # this attempt's id at the broker
        self._active_broker = None

    def start(self) -> None:
        from gi.repository import Gio, GLib

        self.stop()
        self.state = "connecting"
        self.retry_at = None
        self._parser = StreamParser()
        self._stderr: deque[str] = deque(maxlen=MAX_STDERR_LINES)
        self._noproc = False
        self._cancel = Gio.Cancellable()
        flags = (
            Gio.SubprocessFlags.STDIN_PIPE
            | Gio.SubprocessFlags.STDOUT_PIPE
            | Gio.SubprocessFlags.STDERR_PIPE
        )
        launcher = Gio.SubprocessLauncher.new(flags)
        active_broker = self._broker if self._broker is not None else broker
        asks = bool(self.host and active_broker)
        if asks:
            self._active_broker = active_broker
            self._run, env = active_broker.begin(self.host.login_id, self.host.name, self)
            for name, value in env.items():
                launcher.setenv(name, value, True)
        try:
            proc = launcher.spawnv(command_for(self.host, batch=not asks))
        except GLib.Error as e:  # ssh is not installed
            self._fail(e.message, "network")
            return
        self._proc = proc
        stdin = proc.get_stdin_pipe()
        try:
            # About 2 kB: fits the pipe buffer, so this cannot block the main loop.
            stdin.write_all(f"interval={self.interval}\n".encode() + SCRIPT, None)
        except GLib.Error:
            pass  # the process is already gone; _on_exit reports why
        finally:
            try:
                stdin.close(None)
            except GLib.Error:
                pass
        self._read_lines(proc, proc.get_stdout_pipe(), self._on_stdout)
        self._read_lines(proc, proc.get_stderr_pipe(), self._stderr.append)
        proc.wait_async(None, self._on_exit)
        self.on_change()

    def stop(self) -> None:
        """End the collector. With ssh gone, the remote loop ends on its next write."""
        if self._timer or self._exit_timer:
            from gi.repository import GLib

            if self._timer:
                GLib.source_remove(self._timer)
                self._timer = 0
            if self._exit_timer:
                GLib.source_remove(self._exit_timer)
                self._exit_timer = 0
        if self._cancel:
            self._cancel.cancel()
        self._end_run()
        if self._proc:
            self._proc.send_signal(signal.SIGTERM)
            self._proc = None

    def login_cancelled(self) -> None:
        """The user closed the password prompt: stop, and do not retry on our own."""
        self.stop()
        self.state = "disconnected"
        self.error = "Login cancelled."
        self.error_kind = "cancelled"
        self.retry_at = None
        self.on_change()

    def reconnect(self) -> None:
        self.attempt = 0
        self.start()

    def _read_lines(self, proc, stream, handler) -> None:
        from gi.repository import GLib

        # Chunks, not DataInputStream.read_line: from Python that returns b"" both for an
        # empty line and at end of stream, so a finished process fed endless empty lines.
        # An empty chunk is end of stream and nothing else. Bytes are decoded leniently:
        # process command lines from `ps` need not be UTF-8.
        pending = b""
        cancel = self._cancel  # this attempt's, even after a reconnect replaced it

        def done(source, result):
            nonlocal pending
            try:
                chunk = source.read_bytes_finish(result).get_data() or b""
            except GLib.Error:
                return  # cancelled
            if proc is not self._proc:
                return  # a stopped process
            if not chunk:  # end of stream
                if pending:
                    handler(pending.decode(errors="replace"))
                return
            *lines, pending = (pending + chunk).split(b"\n")
            pending = pending[:MAX_LINE_BYTES]  # a line with no end must not grow forever
            for line in lines:
                handler(line.decode(errors="replace"))
                if proc is not self._proc:
                    return  # the handler stopped or restarted the session
            source.read_bytes_async(READ_CHUNK, GLib.PRIORITY_DEFAULT, cancel, done)

        stream.read_bytes_async(READ_CHUNK, GLib.PRIORITY_DEFAULT, cancel, done)

    def _on_stdout(self, line: str) -> None:
        if line.rstrip("\r\n") == "@@NOPROC":
            self._noproc = True
            return
        sample = self._parser.feed(line)
        if sample:
            if self._run and self._active_broker:
                # Logged in: the answers were right, and ssh will not ask again. Ending the
                # attempt here keeps a later disconnect from being read as a refusal.
                self._active_broker.confirm(self._run)
                self._end_run()
            self.sample = sample
            self.sample_time = time.monotonic()
            self.state = "connected"
            # What ssh said while logging in (a refused first password, say) is history now
            # and must not explain a later disconnect.
            self._stderr.clear()
            self.attempt = 0
            self.error = self.error_kind = ""
            self.on_change()

    def _on_exit(self, proc, result) -> None:
        from gi.repository import GLib

        try:
            proc.wait_finish(result)
        except GLib.Error:
            pass
        if proc is not self._proc:
            return
        # Lines may still be queued in the pipes. Waiting for end-of-file instead would hang
        # when an ssh ControlMaster child keeps stderr open, so give them a moment.
        self._exit_timer = GLib.timeout_add(200, self._ended, proc)

    def _ended(self, proc) -> bool:
        from gi.repository import GLib

        self._exit_timer = 0
        if proc is self._proc:
            self._proc = None
            if self._cancel:
                self._cancel.cancel()
            lines = [line.strip() for line in self._stderr if line.strip()]
            if self._noproc:  # the collector said so itself; ssh printed nothing
                self._fail("The server has no /proc/stat to read.", "noproc")
            else:
                program = "ssh" if self.host else "sh"
                error = lines[-1] if lines else f"{program} ended unexpectedly"
                self._fail(error, classify("\n".join(lines)))
        return GLib.SOURCE_REMOVE

    def _end_run(self, forget: bool = False) -> bool:
        """Close this attempt at the broker. Returns whether the user typed an answer."""
        if not (self._run and self._active_broker):
            return False
        active = self._active_broker
        typed = active.typed(self._run)
        active.end(self._run)
        if forget and self.host:
            active.forget(self.host.login_id)
        self._run = ""
        self._active_broker = None
        return typed

    def _fail(self, error: str, kind: str) -> None:
        # ssh gives up after a few wrong passwords; the user should not see that limit.
        # A refusal of what the user typed starts a new attempt, which asks again, until
        # the user cancels. Each try is one the user made, as in a terminal.
        typed = self._end_run(forget=kind == "auth")  # a refused answer is not resent
        if kind == "auth" and typed:
            self.start()
            return
        self.state = "disconnected"
        self.error = error
        self.error_kind = kind
        self.retry_at = None
        if kind == "network":
            from gi.repository import GLib

            # Back off 2 s, 4 s, ... up to 60 s. Authentication and host key failures are not
            # retried: repeating them can get the user banned by fail2ban.
            self.attempt += 1
            delay = min(2**self.attempt, 60)
            self.retry_at = time.monotonic() + delay
            self._timer = GLib.timeout_add_seconds(delay, self._retry)
        self.on_change()

    def _retry(self) -> bool:
        from gi.repository import GLib

        self._timer = 0
        self.start()
        return GLib.SOURCE_REMOVE
