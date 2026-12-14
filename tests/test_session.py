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
