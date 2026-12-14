import subprocess
import sys

from tabtop import __version__


def test_version():
    out = subprocess.run(
        [sys.executable, "-m", "tabtop", "--version"], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == f"tabtop {__version__}"
    assert __version__.count(".") == 2
