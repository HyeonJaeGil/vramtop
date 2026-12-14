"""One long-running collector process per host: start, stop, reconnect."""

from __future__ import annotations

import os
import signal
import time
from pathlib import Path

from gi.repository import Gio, GLib

from .config import Host
from .parser import Sample, StreamParser

SCRIPT = Path(__file__).with_name("collector.sh").read_bytes()

# Set by the app to an askpass.Broker: ssh's questions then go to a window. Without one
# (the command line), ssh must never ask.
broker = None

BATCH = ["-o", "BatchMode=yes"]
SSH_OPTIONS = [
    "-T",
    "-o", "ConnectTimeout=10",
    "-o", "ServerAliveInterval=15",
    "-o", "ServerAliveCountMax=3",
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
    if "permission denied" in text or "too many authentication failures" in text:
        return "auth"
    return "network"


class Session:
    """Runs the collector for one host (None = this computer) and keeps it running.

    `on_change` is called on the GLib main loop whenever state, sample or error changes.
    """

    def __init__(self, host: Host | None, interval: int, on_change):
        self.host = host
        self.interval = interval
        self.on_change = on_change
        self.state = "connecting"  # connecting | connected | disconnected
        self.sample: Sample | None = None
        self.sample_time: float | None = None  # time.monotonic() of the last sample
        self.error = ""  # last line ssh printed
        self.error_kind = ""  # network | auth | hostkey | noproc
        self.attempt = 0  # failed attempts in a row
        self.retry_at: float | None = None  # time.monotonic() of the next automatic retry
        self._proc: Gio.Subprocess | None = None
        self._cancel: Gio.Cancellable | None = None
        self._timer = 0
        self._run = ""  # this attempt's id at the broker

    def start(self) -> None:
        self.stop()
        self.state = "connecting"
        self.retry_at = None
        self._parser = StreamParser()
        self._stderr: list[str] = []
        self._noproc = False
        self._cancel = Gio.Cancellable()
        flags = (
            Gio.SubprocessFlags.STDIN_PIPE
            | Gio.SubprocessFlags.STDOUT_PIPE
            | Gio.SubprocessFlags.STDERR_PIPE
        )
        launcher = Gio.SubprocessLauncher.new(flags)
        asks = bool(self.host and broker)
        if asks:
            self._run, env = broker.begin(self.host.target, self.host.name)
            for name, value in env.items():
                launcher.setenv(name, value, True)
        try:
            proc = launcher.spawnv(command_for(self.host, batch=not asks))
        except GLib.Error as e:  # ssh is not installed
            self._fail(e.message, "network")
            return
        self._proc = proc
        try:
            # About 2 kB: fits the pipe buffer, so this cannot block the main loop.
            stdin = proc.get_stdin_pipe()
            stdin.write_all(f"interval={self.interval}\n".encode() + SCRIPT, None)
            stdin.close(None)
        except GLib.Error:
            pass  # the process is already gone; _on_exit reports why
        self._read_lines(proc, proc.get_stdout_pipe(), self._on_stdout)
        self._read_lines(proc, proc.get_stderr_pipe(), self._stderr.append)
        proc.wait_async(None, self._on_exit)
        self.on_change()

    def stop(self) -> None:
        """End the collector. With ssh gone, the remote loop ends on its next write."""
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        if self._cancel:
            self._cancel.cancel()
        if self._run:
            broker.end(self._run)
            self._run = ""
        if self._proc:
            self._proc.send_signal(signal.SIGTERM)
            self._proc = None

    def reconnect(self) -> None:
        self.attempt = 0
        self.start()

    def _read_lines(self, proc, stream, handler) -> None:
        data = Gio.DataInputStream.new(stream)

        def done(source, result):
            try:
                line, _length = source.read_line_finish(result)
            except GLib.Error:
                return  # cancelled
            if line is None or proc is not self._proc:
                return  # end of stream, or a stopped process
            handler(line.decode(errors="replace"))
            source.read_line_async(GLib.PRIORITY_DEFAULT, self._cancel, done)

        data.read_line_async(GLib.PRIORITY_DEFAULT, self._cancel, done)

    def _on_stdout(self, line: str) -> None:
        if line == "@@NOPROC":
            self._noproc = True
            return
        sample = self._parser.feed(line)
        if sample:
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
        try:
            proc.wait_finish(result)
        except GLib.Error:
            pass
        # Lines may still be queued in the pipes. Waiting for end-of-file instead would hang
        # when an ssh ControlMaster child keeps stderr open, so give them a moment.
        GLib.timeout_add(200, self._ended, proc)

    def _ended(self, proc) -> bool:
        if proc is self._proc:
            self._proc = None
            self._cancel.cancel()
            lines = [line.strip() for line in self._stderr if line.strip()]
            if self._noproc:  # the collector said so itself; ssh printed nothing
                self._fail("The server has no /proc/stat to read.", "noproc")
            else:
                program = "ssh" if self.host else "sh"
                error = lines[-1] if lines else f"{program} ended unexpectedly"
                self._fail(error, classify("\n".join(lines)))
        return GLib.SOURCE_REMOVE

    def _fail(self, error: str, kind: str) -> None:
        self.state = "disconnected"
        self.error = error
        self.error_kind = kind
        self.retry_at = None
        if self._run:
            broker.end(self._run)
            self._run = ""
            if kind == "auth":
                broker.forget(self.host.target)
        if kind == "network":
            # Back off 2 s, 4 s, ... up to 60 s. Authentication and host key failures are not
            # retried: repeating them can get the user banned by fail2ban.
            self.attempt += 1
            delay = min(2**self.attempt, 60)
            self.retry_at = time.monotonic() + delay
            self._timer = GLib.timeout_add_seconds(delay, self._retry)
        self.on_change()

    def _retry(self) -> bool:
        self._timer = 0
        self.start()
        return GLib.SOURCE_REMOVE
