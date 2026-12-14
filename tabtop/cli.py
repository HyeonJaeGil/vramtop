"""Command line entry point."""

import argparse

from . import __version__


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="tabtop",
        description="CPU, memory and NVIDIA GPU usage of this PC and SSH servers, in tabs.",
    )
    parser.add_argument("--version", action="version", version=f"tabtop {__version__}")
    parser.parse_args()
