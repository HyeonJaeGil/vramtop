"""Load and save config.json and state.json. No GTK imports."""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Host:
    name: str
    target: str  # Host alias from the SSH config, or user@host
    port: int | None = None
    identity_file: str | None = None  # a path; key material is never stored

    @property
    def login_id(self) -> str:
        """What remembered answers are filed under: the same name on another port is
        another server."""
        return f"{self.target}:{self.port}" if self.port else self.target


def _default_shortcuts() -> dict[str, list[str]]:
    return {
        "next_tab": ["<Control>Right", "<Control>Page_Down"],
        "prev_tab": ["<Control>Left", "<Control>Page_Up"],
    }


@dataclass
class Config:
    interval_seconds: int = 1
    cores_shown: int = 16
    opacity_percent: int = 100  # 30 is the floor, so the window never becomes invisible
    shortcuts: dict[str, list[str]] = field(default_factory=_default_shortcuts)
    hosts: list[Host] = field(default_factory=list)
    check_updates: bool = True


def _xdg(variable: str, fallback: str) -> Path:
    return Path(os.environ.get(variable) or Path.home() / fallback) / "vramtop"


def config_path() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / "config.json"


def state_path() -> Path:
    return _xdg("XDG_STATE_HOME", ".local/state") / "state.json"


def _write_atomic(path: Path, data: dict) -> None:
    """Write to a temporary file and rename, so an interrupted save never corrupts the file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(json.dumps(data, indent=2) + "\n")
            file.flush()
            os.fsync(file.fileno())  # on disk before the rename, so a power cut keeps one of two
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _clamp(value, low: int, high: int) -> int:
    if isinstance(value, bool):
        raise TypeError("boolean is not a valid integer setting")
    return min(max(int(value), low), high)


def validate_target(target: str) -> bool:
    """SSH targets must be a single non-option token with no control characters."""
    return (
        bool(target)
        and not target.startswith("-")
        and not any(ch.isspace() or ord(ch) < 32 for ch in target)
    )


def _from_json(data: dict) -> Config:
    if not isinstance(data, dict):
        raise TypeError("config root must be an object")
    cfg = Config(
        interval_seconds=_clamp(data.get("interval_seconds", 1), 1, 10),
        cores_shown=_clamp(data.get("cores_shown", 16), 4, 256),
        opacity_percent=_clamp(data.get("opacity_percent", 100), 30, 100),
    )
    shortcuts = data.get("shortcuts", {})
    if not isinstance(shortcuts, dict):
        raise TypeError("shortcuts must be an object")
    for key, accels in shortcuts.items():
        if key in cfg.shortcuts and isinstance(accels, list):
            cfg.shortcuts[key] = [str(a) for a in accels]
    cfg.check_updates = data.get("check_updates", True)
    if not isinstance(cfg.check_updates, bool):
        raise TypeError("check_updates must be a boolean")
    hosts = data.get("hosts", [])
    if not isinstance(hosts, list):
        raise TypeError("hosts must be a list")
    for h in hosts:
        if not isinstance(h, dict):
            raise TypeError("host entry must be an object")
        raw_target = h["target"]
        if not isinstance(raw_target, str):
            raise TypeError("host target must be a string")
        target = raw_target.strip()
        if not validate_target(target):
            raise ValueError(f"invalid host target: {target!r}")
        raw_port = h.get("port")
        if raw_port is None or raw_port == "":
            port = None
        elif isinstance(raw_port, bool):
            raise TypeError("port cannot be a boolean")
        else:
            port = int(raw_port)
            if not (1 <= port <= 65535):
                raise ValueError(f"port out of range: {port}")
        raw_ident = h.get("identity_file")
        if raw_ident is not None and not isinstance(raw_ident, str):
            raise TypeError("identity_file must be a string")
        raw_name = h.get("name")
        name = str(raw_name).strip() if raw_name is not None else ""
        cfg.hosts.append(
            Host(
                name=name or target,
                target=target,
                port=port,
                identity_file=raw_ident.strip() if raw_ident and raw_ident.strip() else None,
            )
        )
    return cfg


def load_config(create: bool = True) -> tuple[Config, bool]:
    """Return (config, recovered). `recovered` means an unreadable file was moved to .bak."""
    path = config_path()
    if not path.exists():
        cfg = Config()
        if create:
            save_config(cfg)
        return cfg, False
    try:
        return _from_json(json.loads(path.read_text(encoding="utf-8"))), False
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        if not create:
            return Config(), True
        try:
            os.replace(path, path.with_name("config.json.bak"))
        except OSError:
            pass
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
            "opacity_percent": cfg.opacity_percent,
            "shortcuts": cfg.shortcuts,
            "check_updates": cfg.check_updates,
            "hosts": hosts,
        },
    )


def load_state() -> dict:
    """Window size, last tab and per-host core expansion. Losing it is harmless."""
    try:
        state = json.loads(state_path().read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    try:
        _write_atomic(state_path(), state)
    except OSError:
        pass  # losing UI state is harmless and must never block closing or quitting
