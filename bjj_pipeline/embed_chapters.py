"""Remux an existing chapter sidecar into one video. Does not scan for title cards."""

from __future__ import annotations

import sys
from pathlib import Path

from .generate_chapters import _embed_only


def build_parser():
    import argparse

    from .cli_args import add_shared_arguments

    parser = argparse.ArgumentParser(
        description="Remux an existing chapter sidecar into a video. Does not scan."
    )
    add_shared_arguments(parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    from .cli_args import note_dry_run_wins, note_ignored, require, writing

    raw = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(raw)
    note_ignored("embed", raw)
    note_dry_run_wins(args)
    require(args.video is not None, "--video is required")
    return _embed_only(Path(args.video), write=writing("embed", args))


if __name__ == "__main__":
    sys.exit(main())
