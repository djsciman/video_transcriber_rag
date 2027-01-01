"""One command that sequences match, organize, chapters, transcribe, and prepare."""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path
from typing import Callable, Sequence, TextIO

from .match_bjjfanatics import collect_folders

DEFAULT_STAGES = ("match", "organize", "chapters", "transcribe", "prepare")
STAGE_CHOICES = ("match", "organize", "chapters", "detect", "transcribe", "prepare", "embed")

MatchFn = Callable[[Path], str]
OrganizeFn = Callable[..., int]
DetectFn = Callable[..., int]
TranscribeFn = Callable[..., int]
PrepareFn = Callable[..., int]
ChapterCountFn = Callable[[Path], int]


def _print(stdout: TextIO, status: str, stage: str, name: str, reason: str = "") -> None:
    line = f"{status:<4}  {stage:<10}  {name}"
    if reason:
        line += f"  ({reason})"
    stdout.write(line + "\n")


def _default_match(folder: Path) -> str:
    from .organizer.fanatics_search import lookup_candidates

    hits = lookup_candidates(folder.name)
    return hits[0].url if hits else ""


def _default_organize(folder: Path, url: str | None, *, apply: bool) -> int:
    from .organizer.errors import OrganizerError
    from .organizer.pipeline import RuntimeOptions, run

    try:
        return run(folder, [url] if url else [], RuntimeOptions(apply=apply))
    except OrganizerError:
        return 1


def _default_detect(video: Path, *, force: bool, apply: bool) -> int:
    from . import generate_chapters

    return generate_chapters.run(video, force=force, apply=apply)


def _default_transcribe(video: Path, output: Path, *, force: bool) -> int:
    from . import batch_panoscribe

    result = batch_panoscribe.process_volume(
        video,
        output,
        ocr=False,
        force=force,
        speech_command=batch_panoscribe.default_speech_command,
        chapter_command=batch_panoscribe.extract_chapters,
        count_hotword_tokens=batch_panoscribe.default_count_hotword_tokens,
    )
    return 0 if result in {"created", "updated", "unchanged"} else 1


def _default_prepare(
    json_path: Path,
    corpus_root: Path,
    video_library_root: Path | None = None,
    *,
    llm: bool = False,
    force: bool = False,
    provider: str | None = None,
    model: str | None = None,
    method: str | None = None,
) -> int:
    from .prepare import (
        DEFAULT_LLM_METHOD,
        _cleanup_spec,
        _extract_spec,
        make_completer,
        prepare_volume,
    )

    if not llm:
        return prepare_volume(
            json_path,
            corpus_root,
            video_library_root,
            force=force,
        )
    staged = (method or DEFAULT_LLM_METHOD) == "staged"
    if staged:
        return prepare_volume(
            json_path,
            corpus_root,
            video_library_root,
            cleaner=make_completer(
                provider, model, spec=_cleanup_spec(), reasoning_effort="low"
            ),
            extractor=make_completer(
                provider, model, spec=_extract_spec(), reasoning_effort="medium"
            ),
            force=force,
        )
    return prepare_volume(
        json_path,
        corpus_root,
        video_library_root,
        completer=make_completer(provider, model),
        force=force,
    )


def _default_chapter_count(video: Path) -> int:
    from .organizer.chapters import probe_chapter_count

    return probe_chapter_count(video, "ffprobe")


def _chapter_sidecar(video: Path) -> Path:
    from . import generate_chapters

    return generate_chapters.output_path(video)


def _uncombined_parents(videos: Sequence[Path], counts: dict[Path, int]) -> set[Path]:
    from .completeness_scan import is_combined_volume

    grouped: dict[Path, list[Path]] = {}
    for video in videos:
        grouped.setdefault(video.parent, []).append(video)
    skipped: set[Path] = set()
    for parent, group in grouped.items():
        if len(group) < 2:
            continue
        if any(
            is_combined_volume(video, [{}] * max(counts.get(video, 0), 0))
            for video in group
        ):
            continue
        skipped.add(parent)
    return skipped


def _load_csv(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    found: dict[str, str] = {}
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                folder = (row.get("folder_path") or "").strip()
                url = (row.get("product_url") or "").strip()
                if not folder:
                    continue
                try:
                    key = str(Path(folder).resolve())
                except OSError:
                    key = folder
                found[key] = url
    except OSError:
        return {}
    return found


def _write_csv(path: Path, rows: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["folder_path", "product_url"])
        writer.writeheader()
        for folder_path, url in rows.items():
            writer.writerow({"folder_path": folder_path, "product_url": url})


def _csv_url(rows: dict[str, str], folder: Path) -> str:
    try:
        key = str(folder.resolve())
    except OSError:
        key = str(folder)
    return (rows.get(key) or "").strip()


def _forced(stage: str, force: bool, force_stage: str | None) -> bool:
    canon = "chapters" if force_stage == "detect" else force_stage
    return force or canon == stage


def _selected_stages(stages: Sequence[str] | None, embed: bool) -> list[str]:
    if stages is None:
        chosen = list(DEFAULT_STAGES)
    else:
        chosen = []
        for stage in stages:
            canon = "chapters" if stage == "detect" else stage
            if canon not in chosen:
                chosen.append(canon)
    if embed and "embed" not in chosen:
        chosen.append("embed")
    return chosen


_BLOCKING_SKIPS = frozenset(
    {
        "chapters failed",
        "no chapters",
        "transcribe failed",
        "no transcript",
        "prepare failed",
        "no concepts",
    }
)


def _library_is_one_show(folder: Path) -> bool:
    from .organizer.naming import season_folder_number

    if (folder / "tvshow.nfo").is_file():
        return True
    try:
        children = list(folder.iterdir())
    except OSError:
        return False
    if any(child.is_dir() and season_folder_number(child.name) is not None for child in children):
        return True
    videos = [child for child in children if child.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
    dirs = [child for child in children if child.is_dir()]
    return bool(videos) and not dirs


def _in_season_folder(video: Path) -> bool:
    from .organizer.naming import season_folder_number

    return season_folder_number(video.parent.name) is not None


def _json_video_file(path: Path) -> str:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    value = payload.get("video_file")
    return value if isinstance(value, str) else ""


def _video_indexed(index_path: Path, video_file: str) -> bool:
    import sqlite3

    if not video_file or not index_path.is_file():
        return False
    uri = index_path.resolve().as_posix()
    try:
        conn = sqlite3.connect(f"file:{uri}?mode=ro", uri=True)
    except sqlite3.Error:
        return False
    try:
        row = conn.execute(
            "SELECT 1 FROM extract WHERE video_file = ? LIMIT 1",
            (video_file,),
        ).fetchone()
    except sqlite3.Error:
        return False
    finally:
        conn.close()
    return row is not None


def _upsert_volume(json_path: Path, corpus: Path, index_path: Path) -> None:
    from coach_app.extracted_index import ExtractedIndex

    from .prepare import _upsert_prepared_volume

    payload = json.loads(json_path.read_text(encoding="utf-8"))
    index = ExtractedIndex.open(index_path)
    try:
        _upsert_prepared_volume(payload, json_path, corpus, index)
    finally:
        index.close()


def _organize_done(folder: Path) -> bool:
    from .organizer.naming import season_folder_number

    if not (folder / "tvshow.nfo").is_file():
        return False
    try:
        children = folder.iterdir()
    except OSError:
        return False
    return any(child.is_dir() and season_folder_number(child.name) is not None for child in children)


def _walk_volumes(folder: Path, selected: list[Path] | None = None) -> list[Path]:
    from . import batch_panoscribe

    videos = batch_panoscribe.walk_videos(folder)
    if selected is None:
        return videos
    wanted = {path.resolve() for path in selected}
    return [path for path in videos if path.resolve() in wanted]


def _transcript_done(output: Path) -> bool:
    from . import batch_panoscribe

    try:
        _data, info = batch_panoscribe.inspect_transcript(output)
    except batch_panoscribe.TranscriptError:
        return False
    return bool(info["transcript_raw_present"])


def _stream_isatty(stdin, isatty: bool | None) -> bool:
    if isatty is not None:
        return isatty
    check = getattr(stdin, "isatty", None)
    return bool(check()) if callable(check) else False


def _transcript_repo(corpus: Path) -> Path | None:
    """Directory that contains tools/build_index.py.

    --corpus is the transcript tree, often <repo>/library. The index builder
    is tools/build_index.py in that repo, so the working directory is the
    corpus itself when the script is there, otherwise the corpus parent.
    """
    for candidate in (corpus, corpus.parent):
        if (candidate / "tools" / "build_index.py").is_file():
            return candidate
    return None


def _rebuild_transcript_index(corpus: Path, stdout: TextIO) -> int:
    root = _transcript_repo(corpus)
    if root is None:
        return 0
    label = root.name
    _print(stdout, "RUN", "build_index", label)
    stdout.flush()
    try:
        completed = subprocess.run(
            ["py", "-3", "tools/build_index.py"],
            cwd=root,
        )
    except OSError as exc:
        _print(stdout, "FAIL", "build_index", label, str(exc))
        return 1
    if completed.returncode:
        _print(stdout, "FAIL", "build_index", label, f"exit {completed.returncode}")
        return 1
    return 0


def run(
    library: Path,
    corpus: Path,
    *,
    matches: Path | None = None,
    apply: bool = False,
    force: bool = False,
    force_stage: str | None = None,
    embed: bool = False,
    llm: bool = False,
    video: Path | str | None = None,
    stages: Sequence[str] | None = None,
    urls: Sequence[str] | None = None,
    provider: str | None = None,
    model: str | None = None,
    method: str | None = None,
    extracted_index: Path | None = None,
    do_index: bool = False,
    match: MatchFn | None = None,
    organize: OrganizeFn | None = None,
    detect: DetectFn | None = None,
    transcribe: TranscribeFn | None = None,
    prepare: PrepareFn | None = None,
    chapter_count: ChapterCountFn | None = None,
    stdin=None,
    stdout: TextIO | None = None,
    isatty: bool | None = None,
) -> int:
    library = Path(library)
    corpus = Path(corpus)
    if force_stage == "detect":
        force_stage = "chapters"
    cli_urls = [item.strip() for item in (urls or []) if item and str(item).strip()]
    matches_path = Path(matches) if matches is not None else library / "bjjfanatics_matches.csv"
    stdout = stdout if stdout is not None else sys.stdout
    stdin = stdin if stdin is not None else sys.stdin
    tty = _stream_isatty(stdin, isatty)
    match_fn = match or _default_match
    if organize is None:
        def organize_fn(folder: Path, url: str | None, *, apply: bool) -> int:
            from .organizer.errors import OrganizerError
            from .organizer.pipeline import RuntimeOptions, run as organize_run

            chosen = list(cli_urls) if cli_urls else ([url] if url else [])
            try:
                return organize_run(folder, chosen, RuntimeOptions(apply=apply))
            except OrganizerError:
                return 1
    else:
        organize_fn = organize
    detect_fn = detect or _default_detect
    transcribe_fn = transcribe or _default_transcribe
    if prepare is None:
        def prepare_fn(
            json_path: Path,
            corpus_root: Path,
            video_library_root: Path | None = None,
        ) -> int:
            return _default_prepare(
                json_path,
                corpus_root,
                video_library_root,
                llm=llm,
                force=_forced("prepare", force, force_stage),
                provider=provider,
                model=model,
                method=method,
            )
    else:
        prepare_fn = prepare
    chapter_count_fn = chapter_count or _default_chapter_count
    selected = _selected_stages(stages, embed)
    csv_rows = _load_csv(matches_path)
    failed = False

    only_videos: list[Path] | None = None
    if video is not None:
        from .batch_panoscribe import select_videos

        try:
            only_videos = select_videos(library, video)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2

    folders = [folder for folder, _name in collect_folders(library)]
    if only_videos is not None:
        wanted = {path.resolve() for path in only_videos}
        folders = [
            folder
            for folder in folders
            if any(path.is_relative_to(folder.resolve()) for path in wanted)
        ]
    if cli_urls and _library_is_one_show(library):
        folders = [library]
    if cli_urls and len(folders) != 1:
        sys.stderr.write(
            "error: --url applies to one show folder. "
            "Put product URLs in the match CSV for a library.\n"
        )
        return 2

    def emit(status: str, stage: str, name: str, reason: str = "", *, count_fail: bool = True) -> None:
        nonlocal failed
        _print(stdout, status, stage, name, reason)
        if status == "FAIL" and count_fail:
            failed = True
        elif apply and status == "SKIP" and reason in _BLOCKING_SKIPS:
            failed = True

    index_path = Path(extracted_index) if extracted_index else None
    if do_index and index_path is None:
        try:
            from coach_app.settings import extracted_index_path

            index_path = extracted_index_path()
        except Exception:  # noqa: BLE001
            index_path = None

    for folder in folders:
        key = str(folder.resolve())
        url = cli_urls[0] if cli_urls else _csv_url(csv_rows, folder)
        organize_status = "SKIP"

        if "match" in selected:
            has_url = bool(url)
            redo = _forced("match", force, force_stage)
            if has_url and not redo:
                _print(stdout, "SKIP", "match", folder.name)
            elif not apply:
                _print(stdout, "RUN", "match", folder.name)
            else:
                try:
                    found = (match_fn(folder) or "").strip()
                except Exception as exc:  # noqa: BLE001
                    _print(stdout, "FAIL", "match", folder.name, str(exc))
                    failed = True
                else:
                    url = found
                    csv_rows[key] = found
                    _write_csv(matches_path, csv_rows)
                    _print(stdout, "RUN", "match", folder.name)

        if "organize" in selected:
            redo = _forced("organize", force, force_stage)
            done = _organize_done(folder)
            if done and not redo:
                _print(stdout, "SKIP", "organize", folder.name)
                organize_status = "SKIP"
            elif not url and not tty:
                _print(stdout, "FAIL", "organize", folder.name, "no product URL")
                failed = True
                organize_status = "FAIL"
            else:
                try:
                    code = organize_fn(folder, url or None, apply=apply)
                except Exception as exc:  # noqa: BLE001
                    _print(stdout, "FAIL", "organize", folder.name, str(exc))
                    failed = True
                    organize_status = "FAIL"
                else:
                    if code:
                        _print(stdout, "FAIL", "organize", folder.name)
                        failed = True
                        organize_status = "FAIL"
                    else:
                        _print(stdout, "RUN", "organize", folder.name)
                        organize_status = "RUN"

        videos = _walk_volumes(folder, only_videos)
        counts: dict[Path, int] = {}
        chapter_outcome: dict[Path, tuple[str, str]] = {}
        transcribe_outcome: dict[Path, tuple[str, str]] = {}
        prepare_outcome: dict[Path, tuple[str, str]] = {}

        if "chapters" in selected:
            redo = _forced("chapters", force, force_stage)
            for one in videos:
                try:
                    counts[one] = int(chapter_count_fn(one))
                except Exception as exc:  # noqa: BLE001
                    emit("FAIL", "chapters", _rel(library, one), str(exc))
                    chapter_outcome[one] = ("FAIL", "probe")
            uncombined = set() if force_stage == "chapters" else _uncombined_parents(videos, counts)
            warned: set[Path] = set()
            for one in videos:
                if one not in counts:
                    continue
                label = _rel(library, one)
                parent = one.parent
                if parent in uncombined:
                    if parent not in warned:
                        stdout.write(
                            f"WARN  chapters   {_rel(library, parent)}  "
                            "(uncombined chapter files)\n"
                        )
                        warned.add(parent)
                    emit("SKIP", "chapters", label, "uncombined chapter files")
                    chapter_outcome[one] = ("SKIP", "uncombined chapter files")
                    continue
                if counts[one] > 0:
                    emit("SKIP", "chapters", label, "container chapters")
                    chapter_outcome[one] = ("SKIP", "")
                    continue
                if _chapter_sidecar(one).is_file() and not redo:
                    emit("SKIP", "chapters", label, "sidecar exists")
                    chapter_outcome[one] = ("SKIP", "")
                    continue
                after = ""
                if organize_status == "RUN" and not _in_season_folder(one):
                    after = "after organize"
                if not apply:
                    emit("RUN", "chapters", label, after)
                    chapter_outcome[one] = ("RUN", after)
                    continue
                try:
                    code = detect_fn(one, force=redo, apply=False)
                except Exception as exc:  # noqa: BLE001
                    emit("FAIL", "chapters", label, str(exc))
                    chapter_outcome[one] = ("FAIL", str(exc))
                else:
                    if code:
                        emit("FAIL", "chapters", label)
                        chapter_outcome[one] = ("FAIL", "")
                    else:
                        emit("RUN", "chapters", label)
                        chapter_outcome[one] = ("RUN", "")

        if "transcribe" in selected:
            redo = _forced("transcribe", force, force_stage)
            for one in videos:
                output = _transcript_path(library, corpus, one)
                done = _transcript_done(output)
                label = _rel(library, one)
                if done and not redo:
                    emit("SKIP", "transcribe", label)
                    transcribe_outcome[one] = ("SKIP", "")
                    continue
                if one not in counts:
                    try:
                        counts[one] = int(chapter_count_fn(one))
                    except Exception:  # noqa: BLE001
                        counts[one] = 0
                has_chapters = counts.get(one, 0) > 0 or _chapter_sidecar(one).is_file()
                upstream = chapter_outcome.get(one)
                forced_missing = force_stage == "transcribe"
                upstream_ok = upstream is not None and upstream[0] == "RUN"
                if not (forced_missing or has_chapters or upstream_ok):
                    reason = "chapters failed" if upstream and upstream[0] == "FAIL" else "no chapters"
                    emit("SKIP", "transcribe", label, reason)
                    transcribe_outcome[one] = ("SKIP", reason)
                    continue
                if not apply:
                    reason = "" if has_chapters or forced_missing else "after chapters"
                    emit("RUN", "transcribe", label, reason)
                    transcribe_outcome[one] = ("RUN", reason)
                    continue
                try:
                    code = transcribe_fn(one, output, force=redo)
                except Exception as exc:  # noqa: BLE001
                    emit("FAIL", "transcribe", label, str(exc))
                    transcribe_outcome[one] = ("FAIL", str(exc))
                else:
                    if code:
                        emit("FAIL", "transcribe", label)
                        transcribe_outcome[one] = ("FAIL", "")
                    else:
                        emit("RUN", "transcribe", label)
                        transcribe_outcome[one] = ("RUN", "")

        if "prepare" in selected:
            from .prepare import prepare_done, prepare_eligible

            redo = _forced("prepare", force, force_stage)
            for one in videos:
                output = _transcript_path(library, corpus, one)
                label = _rel(library, one)
                eligible = prepare_eligible(output)
                done = prepare_done(output, llm=llm) if eligible else False
                raw_ready = _transcript_done(output)
                upstream = transcribe_outcome.get(one)
                if done and not redo:
                    emit("SKIP", "prepare", label)
                    prepare_outcome[one] = ("SKIP", "")
                    continue
                if not eligible and not redo and not raw_ready:
                    if not apply and upstream and upstream[0] == "RUN":
                        emit("RUN", "prepare", label, "after transcribe")
                        prepare_outcome[one] = ("RUN", "after transcribe")
                        continue
                    if force_stage == "prepare":
                        pass
                    elif upstream and upstream[0] == "FAIL":
                        emit("SKIP", "prepare", label, "transcribe failed")
                        prepare_outcome[one] = ("SKIP", "transcribe failed")
                        continue
                    elif not output.is_file():
                        emit("SKIP", "prepare", label, "no transcript")
                        prepare_outcome[one] = ("SKIP", "no transcript")
                        continue
                    else:
                        emit("SKIP", "prepare", label)
                        prepare_outcome[one] = ("SKIP", "")
                        continue
                if not apply:
                    reason = "" if raw_ready or redo else "after transcribe"
                    emit("RUN", "prepare", label, reason)
                    prepare_outcome[one] = ("RUN", reason)
                    continue
                try:
                    code = prepare_fn(output, corpus, library)
                except Exception as exc:  # noqa: BLE001
                    emit("FAIL", "prepare", label, str(exc))
                    prepare_outcome[one] = ("FAIL", str(exc))
                else:
                    if code:
                        emit("FAIL", "prepare", label, "model half")
                        prepare_outcome[one] = ("FAIL", "model half")
                    else:
                        emit("RUN", "prepare", label)
                        prepare_outcome[one] = ("RUN", "")

            if do_index and llm:
                for one in videos:
                    output = _transcript_path(library, corpus, one)
                    label = _rel(library, one)
                    if index_path is None:
                        emit(
                            "FAIL",
                            "index",
                            label,
                            "no extracted index",
                            count_fail=apply,
                        )
                        continue
                    concepts = prepare_done(output, llm=True)
                    upstream = prepare_outcome.get(one, ("SKIP", "no transcript"))
                    video_file = _json_video_file(output)
                    upserted = _video_indexed(index_path, video_file) if concepts else False
                    if concepts and upserted and upstream[0] != "RUN":
                        emit("SKIP", "index", label)
                        continue
                    if concepts and (not upserted or upstream[0] == "RUN"):
                        if not apply:
                            emit("RUN", "index", label)
                            continue
                        try:
                            _upsert_volume(output, corpus, index_path)
                        except Exception as exc:  # noqa: BLE001
                            emit("FAIL", "index", label, str(exc))
                        else:
                            emit("RUN", "index", label)
                        continue
                    if upstream[0] == "RUN" and not apply:
                        emit("RUN", "index", label, "after prepare")
                    elif upstream[0] == "FAIL":
                        emit("SKIP", "index", label, "prepare failed")
                    else:
                        emit("SKIP", "index", label, "no concepts")

        if "embed" in selected:
            redo = _forced("embed", force, force_stage)
            for one in videos:
                label = _rel(library, one)
                if not _chapter_sidecar(one).is_file():
                    emit("FAIL", "embed", label, "no sidecar")
                    continue
                if not apply:
                    emit("RUN", "embed", label)
                    continue
                try:
                    code = detect_fn(one, force=redo, apply=True)
                except Exception as exc:  # noqa: BLE001
                    emit("FAIL", "embed", label, str(exc))
                else:
                    if code:
                        emit("FAIL", "embed", label)
                    else:
                        emit("RUN", "embed", label)

    code = 1 if failed else 0
    if apply and _rebuild_transcript_index(corpus, stdout):
        code = 1
    return code


def _rel(library: Path, path: Path) -> str:
    try:
        return str(path.relative_to(library))
    except ValueError:
        return str(path)


def _transcript_path(library: Path, corpus: Path, video: Path) -> Path:
    from . import batch_panoscribe

    return batch_panoscribe.output_path_for(video, library, corpus)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Match, organize, chapters, transcribe, and prepare a library of instructionals. "
            "detect is an alias of the chapters stage. "
            "scan, compare-llm, and run are commands, not stages."
        )
    )
    from .cli_args import add_shared_arguments

    add_shared_arguments(parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    from .cli_args import llm_enabled, note_dry_run_wins, note_ignored, require, writing

    raw = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(raw)
    note_ignored("run", raw)
    note_dry_run_wins(args)
    require(args.library is not None, "--library is required")
    require(args.corpus is not None, "--corpus is required")
    llm = llm_enabled("run", args)
    index_path = args.extracted_index
    if llm and index_path is None:
        try:
            from coach_app.settings import extracted_index_path

            index_path = extracted_index_path()
        except Exception:  # noqa: BLE001
            index_path = None
    return run(
        args.library,
        args.corpus,
        matches=args.matches,
        apply=writing("run", args),
        force=args.force,
        force_stage=args.force_stage,
        embed=args.embed,
        llm=llm,
        video=args.video,
        stages=args.stages,
        urls=args.urls,
        provider=args.provider,
        model=args.model,
        method=args.method,
        extracted_index=index_path,
        do_index=llm,
    )


if __name__ == "__main__":
    sys.exit(main())
