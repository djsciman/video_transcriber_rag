"""Print phase inside Build. HTTP prints a two-class unit, then packet records.

Headed browser is unavailable here; urllib is the stand-in.
"""

from __future__ import annotations

from dataclasses import fields
from html.parser import HTMLParser
from urllib.parse import urlencode

from coach_app.app import CoachApp
from coach_app.print_packet import PRINT_CSS, packet
from coach_app.store import Citation, Class, CuratedStore, Lesson, Unit
from coach_app.ui_design import design_session
from coach_app.ui_sheet import current_sheet
from tests.test_build import TIGHT_WAIST_PARAGRAPH
from tests.test_ui_build_briefing import _phases
from tests.test_ui_build_design import _open_topic
from tests.test_ui_build_draft import _draft_url
from tests.test_ui_design import _install_tight_waist, _named
from tests.test_ui_print import _Page as _Printed
from tests.test_ui_print import _print_url
from tests.test_ui_sheet import _Page, _form, _get, _post

_STEP = "inside foot place next to their inside knee"


class _Buttons(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
        self.buttons: list[dict[str, object]] = []
        self._button: dict[str, object] | None = None
        self.feed(markup)

    def handle_starttag(self, tag, attrs) -> None:
        if tag != "button":
            return
        attrs = dict(attrs)
        self._button = {
            "type": attrs.get("type", "submit"),
            "tabindex": attrs.get("tabindex", ""),
            "disabled": "disabled" in attrs,
            "label": "",
        }

    def handle_endtag(self, tag) -> None:
        if tag == "button" and self._button is not None:
            self._button["label"] = " ".join(str(self._button["label"]).split())
            self.buttons.append(self._button)
            self._button = None

    def handle_data(self, data) -> None:
        if self._button is not None:
            self._button["label"] += data


def _print_phase(app: CoachApp) -> str:
    query = urlencode({"name": "Tight waist", "ruleset": "gi", "phase": "print"})
    return app.url.rstrip("/") + "/build?" + query


def _propose(app: CoachApp) -> None:
    _open_topic(app)
    _install_tight_waist(app.store)
    knee = _named(app.store, "Knee lever")
    app.store.put_citation(
        Citation(
            named_move_id=knee.id,
            movement="Knee lever from half guard",
            step_bullets=(_STEP,),
        )
    )
    _post(
        app.url.rstrip("/") + "/build",
        {
            **_form(_Page(_get(_draft_url(app))), "propose-draft")["inputs"],
            "paragraph": TIGHT_WAIST_PARAGRAPH,
        },
    )


def test_print_phase_prints_a_two_class_unit_whole(tmp_path):
    """Print tab yields landscape canvas, then whole portrait class cards."""
    with CoachApp(tmp_path) as app:
        _propose(app)
        markup = _get(_print_phase(app))
        phases = _phases(markup)
        printed = _Printed(markup)
        session = design_session(app.store, "Tight waist", "gi")
        sheet = current_sheet(app.store, "Tight waist", "gi")
        pages = packet(session, sheet, app.store)
        kept = _post(
            app.url.rstrip("/") + "/build",
            {
                "name": "Tight waist",
                "ruleset": "gi",
                "phase": "print",
                "success_watch": "all",
                "paragraph": "Replace the unit paragraph.",
            },
        )
        legacy = _get(_print_url(app))

    assert phases.labels == ["Briefing", "Finder", "Design", "Draft", "Print"]
    assert phases.current == "Print"
    assert "Design" in phases.labels
    assert "Draft" in phases.labels
    assert len(sheet.classes) == 2
    assert [page.kind for page in pages] == ["canvas", "class card", "class card"]
    assert [page.orientation for page in pages] == ["landscape", "portrait", "portrait"]
    assert [page.margin_in for page in pages] == [0.5, 0.5, 0.5]
    assert pages[0].cards == ()
    assert all(page.keep_together for page in pages)
    home, branch = sheet.classes
    assert [card.lesson.id for card in pages[1].cards] == [
        lesson.id for lesson in home.lessons
    ]
    assert [card.lesson.id for card in pages[2].cards] == [
        lesson.id for lesson in branch.lessons
    ]
    assert len(pages[1].cards) == 4
    assert len(pages[2].cards) == 4
    home_names = [card.target for card in pages[1].cards]
    branch_names = [card.target for card in pages[2].cards]
    assert home_names == ["Knee lever", "Knee lever", "Tight waist", "Tight waist"]
    assert "Tight waist trilemma" in branch_names
    assert "Roll-through sweep" in branch_names
    assert "Knee lever" not in branch_names
    assert "Roll-through sweep" not in home_names
    assert TIGHT_WAIST_PARAGRAPH not in repr(pages)
    assert not any(hasattr(page, "success_watch") for page in pages)

    assert [item["kind"] for item in printed.pages] == [page.kind for page in pages]
    assert printed.pages[0]["orientation"] == "landscape"
    assert [item["orientation"] for item in printed.pages[1:]] == ["portrait", "portrait"]
    assert [item["class_index"] for item in printed.pages[1:]] == ["0", "1"]
    assert all(item["attrs"].get("data-margin") == "0.5" for item in printed.pages)
    home_text = printed.pages[1]["text"]
    branch_text = printed.pages[2]["text"]
    assert "Knee lever" in home_text
    assert _STEP in home_text
    assert "Tight waist trilemma" not in home_text
    assert "Roll-through sweep" not in home_text
    assert "Tight waist trilemma" in branch_text
    assert "Roll-through sweep" in branch_text
    assert "Knee lever" not in branch_text
    assert _STEP not in branch_text
    assert TIGHT_WAIST_PARAGRAPH not in markup
    assert "unit paragraph" not in markup.casefold()
    assert "success watch" not in markup.casefold()
    assert "none / some / most / all" not in markup.casefold()
    assert PRINT_CSS in markup
    assert "0.5in" in markup
    assert "avoid" in PRINT_CSS.casefold()

    buttons = _Buttons(markup)
    action = next(button for button in buttons.buttons if button["label"] == "Print duplex packet")
    assert action["type"] == "button"
    assert action["tabindex"] != "-1"
    assert action["disabled"] is False
    assert markup.find(">Print</a>") < markup.find("Print duplex packet")
    assert _phases(kept).current == "Print"
    assert "print-canvas" in legacy

    store = CuratedStore.open(tmp_path)
    units = [
        unit
        for unit in store.units()
        if unit.topic_name == "Tight waist" and unit.topic_ruleset == "gi"
    ]
    assert len(units) == 1
    assert units[0].paragraph == TIGHT_WAIST_PARAGRAPH
    record_fields = {
        field.name
        for record in (Unit, Class, Lesson)
        for field in fields(record)
    }
    assert "success_watch" not in record_fields
    assert b"success_watch" not in (tmp_path / "state").read_bytes()
