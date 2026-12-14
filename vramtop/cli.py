"""Command line entry point."""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys

from . import __version__


def dump(host_name: str | None) -> int:
    """Print one sample as JSON: the whole collection path, without a window."""
    from gi.repository import GLib

    from .config import Host, load_config
    from .session import Session

    host = None
    if host_name:
        hosts = load_config()[0].hosts
        # A name that is not configured is tried as an SSH target, like `ssh NAME`.
        host = next((h for h in hosts if h.name == host_name), Host(host_name, host_name))

    loop = GLib.MainLoop()
    status = 0

    def changed():
        nonlocal status
        if session.state == "connected" and session.sample.cpu is not None:
            # CPU usage needs two samples, so the first one is skipped.
            data = dataclasses.asdict(session.sample)
            del data["raw_cpu"]
            print(json.dumps(data, indent=2))
        elif session.state == "disconnected":
            print(f"vramtop: {session.error}", file=sys.stderr)
            status = 1
        else:
            return
        loop.quit()

    session = Session(host, 1, changed)
    session.start()
    loop.run()
    session.stop()
    return status


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="vramtop",
        description="CPU, memory and NVIDIA GPU usage of this PC and SSH servers, in tabs.",
    )
    parser.add_argument("--version", action="version", version=f"vramtop {__version__}")
    parser.add_argument("--dump", action="store_true", help="print one sample as JSON and exit")
    parser.add_argument("--host", metavar="NAME", help="with --dump: a configured server")
    parser.add_argument("--smoke", action="store_true", help=argparse.SUPPRESS)  # for CI
    args = parser.parse_args()
    if args.host and not args.dump:
        parser.error("--host needs --dump")
    if args.dump:
        sys.exit(dump(args.host))
    from .app import run

    sys.exit(run(args.smoke))
