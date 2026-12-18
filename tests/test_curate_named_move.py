"""Curate an approved technique onto a named move.

Drive the placement over HTTP, then read the pointer and decorators through
the curated store. The teaching body stays on the extracted index.
"""

import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlencode

from coach_app.app import CoachApp
from coach_app.extracted_index import ExtractedIndex
from coach_app.settings import set_extracted_index_path
from coach_app.store import CuratedStore, EnrichmentNode
from tests.test_coach_app_shell import _Page, _get, _post, edit_url
from tests.test_extracted_index import _stub_embedder, _volume

IDENTIFIER = "a1b2c3d4-e5f6-4789-abcd-0123456789ab"
STEPS = "Trap the posting arm and finish."
NOTES = "Keep the elbow through the bump."
SECOND_NOTES = "Second place for the same row."
TRIANGLE = "Triangle from closed guard"
HIP_BUMP = "Hip bump sweep"
ELBOW = "Keep the far elbow glued"
VIDEO = "Butterfly by Marcelo Garcia - S01E01 - Volume 1.mp4"


def _catalog(tmp_path):
    store = CuratedStore.open(tmp_path)
    keep = {HIP_BUMP, "Kimura from closed guard", "Butterfly sweep", TRIANGLE}
    for node in store.enrichment_nodes():
        if node.kind == "named move" and node.name not in keep:
            store.delete_enrichment_node(node.id)
    store.put_enrichment_node(
        EnrichmentNode(
            kind="named move",
            name=TRIANGLE,
            id="triangle-from-closed-guard",
            start_occupancy="bottom",
            start_id="closed-guard",
            type_of_move="submission",
            end_id="triangle",
        )
    )
    return store


def _index(tmp_path, *, reviewed=True, concept=False):
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    technique = {
        "named_move": ELBOW,
        "ruleset": "gi",
        "move_type": "",
        "start_occupancy": "",
        "start_position": "",
        "end_occupancy": "",
        "end_position": "",
        "technique_steps": STEPS,
        "main_ideas": "",
    }
    if reviewed:
        technique["unique_identifier"] = IDENTIFIER
    chapter = {
        "title": "ELBOW GLUE",
        "start": 12.0,
        "techniques": [technique],
    }
    if concept:
        chapter["concepts"] = ["A high posture has no home yet."]
    index.ingest_chapter(_volume(), chapter)
    index.close()
    set_extracted_index_path(location)
    return location


def _technique(location):
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    try:
        return next(row for row in index.rows() if row.kind == "technique")
    finally:
        index.close()


class _Placement(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
        self.markup = markup
        self.forms: list[dict[str, object]] = []
        self._form: dict[str, object] | None = None
        self._textarea: str | None = None
        self._chunks: list[str] = []
        self._button: dict[str, str] | None = None
        self.feed(markup)

    def handle_starttag(self, tag, attrs) -> None:
        attrs = dict(attrs)
        if tag == "form":
            self._form = {
                "action": attrs.get("action", ""),
                "method": attrs.get("method", "get").lower(),
                "data_return": attrs.get("data-return", ""),
                "inputs": {},
                "textareas": {},
                "buttons": [],
            }
        elif tag == "input" and self._form is not None:
            name = attrs.get("name")
            if name and name not in self._form["inputs"]:
                self._form["inputs"][name] = attrs.get("value", "")
        elif tag == "textarea" and self._form is not None:
            self._textarea = attrs.get("name", "")
            self._chunks = []
        elif tag == "button" and self._form is not None:
            self._button = {
                "name": attrs.get("name", ""),
                "value": attrs.get("value", ""),
                "leave": "data-leave" in attrs,
                "label": "",
            }

    def handle_endtag(self, tag) -> None:
        if tag == "textarea" and self._form is not None and self._textarea:
            self._form["textareas"][self._textarea] = "".join(self._chunks)
            self._textarea = None
        elif tag == "button" and self._form is not None and self._button is not None:
            self._button["label"] = " ".join(self._button["label"].split())
            self._form["buttons"].append(self._button)
            self._button = None
        elif tag == "form" and self._form is not None:
            self.forms.append(self._form)
            self._form = None

    def handle_data(self, data) -> None:
        if self._textarea is not None:
            self._chunks.append(data)
        if self._button is not None:
            self._button["label"] += data


def _matches(markup: str) -> list[tuple[str, str]]:
    found = re.findall(
        r'<a class="named-move-match" href="([^"]+)">(.*?)</a>',
        markup,
        re.S,
    )
    return [(unescape(href), label) for href, label in found]


def _post_form(base: str, form: dict[str, object], **overrides: str) -> str:
    fields = dict(form["inputs"])
    fields.update(form["textareas"])
    fields.update(overrides)
    return _post(base + form["action"], fields)


def _placement_form(markup: str) -> dict[str, object]:
    return next(
        form
        for form in _Placement(markup).forms
        if any(button["value"] == "save_placement" for button in form["buttons"])
    )


def test_save_placement_stores_pointer_and_decorators(tmp_path):
    location = _index(tmp_path)
    _catalog(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        home = _get(base + "/curate")
        assert "<h2 class=\"find-title\">Find</h2>" in home or 'class="find-title">Find</h2>' in home
        queue = _get(base + "/curate?" + urlencode({"find": "elbow"}))
        assert 'id="queue-edit"' in queue
        assert 'class="edit-selected"' in queue
        assert 'class="queue-pick"' in queue
        href = edit_url(queue, ELBOW)
        opened = _get(base + href)
        matches = _matches(opened)
        assert len(matches) <= 3
        assert len(matches) >= 1
        assert any(TRIANGLE in label and "31%" in label for _href, label in matches)
        assert all("Hip bump" not in label for _href, label in matches)
        assert "The catalog stays closed until you search." in opened
        assert HIP_BUMP not in opened
        window = opened.split('class="detail-window', 1)[1].split(">", 1)[0]
        assert "is-open" in window
        queue_at = opened.index('id="curate-queue"')
        queue_tag = opened[opened.rfind("<", 0, queue_at) : opened.index(">", queue_at)]
        assert "inert" in queue_tag
        assert "sheet-behind" in queue_tag
        style = opened.split("</style>", 1)[0]
        assert "opacity: 0.38" in style
        assert "animation-duration: 220ms" in style
        searched = _get(base + href + "&named_move_search=Hip+bump")
        hip_href = next(
            link for link, label in _Page(searched).links if HIP_BUMP in label
        )
        chosen = _get(base + hip_href)
        assert HIP_BUMP in chosen
        form = _placement_form(chosen)
        hip_id = form["inputs"]["named_move_id"]
        assert hip_id
        saved = _post_form(base, form, coach_notes=NOTES, action="save_placement")
        banner_at = saved.index('class="queue-banner"')
        rows_at = saved.index('class="queue"')
        assert banner_at < rows_at
        assert f"Curated {ELBOW}." in saved
        assert f"Linked to {HIP_BUMP}." in saved
        assert 'role="status"' in saved
        assert "4000" in saved
        assert STEPS not in saved.split('class="queue-banner"', 1)[1].split("</p>", 1)[0]

    store = CuratedStore.open(tmp_path)
    written = store.citations()
    assert len(written) == 1
    citation = written[0]
    assert citation.id
    assert citation.unique_identifier == IDENTIFIER
    assert citation.named_move_id == hip_id
    assert citation.coach_notes == NOTES
    assert citation.movement == ""
    assert citation.step_bullets == ()
    assert citation.cleaned_statement is None
    assert citation.showings == ()
    assert STEPS not in (citation.cleaned_statement or "")
    kept = _technique(location)
    assert kept.technique_steps == STEPS
    assert kept.status == "reviewed"
    assert kept.unique_identifier == IDENTIFIER

    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        again = _get(base + href)
        triangle = next(link for link, label in _matches(again) if TRIANGLE in label)
        picked = _get(base + triangle)
        second = _post_form(
            base,
            _placement_form(picked),
            coach_notes=SECOND_NOTES,
            action="save_placement",
        )
        assert f"Linked to {TRIANGLE}." in second
        both = CuratedStore.open(tmp_path)
        assert len(both.citations()) == 2
        assert {item.id for item in both.citations()} != {citation.id}
        assert {item.coach_notes for item in both.citations()} == {NOTES, SECOND_NOTES}
        assert {item.unique_identifier for item in both.citations()} == {IDENTIFIER}
        remove = _Placement(second).forms
        remove_form = next(
            form
            for form in remove
            if any(button["value"] == "remove" for button in form["buttons"])
        )
        _post_form(base, remove_form, action="remove")

    store = CuratedStore.open(tmp_path)
    remaining = store.citations()
    assert len(remaining) == 1
    assert remaining[0].unique_identifier == IDENTIFIER
    assert remaining[0].step_bullets == ()
    kept = _technique(location)
    assert kept.technique_steps == STEPS
    assert kept.status == "reviewed"
    assert kept.unique_identifier == IDENTIFIER


def test_filters_show_status_and_a_chosen_hop_stays_on_the_row(tmp_path):
    location = _index(tmp_path, concept=True)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        home = _get(base + "/curate")
        assert 'class="find-title">Find</h2>' in home
        assert ">All<" in home and ">Techniques<" in home and ">Concepts<" in home
        assert ">Unreviewed<" in home
        details = home.split('id="advanced-search"', 1)[0]
        details_tag = home[home.rfind("<", 0, home.index('id="advanced-search"')) : home.index('id="advanced-search"') + 1]
        assert details_tag.startswith("<details")
        assert " open" not in details_tag
        assert 'class="hop-acc"' in home
        drawer_body = home.split('id="advanced-search"', 1)[1].split("</details>", 1)[0]
        hops = re.findall(
            r'name="hop" value="([^"]+)"',
            drawer_body.split("</nav>", 1)[0],
        )
        assert hops == [
            "named_move",
            "ruleset",
            "start_occupancy",
            "end_occupancy",
            "start_position",
            "end_position",
            "move_type",
            "instructor",
            "volume",
        ]
        assert "Name" in drawer_body
        assert "Type of move" in drawer_body
        assert "Instructor" in drawer_body
        assert ">Volume <" in drawer_body or "Volume <span" in drawer_body
        assert 'name="hop"' in drawer_body
        assert "<select" not in drawer_body
        look_at = home.index('class="look"')
        drawer_at = home.index('id="advanced-search"')
        filters_at = home.index('class="filter-bar"')
        assert look_at < drawer_at < filters_at
        techniques = _get(base + "/curate?" + urlencode({"show": "techniques"}))
        assert ELBOW in techniques
        assert "A high posture has no home yet." not in techniques
        concepts = _get(base + "/curate?" + urlencode({"show": "concepts"}))
        assert "A high posture has no home yet." in concepts
        concept_queue = concepts.split('class="queue-table"', 1)[1].split("</table>", 1)[0]
        assert ELBOW not in concept_queue
        unreviewed = _get(base + "/curate?" + urlencode({"status": "unreviewed"}))
        unreviewed_queue = unreviewed.split('class="queue-table"', 1)[1].split("</table>", 1)[0]
        assert ELBOW not in unreviewed_queue
        filtered = _get(
            base + "/curate?" + urlencode({"named_move": ELBOW, "show": "all"})
        )
        chips = filtered.split('class="hop-chips"', 1)[1].split("</div>", 1)[0]
        assert "Name" in chips
        assert ELBOW in chips
        assert filtered.index('class="hop-chips"') < filtered.index('id="advanced-search"')
        href = edit_url(filtered, ELBOW)
        opened = _get(base + href)
        form = next(
            item
            for item in _Placement(opened).forms
            if any(button["value"] == "back" for button in item["buttons"])
        )
        returned = _post_form(base, form, action="back")
        chips = returned.split('class="hop-chips"', 1)[1].split("</div>", 1)[0]
        assert ELBOW in chips
        assert 'role="dialog"' not in returned
    assert _technique(location).status == "reviewed"


def test_unreviewed_row_accepts_then_places_without_a_second_slide(tmp_path):
    location = _index(tmp_path, reviewed=False)
    _catalog(tmp_path)
    corrected = "1. Glue the far elbow, then bump."
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        queue = _get(base + "/curate?" + urlencode({"find": "elbow"}))
        href = edit_url(queue, ELBOW)
        opened = _get(base + href)
        assert "is-open" in opened.split('class="detail-window', 1)[1].split(">", 1)[0]
        sitting = _Placement(opened)
        form = next(item for item in sitting.forms if "technique_steps" in item["textareas"])
        labels = [button["label"] for button in form["buttons"]]
        assert labels[0] == "Back"
        assert "Save" in labels
        assert "Save and Accept" in labels
        assert "Save placement" not in labels
        saved = _post_form(base, form, technique_steps=corrected, action="save")
        assert 'role="dialog"' in saved
        assert _Placement(saved).forms
        held = _technique(location)
        assert held.status == "unreviewed"
        assert held.technique_steps == corrected
        assert CuratedStore.open(tmp_path).citations() == ()
        accepted = _post_form(
            base,
            next(
                item
                for item in _Placement(saved).forms
                if "technique_steps" in item["textareas"]
            ),
            technique_steps=corrected,
            action="save_and_accept",
        )
        window = accepted.split('class="detail-window', 1)[1].split(">", 1)[0]
        assert "is-settled" in window
        assert "is-open" not in window
        assert "Update the corpus JSON file for this chapter?" not in accepted
        assert TRIANGLE in accepted
        assert "31%" in accepted
        place = _placement_form(accepted)
        assert not any(button["label"] == "Save and Accept" for button in place["buttons"])
        script = accepted.split("<script>", 1)[1].split("</script>", 1)[0]
        assert "Escape" in script
        assert "prefers-reduced-motion" in script
        backed = _post_form(base, place, action="back")
        assert 'role="dialog"' not in backed
        assert CuratedStore.open(tmp_path).citations() == ()
        reviewed = _technique(location)
        assert reviewed.status == "reviewed"
        assert reviewed.technique_steps == corrected
        assert reviewed.unique_identifier
        reopened = _get(base + href)
        held_open = _post_form(
            base,
            _placement_form(reopened),
            coach_notes="not stored",
            action="save",
        )
        assert 'role="dialog"' in held_open
        assert CuratedStore.open(tmp_path).citations() == ()
        placed = _post_form(
            base,
            _placement_form(held_open),
            coach_notes=NOTES,
            action="save_placement",
        )
        assert f"Curated {ELBOW}." in placed
    store = CuratedStore.open(tmp_path)
    assert len(store.citations()) == 1
    assert store.citations()[0].coach_notes == NOTES
    assert store.citations()[0].step_bullets == ()
    assert _technique(location).technique_steps == corrected
