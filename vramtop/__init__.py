"""vramtop: CPU, memory and NVIDIA GPU usage of this PC and SSH servers, in tabs."""

from __future__ import annotations

import importlib.metadata
import re
from pathlib import Path

APP_ID = "io.github.HyeonJaeGil.vramtop"


def _resolve_version() -> str:
    try:
        from ._version import __version__  # written into the .deb at build time

        return __version__
    except ImportError:
        pass
    try:
        return importlib.metadata.version("vramtop")
    except importlib.metadata.PackageNotFoundError:
        pass
    pyproject = Path(__file__).parent.parent / "pyproject.toml"
    try:
        match = re.search(r'^version = "(.+?)"', pyproject.read_text(encoding="utf-8"), re.M)
        if match:
            return match[1]
    except OSError:
        pass
    return "0.0.0+unknown"


__version__ = _resolve_version()
