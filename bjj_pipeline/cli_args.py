"""Flags shared by every bjj_pipeline command.

Parsing accepts the whole set. Each command then honors the flags it implements
and prints one note per flag that was actually passed and then ignored.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence, TextIO

SHARED_FLAGS = (
    "--library",
    "--corpus",
    "--video",
    "--url",
    "--matches",
    "--output",
    "--apply",
    "--dry-run",
    "--force",
    "--force-stage",
    "--stages",
    "--embed",
    "--llm",
    "--method",
    "--provider",
    "--model",
    "--extracted-index",
)

STAGE_IDS = ("match", "organize", "chapters", "transcribe", "prepare", "embed")
STAGE_ALIASES = {"detect": "chapters"}
COMMANDS_NOT_STAGES = ("scan", "compare-llm", "run")

# Preview when neither --apply nor --dry-run is passed. The other commands write.
PREVIEW_BY_DEFAULT = frozenset({"run", "organize", "chapters", "embed"})

HONORED = {
    "match": frozenset(
        {"--library", "--matches", "--output", "--force", "--apply", "--dry-run"}
    ),
    "organize": frozenset({"--library", "--url", "--apply", "--dry-run", "--force"}),
    "chapters": frozenset(
        {"--video", "--apply", "--dry-run", "--force", "--embed", "--output"}
    ),
    "embed": frozenset({"--video", "--apply", "--dry-run", "--force"}),
    "scan": frozenset({"--library", "--corpus", "--output", "--apply", "--dry-run"}),
    "transcribe": frozenset(
        {"--library", "--corpus", "--video", "--force", "--apply", "--dry-run"}
    ),
    "prepare": frozenset(
        {
            "--library",
            "--corpus",
            "--video",
            "--force",
            "--apply",
            "--dry-run",
            "--llm",
            "--method",
            "--provider",
            "--model",
            "--extracted-index",
        }
    ),
    "compare-llm": frozenset(
        {"--corpus", "--library", "--output", "--dry-run", "--provider", "--model"}
    ),
    "run": frozenset(flag for flag in SHARED_FLAGS if flag != "--output"),
}


def canonical_stage(name: str) -> str:
    return STAGE_ALIASES.get(name, name)


def _stage_token(text: str) -> str:
    name = text.strip()
    if not name:
        raise argparse.ArgumentTypeError("empty stage name")
    if name in COMMANDS_NOT_STAGES:
        raise argparse.ArgumentTypeError(f"{name} is a command, not a stage")
    canon = canonical_stage(name)
    if canon not in STAGE_IDS:
        allowed = ", ".join(STAGE_IDS)
        raise argparse.ArgumentTypeError(
            f"unknown stage {name!r}; choose one of: {allowed} (detect is chapters)"
        )
    return canon


def stage_list(text: str) -> list[str]:
    chosen: list[str] = []
    for part in text.split(","):
        if not part.strip():
            continue
        stage = _stage_token(part)
        if stage not in chosen:
            chosen.append(stage)
    if not chosen:
        raise argparse.ArgumentTypeError("--stages is empty")
    return chosen


def add_shared_arguments(parser: argparse.ArgumentParser) -> None:
    from .prepare import (
        DEFAULT_LLM_METHOD,
        DEFAULT_LLM_PROVIDER,
        LLM_METHODS,
        LLM_PROVIDERS,
    )

    parser.add_argument(
        "--library",
        type=Path,
        default=None,
        help="Video library root. For organize, a show folder is a library of one show.",
    )
    parser.add_argument(
        "--corpus",
        type=Path,
        default=None,
        help="Transcript tree. Also the transcribe output root and the scan transcript root.",
    )
    parser.add_argument(
        "--video",
        type=Path,
        default=None,
        help="Limit the walk to one video file or folder. Required by chapters and embed.",
    )
    parser.add_argument(
        "--url",
        action="append",
        dest="urls",
        default=[],
        help="Product URL. Repeat for more than one product on a single show.",
    )
    parser.add_argument(
        "--matches",
        type=Path,
        default=None,
        help="Match CSV (folder_path, product_url).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Command output path. Match uses this as the CSV when --matches is omitted.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write. On run, organize, chapters, and embed this turns the preview into a write.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview. Wins over --apply.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Redo a selected stage whose own artifact already exists.",
    )
    parser.add_argument(
        "--force-stage",
        type=_stage_token,
        choices=tuple(dict.fromkeys((*STAGE_IDS, "detect"))),
        default=None,
        help=(
            "Run this stage even if it is already done, or the artifact it needs is missing. "
            "Other selected stages still run. detect is an alias of chapters."
        ),
    )
    parser.add_argument(
        "--stages",
        type=stage_list,
        default=None,
        help=(
            "Comma-separated run stages "
            "(default match,organize,chapters,transcribe,prepare). "
            "scan, compare-llm, and run are commands, not stages."
        ),
    )
    parser.add_argument(
        "--embed",
        action="store_true",
        help="Remux an existing chapter sidecar. Does not scan, and does not imply --apply.",
    )
    parser.add_argument(
        "--llm",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Staged extract. Default on for run, off for prepare. --no-llm is nest-only.",
    )
    parser.add_argument(
        "--method",
        choices=LLM_METHODS,
        default=DEFAULT_LLM_METHOD,
        help="How --llm calls the model. staged (default) or one-call.",
    )
    parser.add_argument(
        "--provider",
        choices=sorted(LLM_PROVIDERS),
        default=DEFAULT_LLM_PROVIDER,
        help="Chat vendor for --llm. Env: BJJ_LLM_PROVIDER.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override the provider default model. Env: BJJ_LLM_MODEL.",
    )
    parser.add_argument(
        "--extracted-index",
        type=Path,
        default=None,
        help="SQLite extracted index. run and prepare honor it; other commands note it.",
    )


def note_ignored(
    command: str,
    argv: Sequence[str] | None,
    stderr: TextIO | None = None,
) -> None:
    """One stderr line per shared flag that was passed and this command ignores."""
    if not argv:
        return
    stream = stderr if stderr is not None else sys.stderr
    honored = HONORED.get(command, frozenset())
    seen: list[str] = []
    for token in argv:
        if not token.startswith("--"):
            continue
        name = token.split("=", 1)[0]
        if name == "--no-llm":
            name = "--llm"
        if name not in SHARED_FLAGS or name in seen:
            continue
        seen.append(name)
        if name not in honored:
            stream.write(f"note: {command} ignores {name}\n")


def note_dry_run_wins(args: argparse.Namespace, stderr: TextIO | None = None) -> None:
    if getattr(args, "dry_run", False) and getattr(args, "apply", False):
        stream = stderr if stderr is not None else sys.stderr
        stream.write("note: --dry-run wins over --apply\n")


def writing(command: str, args: argparse.Namespace) -> bool:
    """True when this invocation should write."""
    if getattr(args, "dry_run", False):
        return False
    if getattr(args, "apply", False):
        return True
    return command not in PREVIEW_BY_DEFAULT


def llm_enabled(command: str, args: argparse.Namespace) -> bool:
    chosen = getattr(args, "llm", None)
    if chosen is None:
        return command == "run"
    return bool(chosen)


def reject_different_paths(left, right, left_name: str, right_name: str) -> None:
    if left is None or right is None:
        return
    if Path(left) != Path(right):
        sys.stderr.write(
            f"error: {left_name} and {right_name} point at different paths\n"
        )
        raise SystemExit(2)


def require(ok: bool, message: str) -> None:
    if not ok:
        sys.stderr.write(f"error: {message}\n")
        raise SystemExit(2)
