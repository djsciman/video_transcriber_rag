"""Package subcommands and extras."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SUBCOMMANDS = (
    "match",
    "organize",
    "chapters",
    "scan",
    "transcribe",
    "prepare",
    "compare-llm",
    "embed",
    "run",
)


def _module(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "bjj_pipeline", *args],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )


def test_run_help_lists_library_and_corpus():
    proc = _module("run", "--help")
    assert proc.returncode == 0
    assert "--library" in proc.stdout
    assert "--corpus" in proc.stdout
    assert "--video" in proc.stdout


@pytest.mark.parametrize("command", SUBCOMMANDS)
def test_subcommand_help_exits_0(command: str):
    proc = _module(command, "--help")
    assert proc.returncode == 0
    assert proc.stdout


def test_package_help_lists_subcommands():
    proc = _module("--help")
    assert proc.returncode == 0
    assert "py -3 -m bjj_pipeline" in proc.stdout
    for command in SUBCOMMANDS:
        assert command in proc.stdout


def test_legacy_script_paths_are_gone():
    gone = (
        REPO / "generate_chapters.py",
        REPO / "find_color_frames.py",
        REPO / "batch_panoscribe.py",
        REPO / "completeness_scan.py",
        REPO / "metadata_scraper" / "organize_instructional.py",
        REPO / "metadata_scraper" / "match_bjjfanatics.py",
        REPO / "metadata_scraper" / "run_pipeline.py",
        REPO / "metadata_scraper" / "bjj_organizer",
        REPO / "metadata_scraper" / "split_bundles.py",
        REPO / "split_bundles.py",
    )
    for path in gone:
        assert not path.exists()


def test_readme_operator_path_lists_prepare():
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert "`py -3 -m bjj_pipeline prepare`" in text
    assert "Walk transcribed volumes, nest chapter speech; skip finished `transcript_raw`" in text
    assert "`--llm` pares with Grok 4.3" in text
    assert "`--method one-call`" in text
    assert "default staged" in text
    assert "`--force` re-runs" in text
    assert "Default stages are **match, organize, chapters, transcribe, prepare**." in text
    assert "Apply match, organize, chapters, transcribe, and prepare" in text
    assert "`--force-stage match\\|organize\\|chapters\\|transcribe\\|prepare\\|embed`" in text
    assert "| prepare | Every real chapter" in text
    assert "`transcript_cleaned`" in text
    assert "`concepts`" in text
    assert "`suggested_tags`" in text
    assert "`BJJ_LLM_BASE_URL`" in text
    assert "`https://api.x.ai/v1`" in text
    assert "`BJJ_LLM_MODEL`" in text
    assert "`grok-4.3`" in text
    assert "`XAI_API_KEY`" in text
    assert "`OPENAI_API_KEY`" in text
    assert "`ANTHROPIC_API_KEY`" in text
    assert "`BJJ_LLM_PROVIDER`" in text
    assert "`--video`" in text
    assert "`py -3 -m bjj_pipeline compare-llm`" in text
    assert "--methods one-call,staged" in text
    assert "in place" in text
    assert "`segments`" in text


def test_pyproject_declares_organize_transcribe_all_extras():
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    extras = data["project"]["optional-dependencies"]
    organize = " ".join(extras["organize"]).lower()
    transcribe = " ".join(extras["transcribe"]).lower()
    assert "beautifulsoup4" in organize
    assert "lxml" in organize
    assert "pytest" not in organize
    transcribe_need = ("numpy", "opencv", "rapidocr", "panoscribe")
    for name in transcribe_need:
        assert name in transcribe
    assert "all" in extras
    joined_all = " ".join(extras["all"]).lower()
    assert "organize" in joined_all and "transcribe" in joined_all
