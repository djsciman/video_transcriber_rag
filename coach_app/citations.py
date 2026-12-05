"""Accept-time ruleset lock and open-time playback path resolution."""

from __future__ import annotations

from pathlib import Path

LOCKED_INSTRUCTIONAL_RULESETS = {
    "Finishing Leg Locks": "no-gi",
    "Master The Move Arm Drags": "no-gi",
    "Master The Move The Side Crucifix": "no-gi",
    "Jay Rods Judo": "no-gi",
    "Half Guard Passing and Dynamic Pins": "gi",
    "Mastering The Knee Weave System": "gi",
}

_VIDEO_SUFFIXES = frozenset({".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v"})


def instructional_ruleset(name: str, ruleset: str | None = None) -> str:
    return LOCKED_INSTRUCTIONAL_RULESETS.get(name, ruleset or "")


def playback_handle(video_file: str, timestamp: float) -> str:
    return f"{video_file}@{timestamp}"


def apply_statement_edits(statement: dict, *, movement=None, step_bullets=None) -> dict:
    draft = dict(statement)
    if movement is not None:
        draft["movement"] = movement
    if step_bullets is not None:
        bullets = tuple(step_bullets)
        draft["step_bullets"] = bullets
        draft["cleaned_statement"] = " ".join(bullets)
    return draft


def is_concept_pick(citation) -> bool:
    """True when this curated technique points at an accepted concept."""
    row = _index_row(getattr(citation, "unique_identifier", ""))
    return row is not None and row.kind == "concept"


def concept_lines(citation) -> tuple[str, ...]:
    """Concept string, instructor, volume, chapter, and the chapter playback handle."""
    row = _index_row(getattr(citation, "unique_identifier", ""))
    if row is None or row.kind != "concept":
        return ()
    lines: list[str] = []
    if row.concept:
        lines.append(row.concept)
    if row.instructor:
        lines.append(row.instructor)
    if row.video_file:
        lines.append(row.video_file)
    if row.chapter_title:
        lines.append(row.chapter_title)
    if row.video_file:
        lines.append(playback_handle(row.video_file, row.chapter_start))
    return tuple(lines)


def _index_row(unique_identifier: str):
    ident = unique_identifier.strip() if isinstance(unique_identifier, str) else ""
    if not ident:
        return None
    from coach_app.settings import extracted_index_path

    path = extracted_index_path()
    if path is None or not path.is_file():
        return None
    from coach_app.extracted_index import ExtractedIndex

    index = ExtractedIndex.open(path)
    try:
        return index.by_unique_identifier(ident)
    finally:
        index.close()


def resolve_video_playback(
    *,
    video_root,
    transcript_folder: str,
    video_file: str,
    speech_start: float,
) -> tuple[Path, float, bool]:
    named = Path(video_root) / transcript_folder / video_file
    available = named.is_file() and named.suffix.casefold() in _VIDEO_SUFFIXES
    return named, float(speech_start), available
