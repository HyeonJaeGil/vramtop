"""vramtop: CPU, memory and NVIDIA GPU usage of this PC and SSH servers, in tabs."""

import re
from pathlib import Path

APP_ID = "io.github.HyeonJaeGil.vramtop"

try:
    from ._version import __version__  # written into the .deb at build time
except ImportError:  # source checkout: pyproject.toml is the only place the version lives
    _pyproject = Path(__file__).parent.parent / "pyproject.toml"
    __version__ = re.search(r'^version = "(.+?)"', _pyproject.read_text(), re.M)[1]
