"""Answer ssh's questions (password, key passphrase, verification code) from a window.

ssh runs the program named in SSH_ASKPASS whenever it needs input. That program is a few
lines of Python written to a private directory at startup; it passes the question to the app
over a Unix socket and prints the reply. Passwords and passphrases are kept in memory until
the app quits, so a reconnect does not ask again. Only when the user ticks "Remember" does one
go further: into the desktop keyring (libsecret), never into a file of ours.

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
import sys
import tempfile
from collections import deque
from dataclasses import dataclass, field

MAX_REQUEST_BYTES = 65_536

HELPER_BODY = """import json, os, socket, sys

try:
    with socket.socket(socket.AF_UNIX) as sock:
        sock.connect(os.environ["VRAMTOP_ASKPASS_SOCK"])
        request = {
            "run": os.environ.get("VRAMTOP_ASKPASS_RUN", ""),
            "kind": os.environ.get("SSH_ASKPASS_PROMPT", ""),
            "prompt": sys.argv[1] if len(sys.argv) > 1 else "",
        }
        sock.sendall(json.dumps(request).encode("utf-8") + b"\\n")
        data = b""
        while chunk := sock.recv(4096):
            data += chunk
except Exception:
    sys.exit(1)
if not data.startswith(b"+"):
    sys.exit(1)
sys.stdout.write(data[1:].decode("utf-8", errors="replace") + "\\n")
"""


def _helper_script() -> str:
    python = sys.executable
    if not python or any(ch.isspace() for ch in python):
        python = "/usr/bin/python3"
    return f"#!{python}\n{HELPER_BODY}"


@dataclass
class _Run:
    """One connection attempt of one host."""

    target: str
    name: str
    owner: object = None  # the Session behind this attempt; told when the user cancels
    answered: set[str] = field(default_factory=set)  # prompts already answered in this attempt
    to_store: dict = field(default_factory=dict)  # keyring writes held until login succeeds
    typed: bool = False  # the user typed an answer in this attempt


def rememberable(prompt: str) -> bool:
    """A verification code is good once, so only passwords and passphrases are kept."""
    if re.search("one-time|otp|code", prompt, re.IGNORECASE):
        return False
    return bool(re.search("password|passphrase", prompt, re.IGNORECASE))


def storable(prompt: str) -> bool:
    """What may go to the keyring. Not key passphrases: the prompt text is matched, and a
    server can send any text as a keyboard-interactive prompt, so a stored passphrase could
    be handed to a server that imitates ssh's local "Enter passphrase for key" prompt.
    ssh-agent is the place for those."""
    return rememberable(prompt) and "passphrase" not in prompt.lower()


class Keyring:
    """The desktop keyring through libsecret. Every call is async: a locked keyring may
    show its own unlock prompt, and the main loop must not wait for it."""

    def __init__(self, schema_name: str):
        import gi

        gi.require_version("Secret", "1")
        from gi.repository import Secret

        self._secret = Secret
        attr = Secret.SchemaAttributeType.STRING
        self._schema = Secret.Schema.new(
            schema_name, Secret.SchemaFlags.NONE, {"target": attr, "prompt": attr}
        )

    @staticmethod
    def _attrs(key: tuple[str, str]) -> dict[str, str]:
        return {"target": key[0], "prompt": key[1]}

    def lookup(self, key: tuple[str, str], done) -> None:
        def finished(_source, result):
            try:
                value = self._secret.password_lookup_finish(result)
            except Exception:  # no keyring service, or the user refused to unlock it
                value = None
            done(value)

        self._secret.password_lookup(self._schema, self._attrs(key), None, finished)

    def store(self, key: tuple[str, str], value: str) -> None:
        label = f"vramtop: {key[0]}"
        self._secret.password_store(
            self._schema, self._attrs(key), self._secret.COLLECTION_DEFAULT, label, value,
            None, self._finisher(self._secret.password_store_finish),
        )  # fmt: skip

    def clear(self, target: str, prompt: str | None = None) -> None:
        attrs = {"target": target} if prompt is None else self._attrs((target, prompt))
        self._secret.password_clear(
            self._schema,
            attrs,
            None,
            self._finisher(self._secret.password_clear_finish),
        )

    @staticmethod
    def _finisher(finish):
        def finished(_source, result):
            try:
                finish(result)
            except Exception:
                pass  # best effort: worst case the user is asked again

        return finished


def open_keyring(schema_name: str) -> Keyring | None:
    try:
        return Keyring(schema_name)
    except (ImportError, ValueError):  # gir1.2-secret-1 is not installed
        return None


class Broker:
    def __init__(self, prompt_user, keyring=None):
        # prompt_user(host name, ssh's prompt, done, owner): show the prompt, then call
        # done(answer, remember) or done(None) when the user cancels.
        self.prompt_user = prompt_user
        self.keyring = keyring  # lookup(key, done), store(key, value), clear(target)
        self._looked_up: set[tuple[str, str]] = set()  # keys already asked of the keyring
        self._forgets = 0  # bumped by forget(): a lookup that started before is stale
        self._answers: dict[tuple[str, str], str] = {}  # (target, prompt) -> answer; memory only
        self._runs: dict[str, _Run] = {}
        self._queue: deque = deque()
        self._busy = False
        self._dir = ""
        self._socket: socket.socket | None = None
        self._watch_id = 0

    # The socket and the helper program.

    def serve(self) -> None:
        from gi.repository import GLib

        runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
        if not runtime_dir or not os.path.isdir(runtime_dir) or not os.access(runtime_dir, os.W_OK):
            runtime_dir = None
        # mkdtemp makes the directory readable by this user only (0700).
        self._dir = tempfile.mkdtemp(prefix="vramtop-", dir=runtime_dir)
        helper = os.path.join(self._dir, "askpass")
        fd = os.open(helper, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o700)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(_helper_script())
        sock_path = os.path.join(self._dir, "socket")
        self._socket = socket.socket(socket.AF_UNIX)
        self._socket.bind(sock_path)
        os.chmod(sock_path, 0o600)
        self._socket.listen()
        self._watch_id = GLib.io_add_watch(self._socket.fileno(), GLib.IO_IN, self._on_connection)

    def close(self) -> None:
        if self._watch_id:
            from gi.repository import GLib

            GLib.source_remove(self._watch_id)
            self._watch_id = 0
        while self._queue:
            _run_id, _run, _key, reply = self._queue.popleft()
            reply(None)
        self._runs.clear()
        self._answers.clear()
        if self._socket:
            try:
                self._socket.close()
            except OSError:
                pass
            self._socket = None
        if self._dir:
            shutil.rmtree(self._dir, ignore_errors=True)
            self._dir = ""

    def _on_connection(self, *_args) -> bool:
        if not self._socket:
            return False
        try:
            conn, _address = self._socket.accept()
        except OSError:
            return bool(self._socket)
        try:
            conn.settimeout(2)  # the helper sends its one line at once
            with conn.makefile("r", encoding="utf-8", errors="replace") as stream:
                raw = stream.readline(MAX_REQUEST_BYTES)
            request = json.loads(raw)
            if not isinstance(request, dict):
                raise TypeError("request must be an object")
            run = str(request["run"])
            kind = str(request["kind"])
            prompt = str(request["prompt"])
        except (OSError, ValueError, KeyError, TypeError):
            conn.close()
            return True  # keep watching the socket

        def reply(answer: str | None) -> None:
            try:
                conn.sendall(b"-" if answer is None else b"+" + answer.encode("utf-8"))
            except OSError:
                pass  # ssh gave up waiting
            finally:
                conn.close()

        self.ask(run, prompt, kind, reply)
        return True

    # Connection attempts.

    def begin(self, target: str, name: str, owner=None) -> tuple[str, dict[str, str]]:
        """Register a connection attempt. Returns its id and the environment for ssh.

        A cancelled prompt calls owner.login_cancelled(): ssh treats a failed askpass as an
        empty password and would ask again, so the attempt itself has to end.
        """
        run = secrets.token_hex(16)  # also proves that a request comes from our own ssh
        self._runs[run] = _Run(target, name, owner)
        return run, {
            "SSH_ASKPASS": os.path.join(self._dir, "askpass"),
            "SSH_ASKPASS_REQUIRE": "force",  # use it even though there is no terminal
            "VRAMTOP_ASKPASS_SOCK": os.path.join(self._dir, "socket"),
            "VRAMTOP_ASKPASS_RUN": run,
        }

    def end(self, run_id: str) -> None:
        self._runs.pop(run_id, None)
        if self._queue:
            kept: deque = deque()
            for item in self._queue:
                if item[0] == run_id:
                    item[3](None)
                else:
                    kept.append(item)
            self._queue = kept

    def typed(self, run_id: str) -> bool:
        """Did the user type an answer in this attempt? Then a refusal was a typo."""
        run = self._runs.get(run_id)
        return bool(run and run.typed)

    def confirm(self, run_id: str) -> None:
        """The login worked: keep what the user asked to remember."""
        run = self._runs.get(run_id)
        if run and self.keyring:
            for key, answer in run.to_store.items():
                self.keyring.store(key, answer)
        if run:
            run.to_store.clear()

    def forget(self, target: str) -> None:
        """Authentication failed: what is remembered for this host is wrong."""
        self._answers = {key: a for key, a in self._answers.items() if key[0] != target}
        # _looked_up is kept: a retry must not ask the keyring (and maybe its unlock
        # prompt) again, nor race the clear below and get the refused password back.
        self._forgets += 1
        if self.keyring:
            self.keyring.clear(target)

    # Answering.

    def ask(self, run_id: str, prompt: str, kind: str, reply) -> None:
        run = self._runs.get(run_id)
        if not run or kind == "confirm" or "yes/no" in prompt.lower():
            reply(None)  # not ours, or a host key question
            return
        if kind == "none":  # a notice, not a question
            reply("")
            return
        key = (run.target, prompt)
        if (
            self.keyring
            and key not in self._answers
            and key not in self._looked_up
            and storable(prompt)
        ):
            self._looked_up.add(key)  # once per app run: a refused one is not fetched again
            forgets = self._forgets

            def found(value: str | None) -> None:
                if value is not None and forgets == self._forgets:  # not forgotten meanwhile
                    self._answers[key] = value
                self.ask(run_id, prompt, kind, reply)

            self.keyring.lookup(key, found)
            return
        if key in self._answers and prompt not in run.answered:
            run.answered.add(prompt)
            reply(self._answers[key])
            return
        # Asked twice in one attempt: the remembered answer was refused.
        if self._answers.pop(key, None) is not None and self.keyring:
            self.keyring.clear(*key)
        run.to_store.pop(key, None)
        self._queue.append((run_id, run, key, reply))
        self._next()

    def _next(self) -> None:
        """One prompt on screen at a time."""
        if self._busy:
            return
        while self._queue:
            run_id, run, key, reply = self._queue.popleft()
            if run_id in self._runs:
                break
            reply(None)
        else:
            return
        self._busy = True

        def done(answer: str | None, remember: bool = False) -> None:
            self._busy = False
            if answer is not None and run_id in self._runs:
                # ssh re-asks a wrong key passphrase by itself; a right one says nothing
                # about why the server then refused, so only other answers count.
                run.typed = run.typed or "passphrase" not in key[1].lower()
            if answer is not None and run_id in self._runs and rememberable(key[1]):
                self._answers[key] = answer
                run.answered.add(key[1])
                if self.keyring and storable(key[1]):
                    if remember:
                        run.to_store[key] = answer  # stored by confirm() once it worked
                    else:  # a new answer without Remember: an old stored one is stale
                        self.keyring.clear(*key)
            reply(answer)
            if answer is None and run_id in self._runs and run.owner:
                run.owner.login_cancelled()  # ends the run, dropping its queued prompts
            self._next()

        self.prompt_user(run.name, key[1], done, run.owner)
