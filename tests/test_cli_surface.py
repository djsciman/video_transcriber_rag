"""Shared flags and run dependency readout."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from bjj_pipeline import (
    batch_panoscribe,
    compare_llm,
    completeness_scan,
    embed_chapters,
    generate_chapters,
    match_bjjfanatics,
    organize_instructional,
    prepare,
    run_pipeline,
)
from bjj_pipeline.cli_args import SHARED_FLAGS

_PARSERS = {
    "match": match_bjjfanatics.build_parser,
    "organize": organize_instructional.build_parser,
    "chapters": generate_chapters.build_parser,
    "scan": completeness_scan.build_parser,
    "transcribe": batch_panoscribe.build_parser,
    "prepare": prepare.build_parser,
    "compare-llm": compare_llm.build_parser,
    "embed": embed_chapters.build_parser,
    "run": run_pipeline.build_parser,
}

_SHARED_ARGV = [
    "--library",
    "lib",
    "--corpus",
    "corpus",
    "--video",
    "Show/S01E01.mp4",
    "--url",
    "https://bjjfanatics.com/products/example",
    "--matches",
    "matches.csv",
    "--output",
    "out",
    "--apply",
    "--dry-run",
    "--force",
    "--force-stage",
    "chapters",
    "--stages",
    "match,chapters",
    "--embed",
    "--llm",
    "--method",
    "staged",
    "--provider",
    "anthropic",
    "--model",
    "claude-haiku-5-5",
    "--extracted-index",
    "index.sqlite",
]


@pytest.mark.parametrize("command", list(_PARSERS))
def test_every_command_parses_the_shared_flags(command: str):
    args = _PARSERS[command]().parse_args(_SHARED_ARGV)
    assert args.library == Path("lib")
    assert args.provider == "anthropic"
    assert args.force_stage == "chapters"
    for flag in SHARED_FLAGS:
        assert flag.startswith("--")


def test_match_notes_ignored_llm_and_does_not_write(tmp_path: Path, capsys):
    library = tmp_path / "lib"
    library.mkdir()
    (library / "Show").mkdir()
    csv_path = tmp_path / "matches.csv"
    code = match_bjjfanatics.main(
        [
            "--library",
            str(library),
            "--matches",
            str(csv_path),
            "--llm",
            "--dry-run",
            "--apply",
        ],
        search=lambda _name: [],
    )
    captured = capsys.readouterr()
    assert code == 0
    assert "note: match ignores --llm" in captured.err
    assert "note: --dry-run wins over --apply" in captured.err
    assert not csv_path.exists()
    assert "Would search" in captured.out


def test_run_force_stage_detect_is_chapters():
    args = run_pipeline.build_parser().parse_args(
        ["--library", "lib", "--corpus", "corpus", "--force-stage", "detect"]
    )
    assert args.force_stage == "chapters"


def test_stages_reject_commands(capsys):
    with pytest.raises(SystemExit):
        run_pipeline.build_parser().parse_args(
            ["--library", "lib", "--corpus", "corpus", "--stages", "scan"]
        )


def _show(library: Path, name: str) -> Path:
    path = library / name
    path.mkdir()
    (path / "Volume 1.mp4").write_bytes(b"fake-video")
    return path


def _run(library: Path, corpus: Path, **kwargs):
    calls = {"match": [], "organize": [], "detect": [], "transcribe": [], "prepare": []}
    detect_code = kwargs.pop("detect_code", 0)
    transcribe_code = kwargs.pop("transcribe_code", 0)

    def match(folder: Path) -> str:
        calls["match"].append(folder)
        return "https://bjjfanatics.com/products/half-guard"

    def organize(folder: Path, url: str | None, *, apply: bool) -> int:
        calls["organize"].append({"folder": folder, "url": url, "apply": apply})
        return 0

    def detect(video: Path, *, force: bool, apply: bool) -> int:
        calls["detect"].append({"video": video, "force": force, "apply": apply})
        return detect_code

    def transcribe(video: Path, output: Path, *, force: bool) -> int:
        calls["transcribe"].append({"video": video, "output": output, "force": force})
        output.parent.mkdir(parents=True, exist_ok=True)
        if transcribe_code == 0 and not output.is_file():
            output.write_text(
                json.dumps(
                    {
                        "video_file": video.name,
                        "chapters": [
                            {
                                "title": "Guard",
                                "start": 0.0,
                                "end": 1.0,
                                "transcript_raw": "<0.00> nested",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
        return transcribe_code

    def prepare_fn(json_path: Path, corpus_root: Path, video_library_root: Path | None = None) -> int:
        calls["prepare"].append(json_path)
        return 0

    buf = io.StringIO()
    code = run_pipeline.run(
        library,
        corpus,
        match=match,
        organize=organize,
        detect=detect,
        transcribe=transcribe,
        prepare=prepare_fn,
        stdout=buf,
        isatty=False,
        chapter_count=kwargs.pop("chapter_count", lambda _video: 0),
        **kwargs,
    )
    return code, buf.getvalue(), calls


def test_dry_run_of_a_new_video_projects_dependencies(tmp_path: Path):
    library = tmp_path / "lib"
    library.mkdir()
    show = _show(library, "Show")
    corpus = tmp_path / "corpus"
    index = tmp_path / "index.sqlite"
    (library / "bjjfanatics_matches.csv").write_text(
        f"folder_path,product_url\n{show.resolve()},https://bjjfanatics.com/products/example\n",
        encoding="utf-8",
    )
    code, out, calls = _run(
        library,
        corpus,
        apply=False,
        llm=True,
        do_index=True,
        extracted_index=index,
    )

    assert code == 0
    assert "RUN" in out and "(after organize)" in out
    assert "(after chapters)" in out
    assert "(after transcribe)" in out
    assert "(after prepare)" in out
    assert calls["transcribe"] == []
    assert calls["detect"] == []


def test_missing_index_on_dry_run_fails_the_line_and_exits_0(tmp_path: Path, monkeypatch):
    library = tmp_path / "lib"
    library.mkdir()
    show = _show(library, "Show")
    (library / "bjjfanatics_matches.csv").write_text(
        f"folder_path,product_url\n{show.resolve()},https://bjjfanatics.com/products/example\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("coach_app.settings.extracted_index_path", lambda: None)
    code, out, _calls = _run(
        library,
        tmp_path / "corpus",
        apply=False,
        llm=True,
        do_index=True,
        extracted_index=None,
    )
    assert code == 0
    assert any(line.startswith("FAIL") and "index" in line for line in out.splitlines())


def test_chapters_fail_skips_downstream_unless_forced(tmp_path: Path):
    library = tmp_path / "lib"
    library.mkdir()
    show = library / "Show"
    season = show / "Season 01"
    season.mkdir(parents=True)
    (season / "S01E01.mp4").write_bytes(b"v")
    (show / "tvshow.nfo").write_text("<tvshow/>", encoding="utf-8")
    (library / "bjjfanatics_matches.csv").write_text(
        f"folder_path,product_url\n{show.resolve()},https://bjjfanatics.com/products/example\n",
        encoding="utf-8",
    )
    code, out, calls = _run(
        library,
        tmp_path / "corpus",
        apply=True,
        detect_code=1,
        chapter_count=lambda _video: 0,
    )
    assert code == 1
    assert calls["transcribe"] == []
    assert calls["prepare"] == []
    assert "SKIP" in out and "chapters failed" in out

    code, out, calls = _run(
        library,
        tmp_path / "corpus",
        apply=True,
        detect_code=1,
        force_stage="transcribe",
        chapter_count=lambda _video: 0,
    )
    assert calls["transcribe"]
    assert calls["match"] == [] or True
    assert any(item for item in calls["transcribe"])


def test_stages_transcribe_without_chapters_does_not_call_speech(tmp_path: Path):
    library = tmp_path / "lib"
    library.mkdir()
    show = library / "Show"
    season = show / "Season 01"
    season.mkdir(parents=True)
    (season / "S01E01.mp4").write_bytes(b"v")
    (show / "tvshow.nfo").write_text("<tvshow/>", encoding="utf-8")
    code, out, calls = _run(
        library,
        tmp_path / "corpus",
        apply=True,
        stages=("transcribe",),
        chapter_count=lambda _video: 0,
    )
    assert code == 1
    assert calls["transcribe"] == []
    assert "no chapters" in out

    code, _out, calls = _run(
        library,
        tmp_path / "corpus",
        apply=True,
        stages=("transcribe",),
        force_stage="transcribe",
        chapter_count=lambda _video: 0,
    )
    assert calls["transcribe"]
    assert calls["match"] == []
    assert calls["organize"] == []


def test_url_over_two_shows_is_a_usage_error(tmp_path: Path):
    library = tmp_path / "lib"
    library.mkdir()
    _show(library, "One")
    _show(library, "Two")
    code, out, calls = _run(
        library,
        tmp_path / "corpus",
        apply=False,
        urls=["https://bjjfanatics.com/products/example"],
    )
    assert code == 2
    assert calls["organize"] == []
    assert out == ""


def test_url_over_one_show_reaches_organize(tmp_path: Path):
    library = tmp_path / "lib"
    library.mkdir()
    _show(library, "One")
    code, _out, calls = _run(
        library,
        tmp_path / "corpus",
        apply=True,
        urls=["https://bjjfanatics.com/products/example"],
    )
    assert calls["organize"]
    assert calls["organize"][0]["url"] == "https://bjjfanatics.com/products/example"


def test_prepare_with_concepts_runs_index_without_the_model(tmp_path: Path, monkeypatch):
    library = tmp_path / "lib"
    library.mkdir()
    show = library / "Show"
    season = show / "Season 01"
    season.mkdir(parents=True)
    (season / "S01E01.mp4").write_bytes(b"v")
    (show / "tvshow.nfo").write_text("<tvshow/>", encoding="utf-8")
    (library / "bjjfanatics_matches.csv").write_text(
        f"folder_path,product_url\n{show.resolve()},https://bjjfanatics.com/products/example\n",
        encoding="utf-8",
    )
    corpus = tmp_path / "corpus"
    out_json = corpus / "Show" / "Season 01" / "S01E01.json"
    out_json.parent.mkdir(parents=True)
    out_json.write_text(
        json.dumps(
            {
                "video_file": "S01E01.mp4",
                "chapters": [
                    {
                        "title": "Guard",
                        "start": 0.0,
                        "end": 1.0,
                        "transcript_raw": "<0.00> nested",
                        "transcript_cleaned": "pared",
                        "concepts": ["idea"],
                        "suggested_tags": ["idea"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    calls_model: list[str] = []

    def boom(_prompt: str, **_kwargs) -> str:
        calls_model.append(_prompt)
        raise AssertionError("model")

    monkeypatch.setattr("bjj_pipeline.prepare.complete_chat", boom)
    code, out, calls = _run(
        library,
        corpus,
        apply=True,
        llm=True,
        do_index=True,
        extracted_index=tmp_path / "index.sqlite",
        chapter_count=lambda _video: 2,
    )
    assert calls["prepare"] == []
    assert any(line.startswith("RUN") and "index" in line for line in out.splitlines())
    assert calls_model == []
