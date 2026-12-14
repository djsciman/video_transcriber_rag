"""Place a concept from Curate. The old placement pass is not a screen.

Headed browser is unavailable in this environment; urllib is the stand-in.
"""

from __future__ import annotations

import inspect
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.request import urlopen

from coach_app.app import CoachApp
from coach_app.placement import citations_for_design_mark, citations_for_lesson
from tests.test_coach_app_shell import edit_url
from tests.test_curate_concept import (
    BARE_NOTES,
    CONCEPT,
    HIP_ID,
    HOOK_HIP,
    NOTES,
    _catalog,
    _index,
    _link,
    _open,
    _placement_form,
    _post_form,
)
from tests.test_extracted_index import _stub_embedder


class _Page(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._current_href = ""
        self._link_text: list[str] = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs) -> None:
        attrs = dict(attrs)
        if tag == "a":
            self._current_href = attrs.get("href", "")
            self._link_text = []

    def handle_endtag(self, tag) -> None:
        if tag == "a":
            self.links.append((self._current_href, "".join(self._link_text).strip()))
            self._current_href = ""
            self._link_text = []

    def handle_data(self, data) -> None:
        if self._current_href:
            self._link_text.append(data)


def _get(url: str) -> str:
    with urlopen(url, timeout=5) as response:
        return response.read().decode("utf-8")


def test_concept_places_from_curate_and_the_pass_is_gone(tmp_path):
    _index(tmp_path)
    _catalog(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        home = _Page(_get(app.url))
        try:
            _get(base + "/place")
        except HTTPError as error:
            status = error.code
        else:
            status = 200
        opened = _open(base)
        queue = _get(base + "/curate?find=hooks&show=concepts")
        href = edit_url(queue, CONCEPT)
        searched = _get(base + href + "&named_move_search=Hook+hip")
        chosen = _get(base + _link(searched, HOOK_HIP))
        _post_form(
            base,
            _placement_form(chosen),
            coach_notes=NOTES,
            action="save_placement",
        )
        bare = _post_form(
            base,
            _placement_form(_get(base + href)),
            coach_notes=BARE_NOTES,
            action="save_placement",
        )
        assert "Off lessons" in bare

    assert status == 404
    assert any(href == "/curate" and label == "Curate" for href, label in home.links)
    assert all(href.split("?", 1)[0] != "/place" for href, _label in home.links)
    assert "PROTOTYPE" not in opened
    store = app.store
    by_notes = {item.coach_notes: item for item in store.citations()}
    placed = by_notes[NOTES]
    loose = by_notes[BARE_NOTES]
    assert placed.named_move_id == HIP_ID
    assert loose.named_move_id == ""
    assert citations_for_lesson(store, HIP_ID) == (placed,)
    assert citations_for_design_mark(store, HIP_ID) == (placed,)
    assert loose not in citations_for_lesson(store, HIP_ID)
    assert loose not in citations_for_design_mark(store, HIP_ID)


def test_placement_screen_does_not_import_prototype_html():
    import coach_app.ui_placement as ui_placement

    source = inspect.getsource(ui_placement)
    folded = source.casefold()
    assert "prototypes" not in folded
    assert "sample-analysis-topic8" not in folded
    assert "enrichment-categories-topic26" not in folded
    assert "<html" not in folded
    assert "propose_placement_pass" in source
    assert "apply_placement_decisions" in source
    assert "write_coach_authored_citation" in source
    assert "PlacementAdvisor" in source
    assert "PlacementDecision" in source
