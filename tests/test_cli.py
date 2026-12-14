import os
import subprocess
import sys

from vramtop import __version__


def test_version():
    out = subprocess.run(
        [sys.executable, "-m", "vramtop", "--version"], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == f"vramtop {__version__}"
    assert __version__.count(".") == 2


def test_host_requires_dump():
    out = subprocess.run(
        [sys.executable, "-m", "vramtop", "--host", "gpu-box"], capture_output=True, text=True
    )
    assert out.returncode == 2
    assert "--host needs --dump" in out.stderr


def test_dump_rejects_invalid_target_without_creating_config(tmp_path):
    env = {**os.environ, "XDG_CONFIG_HOME": str(tmp_path)}
    for arg in ("--host=-oProxyCommand=bad", "--host=has space"):
        out = subprocess.run(
            [sys.executable, "-m", "vramtop", "--dump", arg],
            capture_output=True,
            text=True,
            env=env,
        )
        assert out.returncode == 2
        assert "invalid host target" in out.stderr
    assert not (tmp_path / "vramtop" / "config.json").exists()
