"""Host aliases from the user's SSH configuration. No GTK imports."""

from __future__ import annotations

import glob
import re
import shlex
from pathlib import Path


def host_aliases(files: list[Path] | None = None) -> list[tuple[str, str]]:
    """Return (alias, file it came from) for every concrete Host entry.

    Follows Include directives. Patterns with wildcards or negation are not hosts one can
    connect to, so they are left out.
    """
    home = Path.home()
    found: dict[str, str] = {}
    seen: set[Path] = set()

    def shown(path: Path) -> str:
        return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)

    def read(path: Path, base: Path) -> None:
        try:
            if not path.is_file():
                return
            real = path.resolve()
        except OSError:
            return
        if real in seen:
            return
        seen.add(real)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        for line in text.splitlines():
            match = re.match(r"\s*(\w+)\s*=?\s*(.*)", line)  # "Key value" or "Key=value"
            if not match:
                continue
            try:
                args = shlex.split(match[2], comments=True)
            except ValueError:
                args = match[2].split()
            key = match[1].lower()
            if key == "host":
                for alias in args:
                    if not re.search(r"[*?!]", alias):
                        found.setdefault(alias, shown(path))
            elif key == "include":
                for pattern in args:
                    # Relative includes are relative to the directory of the top-level file.
                    full = Path(pattern).expanduser()
                    for name in sorted(glob.glob(str(full if full.is_absolute() else base / full))):
                        read(Path(name), base)

    for path in default_files(home) if files is None else files:
        read(path, path.parent)
    return list(found.items())


def default_files(home: Path) -> list[Path]:
    """The usual places for SSH client configuration, most specific first.

    ssh itself reads only the first file of each pair, and the directories only where that
    file has an Include for them. The directories are searched anyway: a host kept there is
    most likely one the user wants to see, and the list shows which file it came from.
    """
    paths = [home / ".ssh/config"]
    for pattern in (".ssh/config.d/*", ".ssh/conf.d/*"):
        paths += sorted(home.glob(pattern))
    paths.append(Path("/etc/ssh/ssh_config"))
    paths += sorted(Path("/etc/ssh/ssh_config.d").glob("*.conf"))
    return [path for path in paths if not path.name.endswith(("~", ".bak", ".swp"))]
