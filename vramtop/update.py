"""Self update from GitHub Releases: find a newer .deb, download it, install it.

No GTK imports. check() and install() block on the network, so the window runs them
off the main thread.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

LATEST_URL = "https://api.github.com/repos/HyeonJaeGil/vramtop/releases/latest"
DOWNLOAD_PREFIX = "https://github.com/HyeonJaeGil/vramtop/releases/download/"
ASSET = "vramtop.deb"
HEADERS = {"User-Agent": "vramtop-updater", "Accept": "application/vnd.github+json"}
NOTES_LIMIT = 4000  # characters of release notes shown in the dialog
CANCELLED = 126  # pkexec: the password prompt was dismissed


@dataclass
class Update:
    version: str  # without the tag's leading "v"
    notes: str
    url: str


def installed_from_deb() -> bool:
    """Only the .deb build writes _version.py; a source checkout never updates itself."""
    return Path(__file__).with_name("_version.py").exists()


def parse_version(text: str) -> tuple[int, int, int] | None:
    """The leading X.Y.Z of "v1.2.3" or "1.2.3+local", as numbers."""
    match = re.match(r"v?(\d+)\.(\d+)\.(\d+)(?![\d.])", text) if isinstance(text, str) else None
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def asset_url(release: dict) -> str | None:
    """Download link of vramtop.deb in a release, accepted only from this repository."""
    assets = release.get("assets")
    for asset in assets if isinstance(assets, list) else []:
        if isinstance(asset, dict) and asset.get("name") == ASSET:
            url = asset.get("browser_download_url")
            if isinstance(url, str) and url.startswith(DOWNLOAD_PREFIX):
                return url
    return None


def pick(release: object, current: str) -> Update | None:
    """The update a release JSON offers over version `current`, or None."""
    if not isinstance(release, dict):
        return None
    tag = release.get("tag_name")
    new, old = parse_version(tag), parse_version(current)
    url = asset_url(release)
    # A tag has to be exactly vX.Y.Z: the dialog shows it and it must not be free text.
    if not new or not old or new <= old or not url or tag.lstrip("v") != ".".join(map(str, new)):
        return None
    body = release.get("body")
    notes = body.strip() if isinstance(body, str) else ""
    if len(notes) > NOTES_LIMIT:
        notes = notes[:NOTES_LIMIT].rstrip() + "…"
    return Update(tag.lstrip("v"), notes, url)


def check(current: str) -> Update | None:
    """Ask GitHub for the latest release. Blocks; any failure means "no update"."""
    try:
        request = urllib.request.Request(LATEST_URL, headers=HEADERS)
        with urllib.request.urlopen(request, timeout=10) as response:
            return pick(json.load(response), current)
    except Exception:  # offline, rate limited, not JSON: try again tomorrow
        return None


def install(url: str) -> int:
    """Download the .deb to a private directory and install it as root. Blocks.

    Returns the exit status of pkexec (0 = installed, CANCELLED = prompt dismissed);
    raises on a refused link or a failed download.
    """
    if not url.startswith(DOWNLOAD_PREFIX):
        raise ValueError("not a vramtop release asset")
    directory = tempfile.mkdtemp(prefix="vramtop-update-")  # mode 0700
    try:
        deb = Path(directory) / ASSET
        request = urllib.request.Request(url, headers={"User-Agent": HEADERS["User-Agent"]})
        with urllib.request.urlopen(request, timeout=30) as response, open(deb, "wb") as file:
            shutil.copyfileobj(response, file)
        return subprocess.run(
            ["pkexec", "apt-get", "install", "-y", str(deb)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
    finally:
        shutil.rmtree(directory, ignore_errors=True)
