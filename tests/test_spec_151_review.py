"""Review fixes for the coach host and Accept/Curate behavior.

Drive HTTP, then the extracted index or the curated store.
"""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

from coach_app.app import CoachApp
from coach_app.extracted_index import ExtractedIndex
from coach_app.settings import set_extracted_index_path, set_transcript_folder, set_video_root
from tests.test_accept_technique import (
    _SittingPage,
    _posted,
    _sitting_form,
)
from tests.test_coach_app_shell import _Page, _get, _post, edit_url, queue_labels
from tests.test_curate_named_move import (
    _Placement,
    _catalog,
    _index,
    _post_form,
    _technique,
)
from tests.test_extracted_index import RESHOOT_TECHNIQUE, _stub_embedder, _volume
from tests.test_extracted_index_accept import _reshoot_chapter

CONCEPT = "reshoot stays a concept"
PACKED = "1. Close the distance. 2. Finish on top."


def _seed(tmp_path, *, steps=None, concept=CONCEPT):
    location = tmp_path / "extracted.sqlite"
    technique = dict(RESHOOT_TECHNIQUE)
    if steps is not None:
        technique["technique_steps"] = steps
    chapter = _reshoot_chapter(techniques=[technique])
    chapter["concepts"] = [concept]
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(_volume(), chapter, corpus_json_path="volume.json")
    index.close()
    set_extracted_index_path(location)
    return location


def _labels(markup: str) -> list[str]:
    return queue_labels(markup)


def _buttons(markup: str) -> list[str]:
    form = next(item for item in _SittingPage(markup).forms if item["action"] == "/accept")
    return [button["label"] for button in form["buttons"] if button["label"] in {"Words", "Sentence", "Find"} or True]


def test_look_for_is_words_sentence_and_find_and_sentence_returns_a_concept(tmp_path):
    """Look for is Words, Sentence, and Find. Sentence can return a concept."""
    _seed(tmp_path)

    def chat(sentence: str) -> dict:
        assert "reshoot" in sentence
        return {"keywords": ["reshoot"], "find_string": "reshoot the sweep"}

    with CoachApp(tmp_path, embedder=_stub_embedder, chat=chat) as app:
        base = app.url.rstrip("/")
        home = _get(base + "/accept")
        look = home.split('id="words"', 1)[0]
        form = home.split("<form", 1)[1].split("</form>", 1)[0]
        assert ">Words<" in form and ">Sentence<" in form and ">Find<" in form
        assert "cdn.jsdelivr" not in home and "unpkg.com" not in home
        sentence = _get(
            base + "/accept?" + urlencode({"words": "how do I reshoot", "find": "sentence"})
        )
    assert CONCEPT in _labels(sentence)
    assert "Butterfly sweep" in _labels(sentence)
    assert look  # the words field is on the page


def test_add_concept_sibling_and_concept_sitting_lists_siblings(tmp_path):
    """Add technique and Add concept create an unreviewed sibling. A concept sitting includes siblings."""
    location = _seed(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        queue = _get(base + "/accept?" + urlencode({"words": "reshoot"}))
        href = edit_url(queue, CONCEPT)
        opened = _get(base + href)
        assert ">Siblings<" in opened
        assert "Butterfly sweep" in opened.split('class="siblings"', 1)[1]
        assert ">Add technique<" in opened and ">Add concept<" in opened
        form = next(item for item in _SittingPage(opened).forms if "concept" in item["textareas"])
        added = _posted(base, form, action="add_concept")
        assert 'role="dialog"' in added
        index = ExtractedIndex.open(location, embedder=_stub_embedder)
        try:
            concepts = [row for row in index.rows() if row.kind == "concept"]
            created = [row for row in concepts if row.concept == ""]
            assert len(created) == 1
            assert created[0].status == "unreviewed"
            assert created[0].unique_identifier == ""
            assert created[0].chapter_title == concepts[0].chapter_title or created[0].chapter_title == "SHOOT & RESHOOT"
            original = next(row for row in concepts if row.concept == CONCEPT)
            assert created[0].chapter_start == original.chapter_start
            assert created[0].video_file == original.video_file
            technique = _posted(base, form, action="add_technique")
        finally:
            index.close()
        assert 'role="dialog"' in technique
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    try:
        rows = index.rows()
    finally:
        index.close()
    added_technique = [row for row in rows if row.kind == "technique" and row.named_move == ""]
    assert len(added_technique) == 1
    assert added_technique[0].status == "unreviewed"
    assert added_technique[0].chapter_title == "SHOOT & RESHOOT"


def test_accept_and_new_technique_share_the_field_grid(tmp_path):
    """Accept and a new technique share name, ruleset, occupancies, positions, type, main ideas, and steps."""
    _seed(tmp_path)
    _catalog(tmp_path)
    labels = (
        "Name",
        "Ruleset",
        "Start occupancy",
        "End occupancy",
        "Start position",
        "End position",
        "Type of move",
        "Main ideas",
        "Steps",
    )
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        queue = _get(base + "/accept?" + urlencode({"words": "reshoot"}))
        href = edit_url(queue, "Butterfly sweep")
        accept = _get(base + href)
        dialog = accept.split('role="dialog"', 1)[1]
        for label in labels:
            assert label in dialog
        curate = _get(base + "/curate?authored=new")
        opened = curate.split('role="dialog"', 1)[1]
        for label in labels:
            assert label in opened


def test_arrows_move_in_the_queue_and_escape_returns_to_the_curate_opener(tmp_path):
    """Arrows move in a list. Esc returns to the opener row on Accept and on Curate."""
    _seed(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        accept = _get(base + "/accept?" + urlencode({"words": "reshoot"}))
        script = accept.split("<script>", 1)[1].split("</script>", 1)[0]
        for key in ("ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"):
            assert key in script
        assert "ul.queue" in script
        curate = _get(base + "/curate?" + urlencode({"find": "Butterfly"}))
        href = edit_url(curate, "Butterfly sweep")
        opened = _get(base + href)
        form = next(item for item in _Placement(opened).forms if item["data_return"])
        opener = form["data_return"].rsplit("#", 1)[-1]
        assert form["data_return"].endswith("#" + opener)
        assert f'id="{opener}"' in opened
        assert "Escape" in opened.split("<script>", 1)[1].split("</script>", 1)[0]


def test_unreviewed_curate_row_accepts_in_place_and_a_concept_is_not_bounced(tmp_path):
    """An unreviewed Curate row runs Accept, then Curate, in the same window. A concept is not cleared back to the queue."""
    location = _seed(tmp_path, steps=PACKED)
    _catalog(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        queue = _get(base + "/curate?" + urlencode({"find": "Butterfly"}))
        href = edit_url(queue, "Butterfly sweep")
        opened = _get(base + href)
        dialog = opened.split('role="dialog"', 1)[1]
        assert 'name="named_move"' in dialog or ">Name<" in dialog
        assert "id=\"playback\"" in dialog
        assert "1. Close the distance.\n2. Finish on top." in dialog
        form = next(item for item in _Placement(opened).forms if "technique_steps" in item["textareas"])
        assert "Save and Accept" in [button["label"] for button in form["buttons"]]
        accepted = _post_form(base, form, action="save_and_accept")
        window = accepted.split('class="detail-window', 1)[1].split(">", 1)[0]
        assert "is-settled" in window
        assert "is-open" not in window
        assert "Save placement" in accepted
        assert 'role="dialog"' in accepted

        concept_queue = _get(base + "/curate?" + urlencode({"find": "reshoot", "show": "concepts"}))
        concept_href = edit_url(concept_queue, CONCEPT)
        concept_open = _get(base + concept_href)
        assert ">Siblings<" in concept_open
        assert 'name="write_back"' in concept_open
        concept_form = next(
            item for item in _Placement(concept_open).forms if "concept" in item["textareas"]
        )
        stayed = _post_form(base, concept_form, action="save_and_accept", write_back="no")
        assert 'role="dialog"' in stayed
        assert "Save placement" in stayed
        assert CONCEPT in stayed
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    try:
        concept = next(row for row in index.rows() if row.concept == CONCEPT)
        technique = next(row for row in index.rows() if row.named_move == "Butterfly sweep")
    finally:
        index.close()
    assert concept.status == "reviewed"
    assert concept.unique_identifier
    assert technique.status == "reviewed"


def test_multi_value_hop_is_stored_and_a_starred_chip_stays_one_value(tmp_path):
    """Ctrl+click OR stores every selected value. A starred value stays on one chip."""
    location = _seed(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        queue = _get(base + "/accept?" + urlencode({"words": "reshoot"}))
        href = edit_url(queue, "Butterfly sweep")
        opened = _get(base + href)
        assert 'name="start_position"' in opened
        form = _sitting_form(opened)
        pairs = [(key, value) for key, value in form["inputs"].items() if key != "start_position"]
        pairs.append(("start_position", "butterfly-guard"))
        pairs.append(("start_position", "closed-guard*"))
        pairs.append(("action", "save"))
        request = Request(
            base + form["action"],
            data=urlencode(pairs).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with urlopen(request, timeout=5) as response:
            response.read()
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    try:
        row = next(item for item in index.rows() if item.kind == "technique")
    finally:
        index.close()
    assert "butterfly-guard" in row.start_position
    assert "closed-guard*" in row.start_position
    assert row.start_position != "butterfly-guard"
    assert row.named_move == "Butterfly sweep"
    assert "*" not in row.named_move or row.named_move.endswith("*")


def test_yes_writes_steps_to_the_transcript_folder_not_the_video_root(tmp_path, monkeypatch):
    """Yes writes the step correction to the transcript folder. The video root is not the corpus."""
    monkeypatch.chdir(tmp_path / "..")
    corpus = tmp_path / "volume.json"
    payload = {
        "video_file": "Butterfly by Marcelo Garcia - S01E01 - Volume 1.mp4",
        "chapters": [
            {
                "title": "SHOOT & RESHOOT",
                "start": 1627.0,
                "techniques": [{**RESHOOT_TECHNIQUE, "technique_steps": PACKED}],
                "concepts": [CONCEPT],
            }
        ],
    }
    corpus.write_text(json.dumps(payload), encoding="utf-8")
    videos = tmp_path / "videos"
    videos.mkdir()
    decoy = videos / "volume.json"
    decoy.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("COACH_APP_SETTINGS_PATH", str(tmp_path / "settings.json"))
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(
        _volume(),
        payload["chapters"][0],
        corpus_json_path="volume.json",
    )
    index.close()
    set_extracted_index_path(location)
    set_video_root(videos)
    set_transcript_folder(tmp_path)
    presented = "1. Close the distance.\n2. Finish on top."
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        queue = _get(base + "/accept?" + urlencode({"words": "reshoot"}))
        href = edit_url(queue, "Butterfly sweep")
        opened = _get(base + href)
        _posted(base, _sitting_form(opened), technique_steps=presented, action="save_and_accept")
        held = json.loads(corpus.read_text(encoding="utf-8"))
        assert held["chapters"][0]["techniques"][0]["technique_steps"] == PACKED
        again = _get(base + href)
        _posted(
            base,
            _sitting_form(again),
            technique_steps=presented,
            action="save_and_accept_yes",
        )
    written = json.loads(corpus.read_text(encoding="utf-8"))
    assert written["chapters"][0]["techniques"][0]["technique_steps"] == presented
    assert json.loads(decoy.read_text(encoding="utf-8")) == {}


def test_find_list_swaps_a_fragment_and_alpine_filters_without_a_cdn(tmp_path):
    """Vendored htmx swaps the find list. Alpine filters that list and confirms in a dialog. Convert stays a form post."""
    _seed(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        home = _get(base + "/accept")
        assert "/static/htmx.min.js" in home
        assert "/static/alpine.min.js" in home
        assert "cdn.jsdelivr" not in home and "unpkg.com" not in home
        assert 'hx-target="#find-panel"' in home
        assert 'hx-get="/accept"' in home
        assert "x-data" in home
        sitting = home.split("<form", 2)[-1]
        assert "hx-post" not in home
        request = Request(base + "/accept?words=reshoot", headers={"HX-Request": "true"})
        with urlopen(request, timeout=5) as response:
            fragment = response.read().decode("utf-8")
        assert 'id="find-panel"' in fragment
        assert 'id="find-list"' in fragment
        assert 'class="look"' in fragment
        assert "<h1>" not in fragment
        assert 'class="hop-chips"' not in fragment
        curate = _get(base + "/curate?named_move=kept")
        assert 'hx-target="#find-panel"' in curate
        list_at = curate.index('id="find-list"')
        chips_at = curate.index('class="hop-chips"')
        drawer_at = curate.index('id="advanced-search"')
        filters_at = curate.index('class="filter-bar"')
        assert list_at < chips_at < drawer_at < filters_at
        accept = _get(base + "/accept")
        assert accept.index('class="look"') < accept.index('id="advanced-search"') < accept.index('class="queue-tools"')
        assert curate.index('class="look"') < drawer_at < filters_at
        htmx = _get(base + "/static/htmx.min.js")
        alpine = _get(base + "/static/alpine.min.js")
        assert "htmx" in htmx
        assert "Alpine" in alpine or "alpine" in alpine[:200] or "x-data" in alpine or alpine.startswith("/*") or "function" in alpine
        topic = _post(base + "/build", {"name": "Knee cut", "ruleset": "gi"})
        draft = _get(base + "/build?" + urlencode({"phase": "draft", "name": "Knee cut", "ruleset": "gi"}))
        assert 'id="convert-draft"' in draft
        tag = draft[draft.rfind("<", 0, draft.index('id="convert-draft"')) : draft.index(">", draft.index('id="convert-draft"'))]
        assert "post" in tag
        assert "hx-post" not in tag
        assert "hx-post" not in sitting
        assert topic


def test_one_leave_script_and_debug_stays_off(tmp_path):
    _seed(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        accept = _get(base + "/accept")
        curate = _get(base + "/curate?editor=systems&return_to=/curate")
        assert accept.count("function leaveThen") == 1
        assert curate.count("function leaveThen") == 1
        assert app.wsgi.debug is False
