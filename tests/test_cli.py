import subprocess
import sys

from vramtop import __version__


def test_version():
    out = subprocess.run(
        [sys.executable, "-m", "vramtop", "--version"], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == f"vramtop {__version__}"
    assert __version__.count(".") == 2
