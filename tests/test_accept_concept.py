"""Accept a concept from the same queue as a technique. Drive HTTP, then the row and corpus."""

import json
import re
from urllib.parse import urlencode

from coach_app.app import CoachApp
from coach_app.extracted_index import ExtractedIndex
from coach_app.settings import set_extracted_index_path, set_video_root
from tests.test_accept_technique import (
    IDENTIFIER_SHAPE,
    _SittingPage,
    _posted,
)
from tests.test_coach_app_shell import _Page, _get, edit_url
from tests.test_extracted_index import VIDEO_FILE, _stub_embedder, _volume

HOOKS = "Keep both hooks in."
HANDS = "Hands stay in front of the feet."
HOP_NAMES = (
    "named_move",
    "ruleset",
    "move_type",
    "start_occupancy",
    "start_position",
    "end_occupancy",
    "end_position",
)


def _seed(tmp_path):
    payload = {
        "video_file": VIDEO_FILE,
        "chapters": [
            {
                "title": "INTRODUCTION",
                "start": 0.0,
                "concepts": [HOOKS, HANDS],
            }
        ],
    }
    corpus = tmp_path / "volume.json"
    corpus.write_text(json.dumps(payload), encoding="utf-8")
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(_volume(), payload["chapters"][0], corpus_json_path=corpus)
    index.close()
    set_extracted_index_path(location)
    videos = tmp_path / "videos"
    videos.mkdir()
    set_video_root(videos)
    from coach_app.settings import set_transcript_folder

    set_transcript_folder(tmp_path)
    return location, corpus


def _concept_form(markup: str) -> dict[str, object]:
    page = _SittingPage(markup)
    return next(form for form in page.forms if "concept" in form["textareas"])


def _open_concept(base: str, words: str, label: str) -> str:
    queue = _get(base + "/accept?" + urlencode({"words": words}))
    return _get(base + edit_url(queue, label))


def _rows(location):
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    try:
        return [row for row in index.rows() if row.kind == "concept"]
    finally:
        index.close()


def _queue_labels(base: str, words: str) -> list[str]:
    markup = _get(base + "/accept?" + urlencode({"words": words}))
    return re.findall(r'class="queue-pick"[^>]*>([^<]+)', markup)


def test_accept_concept_writes_back_or_leaves_the_corpus_slot(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_APP_SETTINGS_PATH", str(tmp_path / "settings.json"))
    location, corpus = _seed(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        opened = _open_concept(base, "hooks", HOOKS)
        form = _concept_form(opened)
        assert form["method"] == "post"
        assert form["textareas"]["concept"] == HOOKS
        assert "technique_steps" not in form["textareas"]
        for name in HOP_NAMES:
            assert name not in form["inputs"]
        assert 'name="write_back"' not in opened
        assert ">Add technique<" not in opened
        assert ">Add concept<" not in opened
        asked = _posted(base, form, action="save_and_accept")
        assert "Update the corpus JSON file for this chapter?" not in asked
        assert ">Update Corpus<" in asked
        untouched = json.loads(corpus.read_text(encoding="utf-8"))
        assert untouched["chapters"][0]["concepts"][0] == HOOKS
        _posted(base, _concept_form(asked), action="update_corpus")
        written = _rows(location)
        accepted = next(row for row in written if row.concept == HOOKS)
        assert accepted.status == "reviewed"
        assert IDENTIFIER_SHAPE.fullmatch(accepted.unique_identifier)
        for name in HOP_NAMES:
            assert getattr(accepted, name) == ""
        on_disk = json.loads(corpus.read_text(encoding="utf-8"))
        assert on_disk["chapters"][0]["concepts"][0] == {
            "concept": HOOKS,
            "unique_identifier": accepted.unique_identifier,
        }
        assert on_disk["chapters"][0]["concepts"][1] == HANDS

        again = _open_concept(base, "hooks", HOOKS)
        _posted(
            base,
            _concept_form(again),
            action="save_and_accept",
        )
        kept = next(row for row in _rows(location) if row.concept == HOOKS)
        assert kept.unique_identifier == accepted.unique_identifier

        skipped = _open_concept(base, "feet", HANDS)
        _posted(
            base,
            _concept_form(skipped),
            action="save_and_accept",
        )
        both = _rows(location)
        hands = next(row for row in both if row.concept == HANDS)
        assert hands.status == "reviewed"
        assert IDENTIFIER_SHAPE.fullmatch(hands.unique_identifier)
        assert hands.unique_identifier != kept.unique_identifier
        for name in HOP_NAMES:
            assert getattr(hands, name) == ""
        left = json.loads(corpus.read_text(encoding="utf-8"))
        assert left["chapters"][0]["concepts"][1] == HANDS
        assert left["chapters"][0]["concepts"][0]["unique_identifier"] == (
            accepted.unique_identifier
        )
        assert _queue_labels(base, hands.unique_identifier) == []
        assert _queue_labels(base, "feet") == [HANDS]
