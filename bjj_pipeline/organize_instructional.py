#!/usr/bin/env python3
"""Organize a local BJJ instructional folder using a product-page URL."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .organizer.errors import OrganizerError, UsageError
from .organizer.httputil import DEFAULT_USER_AGENT
from .organizer.pipeline import RuntimeOptions, run
from .organizer.repair import FIX_LABELS, parse_repair_answer


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Scrape a BJJ Fanatics product page and reorganize a local instructional "
            "folder as a Jellyfin/TMM TV show (NFO, artwork, volumes with named chapters)."
        )
    )
    from .cli_args import add_shared_arguments

    add_shared_arguments(parser)
    parser.add_argument(
        "--folder",
        type=Path,
        default=None,
        help="Show root folder. Alias of --library.",
    )
    parser.add_argument(
        "--season-order",
        default="",
        help="Comma-separated child folder names overriding publish-date season numbers",
    )
    parser.add_argument(
        "--container",
        choices=("keep", "mkv"),
        default="keep",
        help="keep original container (default) or remux/concat to mkv",
    )
    parser.add_argument(
        "--extras-policy",
        choices=("extras", "skip"),
        default="extras",
        help="Move unmatched leftover videos into extras/ (default) or leave them",
    )
    parser.add_argument(
        "--skip-chapters",
        action="store_true",
        help=(
            "Do not inject chapter markers. "
            "Segmented chapter files are still concatenated into volumes."
        ),
    )
    parser.add_argument("--ffmpeg", default=None, help="ffmpeg binary (default: PATH)")
    parser.add_argument("--ffprobe", default=None, help="ffprobe binary (default: PATH)")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    parser.add_argument("--json", action="store_true", dest="json_out", help="Print plan JSON to stdout")
    parser.add_argument(
        "--repair",
        action="store_true",
        help="Scan the show, print a checklist, and apply only the fixes you confirm",
    )
    parser.add_argument(
        "--repair-steps",
        default="",
        help='With --repair, apply these steps without a prompt: all, or letters such as "A, C"',
    )
    return parser


def _parse_repair_steps(text: str) -> set[str] | None:
    if not text.strip():
        return None
    if text.strip().lower() == "all":
        return {"ALL"}
    chosen = parse_repair_answer(text, list(FIX_LABELS))
    if chosen is None:
        raise UsageError(f'--repair-steps must be all or letters such as "B, C". Got {text!r}.')
    return chosen


def main(argv: list[str] | None = None) -> int:
    from .cli_args import (
        note_dry_run_wins,
        note_ignored,
        reject_different_paths,
        require,
        writing,
    )

    _configure_stdio()
    parser = build_parser()
    raw = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(raw)
    note_ignored("organize", raw)
    note_dry_run_wins(args)
    reject_different_paths(args.library, args.folder, "--library", "--folder")
    folder = args.library or args.folder
    require(folder is not None, "--library (or --folder) is required")
    order = [part.strip() for part in args.season_order.split(",") if part.strip()]
    try:
        repair_steps = _parse_repair_steps(args.repair_steps)
        options = RuntimeOptions(
            apply=writing("organize", args),
            container=args.container,
            extras_policy=args.extras_policy,
            skip_chapters=args.skip_chapters,
            season_order=order or None,
            user_agent=args.user_agent,
            ffmpeg=args.ffmpeg,
            ffprobe=args.ffprobe,
            json_out=args.json_out,
            repair=args.repair or repair_steps is not None,
            repair_steps=repair_steps,
        )
        return run(folder, args.urls, options)
    except OrganizerError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return exc.exit_code


if __name__ == "__main__":
    sys.exit(main())
