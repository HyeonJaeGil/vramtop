"""Load and save config.json and state.json. No GTK imports."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Host:
    name: str
    target: str  # Host alias from the SSH config, or user@host
    port: int | None = None
    identity_file: str | None = None  # a path; key material is never stored


def _default_shortcuts() -> dict[str, list[str]]:
    return {
        "next_tab": ["<Control>Right", "<Control>Page_Down"],
        "prev_tab": ["<Control>Left", "<Control>Page_Up"],
    }


@dataclass
class Config:
    interval_seconds: int = 2
    cores_shown: int = 16
    shortcuts: dict[str, list[str]] = field(default_factory=_default_shortcuts)
    hosts: list[Host] = field(default_factory=list)


def _xdg(variable: str, fallback: str) -> Path:
    return Path(os.environ.get(variable) or Path.home() / fallback) / "vramtop"


def config_path() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / "config.json"


def state_path() -> Path:
    return _xdg("XDG_STATE_HOME", ".local/state") / "state.json"


def _write_atomic(path: Path, data: dict) -> None:
    """Write to a temporary file and rename, so an interrupted save never corrupts the file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w") as file:
        file.write(json.dumps(data, indent=2) + "\n")
        file.flush()
        os.fsync(file.fileno())  # on disk before the rename, so a power cut keeps one of the two
    os.replace(tmp, path)


def _clamp(value, low: int, high: int) -> int:
    return min(max(int(value), low), high)


def _from_json(data: dict) -> Config:
    cfg = Config(
        interval_seconds=_clamp(data.get("interval_seconds", 2), 1, 10),
        cores_shown=_clamp(data.get("cores_shown", 16), 4, 256),
    )
    for key, accels in data.get("shortcuts", {}).items():
        if key in cfg.shortcuts and isinstance(accels, list):
            cfg.shortcuts[key] = [str(a) for a in accels]
    for h in data.get("hosts", []):
        port = h.get("port")
        cfg.hosts.append(
            Host(
                name=str(h.get("name") or h["target"]),
                target=str(h["target"]),
                port=int(port) if port else None,
                identity_file=h.get("identity_file") or None,
            )
        )
    return cfg


def load_config() -> tuple[Config, bool]:
    """Return (config, recovered). `recovered` means an unreadable file was moved to .bak."""
    path = config_path()
    if not path.exists():
        cfg = Config()
        save_config(cfg)
        return cfg, False
    try:
        return _from_json(json.loads(path.read_text())), False
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        os.replace(path, path.with_name("config.json.bak"))
        cfg = Config()
        save_config(cfg)
        return cfg, True


def save_config(cfg: Config) -> None:
    hosts = [{k: v for k, v in asdict(h).items() if v is not None} for h in cfg.hosts]
    _write_atomic(
        config_path(),
        {
            "version": 1,
            "interval_seconds": cfg.interval_seconds,
            "cores_shown": cfg.cores_shown,
            "shortcuts": cfg.shortcuts,
            "hosts": hosts,
        },
    )


def load_state() -> dict:
    """Window size, last tab and per-host core expansion. Losing it is harmless."""
    try:
        state = json.loads(state_path().read_text())
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    _write_atomic(state_path(), state)
