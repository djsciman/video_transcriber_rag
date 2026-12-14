"""Curate an accepted concept onto one named move, catalog systems, or neither.

Drive each catalog home over HTTP, then read decorators through the curated store.
The concept string stays on the extracted index.
"""

from html.parser import HTMLParser
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from coach_app.app import CoachApp
from coach_app.design import DesignMark, DesignSession
from coach_app.extracted_index import ExtractedIndex
from coach_app.placement import citations_for_design_mark, citations_for_lesson
from coach_app.settings import set_extracted_index_path
from coach_app.store import CuratedStore, EnrichmentNode, Lesson
from tests.test_coach_app_shell import _Page, _get, edit_url
from tests.test_extracted_index import _stub_embedder, _volume

IDENTIFIER = "b2c3d4e5-f6a7-4890-bcde-123456789abc"
CONCEPT = "Keep both hooks in while the posture stays high."
HOOK_HIP = "Hook hip sweep"
HOOK_KIMURA = "Hook kimura"
HIP_ID = "hook-hip"
KIMURA_ID = "hook-kimura"
TRAP = "Hook trap"
POSTURE = "Posture chain"
OUTSIDE = "Outside hook"
NOTES = "Use the hooks before the posture breaks."
SYSTEM_NOTES = "Systems only, no named move."
BARE_NOTES = "Leave this off lessons."


def _catalog(tmp_path):
    store = CuratedStore.open(tmp_path)
    hip = store.put_enrichment_node(
        EnrichmentNode(kind="named move", name=HOOK_HIP, id=HIP_ID)
    )
    kimura = store.put_enrichment_node(
        EnrichmentNode(kind="named move", name=HOOK_KIMURA, id=KIMURA_ID)
    )
    trap = store.put_enrichment_node(
        EnrichmentNode(
            kind="system",
            name=TRAP,
            id="hook-trap",
            members=(hip.id, kimura.id),
        )
    )
    posture = store.put_enrichment_node(
        EnrichmentNode(
            kind="system",
            name=POSTURE,
            id="posture-chain",
            members=(hip.id, kimura.id),
        )
    )
    return store, hip, kimura, trap, posture


def _index(tmp_path):
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(
        _volume(),
        {
            "title": "HOOKS",
            "start": 12.0,
            "concepts": [
                {"concept": CONCEPT, "unique_identifier": IDENTIFIER},
            ],
        },
    )
    index.close()
    set_extracted_index_path(location)
    return location


def _concept(location):
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    try:
        return next(row for row in index.rows() if row.kind == "concept")
    finally:
        index.close()


class _FormPage(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
        self.markup = markup
        self.forms: list[dict[str, object]] = []
        self.options: list[tuple[str, str, str]] = []
        self._form: dict[str, object] | None = None
        self._textarea: str | None = None
        self._chunks: list[str] = []
        self._button: dict[str, str] | None = None
        self._select = ""
        self._option: str | None = None
        self._option_chunks: list[str] = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs) -> None:
        attrs = dict(attrs)
        if tag == "form":
            self._form = {
                "action": attrs.get("action", ""),
                "inputs": {},
                "textareas": {},
                "buttons": [],
            }
        elif tag == "input" and self._form is not None:
            name = attrs.get("name")
            if name:
                bucket = self._form["inputs"].setdefault(name, [])
                bucket.append(attrs.get("value", ""))
        elif tag == "textarea" and self._form is not None:
            self._textarea = attrs.get("name", "")
            self._chunks = []
        elif tag == "button" and self._form is not None:
            self._button = {
                "name": attrs.get("name", ""),
                "value": attrs.get("value", ""),
                "label": "",
            }
        elif tag == "select":
            self._select = attrs.get("name", "")
        elif tag == "option" and self._select:
            self._option = attrs.get("value", "")
            self._option_chunks = []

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
        elif tag == "option" and self._option is not None:
            label = " ".join("".join(self._option_chunks).split())
            self.options.append((self._select, self._option, label))
            self._option = None
        elif tag == "select":
            self._select = ""

    def handle_data(self, data) -> None:
        if self._textarea is not None:
            self._chunks.append(data)
        if self._button is not None:
            self._button["label"] += data
        if self._option is not None:
            self._option_chunks.append(data)


def _first(form: dict[str, object], name: str) -> str:
    values = form["inputs"].get(name) or []
    return values[0] if values else ""


def _pairs(form: dict[str, object], **overrides: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for name, values in form["inputs"].items():
        if name in overrides:
            continue
        for value in values:
            pairs.append((name, value))
    for name, value in form["textareas"].items():
        if name not in overrides:
            pairs.append((name, value))
    for name, value in overrides.items():
        pairs.append((name, value))
    return pairs


def _post_form(base: str, form: dict[str, object], **overrides: str) -> str:
    request = Request(
        base + form["action"],
        data=urlencode(_pairs(form, **overrides)).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urlopen(request, timeout=5) as response:
        return response.read().decode("utf-8")


def _post_pairs(base: str, action: str, pairs: list[tuple[str, str]]) -> str:
    request = Request(
        base + action,
        data=urlencode(pairs).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urlopen(request, timeout=5) as response:
        return response.read().decode("utf-8")


def _placement_form(markup: str) -> dict[str, object]:
    return next(
        form
        for form in _FormPage(markup).forms
        if any(button["value"] == "save_placement" for button in form["buttons"])
    )


def _link(markup: str, label: str) -> str:
    return next(href for href, text in _Page(markup).links if text == label)


def _open(base: str) -> str:
    queue = _get(base + "/curate?" + urlencode({"find": "hooks", "show": "concepts"}))
    return _get(base + edit_url(queue, CONCEPT))


def _decorators(citation) -> dict[str, object]:
    return {
        "id": citation.id,
        "unique_identifier": citation.unique_identifier,
        "named_move_id": citation.named_move_id,
        "system_ids": citation.system_ids,
        "coach_notes": citation.coach_notes,
        "movement": citation.movement,
        "step_bullets": citation.step_bullets,
        "cleaned_statement": citation.cleaned_statement,
    }


def test_curate_concept_saves_each_catalog_home(tmp_path):
    location = _index(tmp_path)
    _catalog(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        opened = _open(base)
        assert 'role="dialog"' in opened
        assert "Link one named move, or add a system." in opened
        href = edit_url(
            _get(base + "/curate?" + urlencode({"find": "hooks", "show": "concepts"})),
            CONCEPT,
        )
        searched = _get(base + href + "&named_move_search=Hook+hip")
        chosen = _get(base + _link(searched, HOOK_HIP))
        assert HOOK_HIP in chosen
        named = _post_form(
            base,
            _placement_form(chosen),
            coach_notes=NOTES,
            action="save_placement",
        )
        assert f"Curated {CONCEPT}." in named
        assert f"Linked to {HOOK_HIP}." in named

        again = _get(base + href)
        one = _get(base + _link(again, TRAP))
        assert f"{TRAP} selected" in one
        assert f"{POSTURE} selected" not in one
        both = _get(base + _link(one, POSTURE))
        assert f"{TRAP} selected" in both
        assert f"{POSTURE} selected" in both
        systems = _post_form(
            base,
            _placement_form(both),
            coach_notes=SYSTEM_NOTES,
            action="save_placement",
        )
        assert f"On {TRAP}, {POSTURE}, with no named move." in systems

        bare = _post_form(
            base,
            _placement_form(_get(base + href)),
            coach_notes=BARE_NOTES,
            action="save_placement",
        )
        assert "Off lessons. No named move and no system." in bare

        fresh = _get(base + href)
        assert 'role="dialog"' in fresh
        left = _post_form(
            base,
            next(
                form
                for form in _FormPage(fresh).forms
                if any(button["value"] == "new_system" for button in form["buttons"])
            ),
            action="new_system",
        )
        assert 'role="dialog"' not in left
        assert "New system" in left
        assert CONCEPT in left
        page = _FormPage(left)
        member_ids = {
            value
            for name, value, label in page.options
            if name == "member" and label in {HOOK_HIP, HOOK_KIMURA}
        }
        assert member_ids == {HIP_ID, KIMURA_ID}
        system_form = next(
            form
            for form in page.forms
            if any(button["value"] == "save_system" for button in form["buttons"])
        )
        pairs = [
            pair
            for pair in _pairs(system_form, action="save_system", system_name=OUTSIDE)
            if pair[0] != "member"
        ]
        pairs.append(("member", HIP_ID))
        pairs.append(("member", KIMURA_ID))
        returned = _post_pairs(base, system_form["action"], pairs)
        assert 'role="dialog"' in returned
        assert CONCEPT in returned
        assert f"{OUTSIDE} selected" in returned

        stored = app.store
        written = stored.citations()
        assert len(written) == 3
        by_notes = {item.coach_notes: _decorators(item) for item in written}
        assert by_notes[NOTES]["unique_identifier"] == IDENTIFIER
        assert by_notes[NOTES]["named_move_id"] == HIP_ID
        assert by_notes[NOTES]["system_ids"] == ()
        assert by_notes[NOTES]["movement"] == ""
        assert by_notes[NOTES]["step_bullets"] == ()
        assert by_notes[NOTES]["cleaned_statement"] is None
        assert by_notes[SYSTEM_NOTES]["named_move_id"] == ""
        assert by_notes[SYSTEM_NOTES]["system_ids"] == ("hook-trap", "posture-chain")
        assert by_notes[SYSTEM_NOTES]["unique_identifier"] == IDENTIFIER
        assert by_notes[BARE_NOTES]["named_move_id"] == ""
        assert by_notes[BARE_NOTES]["system_ids"] == ()
        assert len({item["id"] for item in by_notes.values()}) == 3
        outside = next(
            node
            for node in stored.enrichment_nodes()
            if node.kind == "system" and node.name == OUTSIDE
        )
        assert outside.members == (HIP_ID, KIMURA_ID)
        assert f"{OUTSIDE} selected" in returned

        bare_id = by_notes[BARE_NOTES]["id"]
        named_id = by_notes[NOTES]["id"]
        stored.put_design_session(
            DesignSession(
                topic_name="Hooks",
                topic_ruleset="gi",
                marks=(DesignMark(kind="named move", target=HIP_ID, id="mark-1"),),
                selected_id="mark-1",
                next_id=2,
            )
        )
        from coach_app.store import Topic

        stored.put_topic(Topic(name="Hooks", ruleset="gi"))
        picker = _get(
            base
            + "/build?"
            + urlencode({"name": "Hooks", "ruleset": "gi", "phase": "design"})
        )
        assert f'name="citation_id" value="{named_id}"' in picker
        assert f'name="citation_id" value="{bare_id}"' not in picker
        _post_pairs(
            base,
            "/build",
            [
                ("name", "Hooks"),
                ("ruleset", "gi"),
                ("phase", "design"),
                ("action", "citation"),
                ("mark_id", "mark-1"),
                ("citation_id", bare_id),
            ],
        )
        session = stored.design_session("Hooks", "gi")
        assert (HIP_ID, bare_id) not in session.chosen_citations
        assert bare_id not in {item.id for item in citations_for_lesson(stored, HIP_ID)}
        assert bare_id not in {item.id for item in citations_for_design_mark(stored, HIP_ID)}
        assert bare_id not in {
            item.id for item in citations_for_lesson(stored, "hook-trap")
        }

        lesson = stored.put_lesson(
            Lesson(kind="technique", target=HIP_ID, citations=(named_id,))
        )
        sitting = _get(base + href)
        clear_form = next(
            form
            for form in _FormPage(sitting).forms
            if _first(form, "citation_id") == named_id
            and any(button["value"] == "clear_homes" for button in form["buttons"])
        )
        _post_form(base, clear_form, action="clear_homes")
        cleared = stored.citation(named_id)
        assert cleared is not None
        assert cleared.named_move_id == ""
        assert cleared.system_ids == ()
        assert stored.lesson(lesson.id).citations == (named_id,)
        assert len(stored.citations()) == 3
        kept = _concept(location)
        assert kept.concept == CONCEPT
        assert kept.unique_identifier == IDENTIFIER
        assert kept.status == "reviewed"

    reopened = CuratedStore.open(tmp_path)
    restored = {item.coach_notes: _decorators(item) for item in reopened.citations()}
    assert restored[NOTES]["named_move_id"] == ""
    assert restored[NOTES]["system_ids"] == ()
    assert restored[SYSTEM_NOTES]["system_ids"] == ("hook-trap", "posture-chain")
    assert restored[SYSTEM_NOTES]["named_move_id"] == ""
    assert restored[BARE_NOTES]["named_move_id"] == ""
    assert restored[BARE_NOTES]["system_ids"] == ()
    assert reopened.lesson(lesson.id).citations == (named_id,)
    assert _concept(location).concept == CONCEPT
