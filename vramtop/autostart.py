"""Start at login, through an XDG autostart entry in the user's own config directory."""

import os
from pathlib import Path

from . import APP_ID

# TryExec makes the session skip the entry quietly if the package has been removed.
ENTRY = f"""[Desktop Entry]
Type=Application
Name=vramtop
Exec=vramtop
TryExec=vramtop
Icon={APP_ID}
"""


def _path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "autostart" / f"{APP_ID}.desktop"


def is_enabled() -> bool:
    """The file itself is the setting; nothing is stored in config.json."""
    return _path().exists()


def set_enabled(enabled: bool) -> None:
    path = _path()
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(ENTRY, encoding="utf-8")
    else:
        path.unlink(missing_ok=True)
