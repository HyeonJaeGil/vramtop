"""Answer ssh's questions (password, key passphrase, verification code) from a window.

ssh runs the program named in SSH_ASKPASS whenever it needs input. That program is a few
lines of Python written to a private directory at startup; it passes the question to the app
over a Unix socket and prints the reply. Passwords and passphrases are kept in memory until
the app quits, so a reconnect does not ask again. Nothing is written to disk.

Host key questions are always refused: vramtop never accepts a host key for the user.
The app supplies the function that shows the prompt. GLib is imported only to serve the
socket, so the answering logic can be tested without it.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import socket
import tempfile
from dataclasses import dataclass, field

HELPER = """#!/usr/bin/python3
import json, os, socket, sys
s = socket.socket(socket.AF_UNIX)
s.connect(os.environ["VRAMTOP_ASKPASS_SOCK"])
request = {
    "run": os.environ.get("VRAMTOP_ASKPASS_RUN", ""),
    "kind": os.environ.get("SSH_ASKPASS_PROMPT", ""),
    "prompt": sys.argv[1] if len(sys.argv) > 1 else "",
}
s.sendall(json.dumps(request).encode() + b"\\n")
data = b""
while chunk := s.recv(4096):
    data += chunk
if not data.startswith(b"+"):
    sys.exit(1)
print(data[1:].decode())
"""


@dataclass
class _Run:
    """One connection attempt of one host."""

    target: str
    name: str
    answered: set[str] = field(default_factory=set)  # prompts already answered in this attempt


class Broker:
    def __init__(self, prompt_user):
        # prompt_user(host name, ssh's prompt, done): show the prompt, then call
        # done(answer) or done(None) when the user cancels.
        self.prompt_user = prompt_user
        self._answers: dict[tuple[str, str], str] = {}  # (target, prompt) -> answer; memory only
        self._runs: dict[str, _Run] = {}
        self._queue: list = []
        self._busy = False
        self._dir = ""
        self._socket: socket.socket | None = None

    # The socket and the helper program.

    def serve(self) -> None:
        from gi.repository import GLib

        # mkdtemp makes the directory readable by this user only.
        self._dir = tempfile.mkdtemp(prefix="vramtop-", dir=os.environ.get("XDG_RUNTIME_DIR"))
        helper = os.path.join(self._dir, "askpass")
        with open(helper, "w") as file:
            file.write(HELPER)
        os.chmod(helper, 0o700)
        self._socket = socket.socket(socket.AF_UNIX)
        self._socket.bind(os.path.join(self._dir, "socket"))
        self._socket.listen()
        GLib.io_add_watch(self._socket.fileno(), GLib.IO_IN, self._on_connection)

    def close(self) -> None:
        if self._socket:
            self._socket.close()
            shutil.rmtree(self._dir, ignore_errors=True)

    def _on_connection(self, *_args) -> bool:
        conn, _address = self._socket.accept()
        try:
            conn.settimeout(2)  # the helper sends its one line at once
            request = json.loads(conn.makefile().readline())
            run, kind, prompt = str(request["run"]), str(request["kind"]), str(request["prompt"])
        except (OSError, ValueError, KeyError, TypeError):
            conn.close()
            return True  # keep watching the socket

        def reply(answer: str | None) -> None:
            try:
                conn.sendall(b"-" if answer is None else b"+" + answer.encode())
            except OSError:
                pass  # ssh gave up waiting
            conn.close()

        self.ask(run, prompt, kind, reply)
        return True

    # Connection attempts.

    def begin(self, target: str, name: str) -> tuple[str, dict[str, str]]:
        """Register a connection attempt. Returns its id and the environment for ssh."""
        run = secrets.token_hex(16)  # also proves that a request comes from our own ssh
        self._runs[run] = _Run(target, name)
        return run, {
            "SSH_ASKPASS": os.path.join(self._dir, "askpass"),
            "SSH_ASKPASS_REQUIRE": "force",  # use it even though there is no terminal
            "VRAMTOP_ASKPASS_SOCK": os.path.join(self._dir, "socket"),
            "VRAMTOP_ASKPASS_RUN": run,
        }

    def end(self, run: str) -> None:
        self._runs.pop(run, None)

    def forget(self, target: str) -> None:
        """Authentication failed: what is remembered for this host is wrong."""
        self._answers = {key: a for key, a in self._answers.items() if key[0] != target}

    # Answering.

    def ask(self, run_id: str, prompt: str, kind: str, reply) -> None:
        run = self._runs.get(run_id)
        if not run or kind == "confirm" or "yes/no" in prompt:
            reply(None)  # not ours, or a host key question
            return
        if kind == "none":  # a notice, not a question
            reply("")
            return
        key = (run.target, prompt)
        if key in self._answers and prompt not in run.answered:
            run.answered.add(prompt)
            reply(self._answers[key])
            return
        # Asked twice in one attempt: the remembered answer was refused.
        self._answers.pop(key, None)
        self._queue.append((run, key, reply))
        self._next()

    def _next(self) -> None:
        """One prompt on screen at a time."""
        if self._busy or not self._queue:
            return
        self._busy = True
        run, key, reply = self._queue.pop(0)

        def done(answer: str | None) -> None:
            self._busy = False
            # A verification code is good once, so only these two are worth remembering.
            if answer is not None and re.search("password|passphrase", key[1], re.IGNORECASE):
                self._answers[key] = answer
                run.answered.add(key[1])
            reply(answer)
            self._next()

        self.prompt_user(run.name, key[1], done)
