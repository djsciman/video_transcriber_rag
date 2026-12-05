"""Draft phase inside Build. HTTP packs a class-card sheet, then the store.

Headed browser is unavailable here; urllib is the stand-in.
"""

from __future__ import annotations

from urllib.parse import urlencode

from coach_app.app import CoachApp
from coach_app.store import Citation, CuratedStore, CustomLesson, Lesson
from tests.test_build import TIGHT_WAIST_PARAGRAPH
from tests.test_ui_build_briefing import _Tablist, _phases
from tests.test_ui_build_design import _design_url, _open_topic, _walk_old_school
from tests.test_ui_design import _install_tight_waist, _named
from tests.test_ui_sheet import _Page, _form, _get, _post


def _draft_url(app: CoachApp, mode: str = "") -> str:
    query = {"name": "Tight waist", "ruleset": "gi", "phase": "draft"}
    if mode:
        query["mode"] = mode
    return app.url.rstrip("/") + "/build?" + urlencode(query)


def test_http_packs_a_draft_and_edits_one_lesson_through_the_store(tmp_path):
    """Pack a hand-built canvas on Draft, edit one class purpose, read the unit back."""
    with CoachApp(tmp_path) as app:
        _open_topic(app)
        draft = _Page(_get(_draft_url(app)))
        phases = _phases(draft.markup)
        assert phases.labels == ["Briefing", "Finder", "Design", "Draft", "Print"]
        assert phases.current == "Draft"
        assert "Custom" not in phases.labels
        assert "History" not in phases.labels
        assert any("view=custom" in href and label == "Custom" for href, label in draft.links)
        assert any("view=history" in href for href, label in draft.links if "history" in label.casefold())
        modes = _Tablist(draft.markup, "Draft modes")
        assert modes.labels == ["Read", "Edit"]
        assert all(tab["tag"] == "a" and tab["href"] for tab in modes.tabs)

        refused = _Page(
            _post(
                app.url.rstrip("/") + "/build",
                dict(_form(draft, "convert-draft")["inputs"]),
            )
        )
        assert "no named moves or systems" in refused.markup.casefold()
        assert app.store.classes() == ()
        assert app.store.lessons() == ()

        old_school = _named(app.store, "Old school sweep")
        app.store.put_citation(
            Citation(
                named_move_id=old_school.id,
                movement="Old school sweep from half guard",
                step_bullets=("sleeve grip", "hip out"),
            )
        )
        _walk_old_school(app)
        packed = _Page(
            _post(
                app.url.rstrip("/") + "/build",
                dict(_form(_Page(_get(_draft_url(app))), "convert-draft")["inputs"]),
            )
        )
        assert "dashed" in packed.markup
        assert not any(form["id"].startswith("remove-") for form in packed.forms)
        tech_at = packed.markup.find('class="tech')
        drill_at = packed.markup.find('class="drill')
        assert 0 <= tech_at < drill_at
        tech_row = packed.markup[tech_at:drill_at]
        drill_row = packed.markup[drill_at : packed.markup.find("</tr>", drill_at)]
        assert "sleeve grip" in tech_row
        assert "hip out" in tech_row
        assert "sleeve grip" not in drill_row
        assert "Coach fills the partner job." in drill_row
        assert "Partner job" in drill_row

        editing = _Page(_get(_draft_url(app, mode="edit")))
        assert _Tablist(editing.markup, "Draft modes").current == "Edit"
        written = _Page(
            _post(
                app.url.rstrip("/") + "/build",
                {
                    **_form(editing, "purpose-0")["inputs"],
                    "purpose": "Win the underhook.",
                },
            )
        )
        assert "Win the underhook." in written.markup

    store = CuratedStore.open(tmp_path)
    units = [
        unit
        for unit in store.units()
        if unit.topic_name == "Tight waist" and unit.topic_ruleset == "gi"
    ]
    assert len(units) == 1
    classes = [record for record in store.classes() if record.unit_id == units[0].id]
    assert len(classes) == 1
    assert classes[0].purpose == "Win the underhook."
    lessons = [
        lesson for lesson in store.lessons() if lesson.class_id == classes[0].id
    ]
    assert [lesson.kind for lesson in lessons] == ["technique", "drill"]
    assert lessons[0].target == lessons[1].target == old_school.id
    assert lessons[1].partner_job == "Coach fills the partner job."
    assert "sleeve grip" in store.citation(lessons[0].citations[0]).step_bullets
    assert all(
        not getattr(lesson, "ran", "") and not getattr(lesson, "checked", "")
        for lesson in lessons
    )

    with CoachApp(tmp_path) as later:
        again = _Page(_get(_draft_url(later, mode="read")))
    assert again.checkboxes
    assert all("checked" not in box for box in again.checkboxes)


def test_propose_fills_the_design_canvas_and_the_first_draft(tmp_path):
    """The unit paragraph proposes the map and a read-only dashed Draft together."""
    with CoachApp(tmp_path) as app:
        _open_topic(app)
        _install_tight_waist(app.store)
        knee = _named(app.store, "Knee lever")
        app.store.put_citation(
            Citation(
                named_move_id=knee.id,
                movement="Knee lever from half guard",
                step_bullets=("inside foot place next to their inside knee",),
            )
        )
        drafted = _Page(
            _post(
                app.url.rstrip("/") + "/build",
                {
                    **_form(_Page(_get(_draft_url(app))), "propose-draft")["inputs"],
                    "paragraph": TIGHT_WAIST_PARAGRAPH,
                },
            )
        )
        design = _Page(_get(_design_url(app)))
        session = app.store.design_session("Tight waist", "gi")

    assert _phases(drafted.markup).current == "Draft"
    assert "dashed" in drafted.markup
    assert not any(form["id"].startswith("remove-") for form in drafted.forms)
    assert "inside foot place next to their inside knee" in drafted.markup
    assert "Coach fills the partner job." in drafted.markup
    assert "Knee lever" in design.sections.get("marks", "")
    named = {
        app.store.enrichment_node(mark.target).name
        for mark in session.marks
        if mark.kind == "named move"
    }
    assert "Knee lever" in named
    assert "Tight waist" in named
    store = CuratedStore.open(tmp_path)
    units = [
        unit
        for unit in store.units()
        if unit.topic_name == "Tight waist" and unit.topic_ruleset == "gi"
    ]
    assert len(units) == 1
    assert units[0].paragraph == TIGHT_WAIST_PARAGRAPH
    assert store.classes()
    assert any(lesson.kind == "drill" and lesson.partner_job for lesson in store.lessons())


def test_edit_adds_sparring_game_and_drill_and_a_custom_pull_copies(tmp_path):
    """Edit adds the three lesson kinds. A Custom pull copies and leaves the saved lesson."""
    with CoachApp(tmp_path) as app:
        _open_topic(app)
        old_school = _named(app.store, "Old school sweep")
        _walk_old_school(app)
        _post(
            app.url.rstrip("/") + "/build",
            dict(_form(_Page(_get(_draft_url(app))), "convert-draft")["inputs"]),
        )
        saved = app.store.put_custom_lesson(
            CustomLesson(
                lesson=Lesson(
                    kind="technique",
                    target=old_school.id,
                    partner_job="Frame the hip.",
                )
            )
        )
        editing = _Page(_get(_draft_url(app, mode="edit")))
        pulled = _Page(
            _post(
                app.url.rstrip("/") + "/build",
                dict(_form(editing, f"add-custom-{saved.id}")["inputs"]),
            )
        )
        sparring = dict(_form(pulled, f"add-map-{old_school.id}")["inputs"])
        sparring["kind"] = "sparring"
        sparring["class_index"] = "new"
        sparring["scenario"] = "Half guard bottom. Both may work."
        with_sparring = _Page(_post(app.url.rstrip("/") + "/build", sparring))
        game = dict(_form(with_sparring, f"add-map-{old_school.id}")["inputs"])
        game["kind"] = "game"
        game["class_index"] = "new"
        game["condition"] = "Point only for the sweep."
        with_game = _Page(_post(app.url.rstrip("/") + "/build", game))
        drill = dict(_form(with_game, f"add-map-{old_school.id}")["inputs"])
        drill["kind"] = "drill"
        drill["class_index"] = "new"
        drill["partner_job"] = "Open harder than the first drill."
        _post(app.url.rstrip("/") + "/build", drill)
        kept = app.store.custom_lesson(saved.id)

    store = CuratedStore.open(tmp_path)
    assert kept.lesson.partner_job == "Frame the hip."
    assert kept.lesson.kind == "technique"
    lessons = store.lessons()
    assert any(
        lesson.kind == "sparring" and lesson.scenario == "Half guard bottom. Both may work."
        for lesson in lessons
    )
    assert any(
        lesson.kind == "game" and lesson.condition == "Point only for the sweep."
        for lesson in lessons
    )
    assert any(
        lesson.kind == "drill" and lesson.partner_job == "Open harder than the first drill."
        for lesson in lessons
    )
    brought = [
        lesson
        for lesson in lessons
        if lesson.kind == "drill" and lesson.partner_job == "Frame the hip."
    ]
    assert brought
    assert any(
        lesson.kind == "technique" and lesson.target == old_school.id and lesson.partner_job == ""
        for lesson in lessons
    )
    assert len(store.classes()) >= 4
