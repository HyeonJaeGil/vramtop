import os

import pytest

from vramtop.config import Host
from vramtop.session import classify, command_for


def test_command_for_local():
    assert command_for(None) == ["sh"]


def test_command_for_ssh_hardening_and_options():
    host = Host("lab", "me@gpu-box", port=2222, identity_file="~/.ssh/id_ed25519")
    argv = command_for(host, batch=True)
    assert argv[0] == "ssh"
    assert "-T" in argv
    assert "BatchMode=yes" in argv
    assert "ClearAllForwardings=yes" in argv
    assert "ForwardX11=no" in argv
    assert "ForwardAgent=no" in argv
    assert "PermitLocalCommand=no" in argv
    assert "RemoteCommand=none" in argv
    assert argv[argv.index("-p") + 1] == "2222"
    assert argv[argv.index("-i") + 1] == os.path.expanduser("~/.ssh/id_ed25519")
    assert argv[-3:] == ["--", "me@gpu-box", "sh"]


def test_command_for_interactive_omits_batch_mode():
    argv = command_for(Host("lab", "gpu-box"), batch=False)
    assert "BatchMode=yes" not in argv
    assert argv[-3:] == ["--", "gpu-box", "sh"]


@pytest.mark.parametrize(
    ("stderr", "expected"),
    [
        ("Host key verification failed.", "hostkey"),
        ("WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!", "hostkey"),
        ("Permission denied (publickey,password).", "auth"),
        ("Received disconnect: Too many authentication failures", "auth"),
        ("No more authentication methods to try.", "auth"),
        ("Authentication failed.", "auth"),
        ("WARNING: UNPROTECTED PRIVATE KEY FILE!", "auth"),
        ("ssh: connect to host 10.0.0.1 port 22: Connection timed out", "network"),
        ("", "network"),
    ],
)
def test_classify_stderr(stderr, expected):
    assert classify(stderr) == expected


def _read_all(data: bytes, chunk: int = 4096, on_line=None) -> list[str]:
    gio = pytest.importorskip("gi.repository.Gio")
    glib = pytest.importorskip("gi.repository.GLib")
    from vramtop import session as session_module

    session_module.READ_CHUNK, saved = chunk, session_module.READ_CHUNK
    s = session_module.Session(None, 1, lambda: None)
    s._proc = proc = object()
    s._cancel = None
    lines = []

    def handler(line):
        lines.append(line)
        if on_line:
            on_line(s, line)

    try:
        s._read_lines(proc, gio.MemoryInputStream.new_from_data(data), handler)
        ctx = glib.MainContext.default()
        for _ in range(200):
            ctx.iteration(False)
    finally:
        session_module.READ_CHUNK = saved
    return lines


def test_read_lines_stops_at_end_of_stream_and_survives_non_utf8():
    # read_line returned b"" at EOF forever, which flooded the stderr buffer and turned
    # "Permission denied" into a network error that was retried without end. A command
    # line that is not UTF-8 must not stop the reading either.
    lines = _read_all(b"a\n\n\xb0\xa1 x\nPermission denied")
    assert lines == ["a", "", "\ufffd\ufffd x", "Permission denied"]


def test_read_lines_joins_lines_split_across_chunks():
    # 3-byte chunks split "\xc3\xa9" (e-acute) and every line across reads.
    assert _read_all("caf\u00e9\nlonger line\n".encode(), chunk=3) == ["caf\u00e9", "longer line"]


def test_read_lines_stops_when_the_handler_stops_the_session():
    def stop_at_end(s, line):
        if line == "@@END":
            s._proc = None

    assert _read_all(b"x\n@@END\nlate\n", on_line=stop_at_end) == ["x", "@@END"]


def test_refused_typed_password_asks_again_instead_of_failing():
    from vramtop.session import Session

    class FakeBroker:  # end() drops the run, as the real one does
        def __init__(self, typed):
            self._typed = typed
            self.forgotten = []

        def typed(self, run_id):
            return self._typed

        def end(self, run_id):
            self._typed = False

        def forget(self, target):
            self.forgotten.append(target)

    for typed, restarted in ((True, True), (False, False)):
        s = Session(Host("box", "me@box"), 1, lambda: None)
        starts = []
        s.start = lambda starts=starts: starts.append(1)
        broker = FakeBroker(typed)
        s._run, s._active_broker = "run", broker
        s._fail("Permission denied (password).", "auth")
        assert broker.forgotten == ["me@box"]
        assert bool(starts) is restarted
        assert (s.error_kind == "auth") is not restarted
