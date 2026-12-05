"""Create a coach-authored technique on Curate and place it on a named move.

Drive the controls over HTTP, then read the curated store. The technique keeps
its teaching body, has no unique identifier and no citation, and stays out of
the extracted index.
"""

import re
from urllib.parse import urlencode

from coach_app.app import CoachApp
from coach_app.extracted_index import ExtractedIndex
from coach_app.store import CuratedStore
from tests.test_coach_app_shell import _Page, _get
from tests.test_curate_named_move import (
    HIP_BUMP,
    NOTES,
    _Placement,
    _catalog,
    _index,
    _placement_form,
    _post_form,
)
from tests.test_extracted_index import _stub_embedder

NAME = "Coach collar drag"
STEPS = "Clamp the collar.\nDrag them past the near knee."
IDEAS = "Keep the sleeve and stand up."
RULESET = "gi"
START_OCCUPANCY = "bottom"
MOVE_TYPE = "Sweep"
START_POSITION = "Closed guard"
END_OCCUPANCY = "top"
END_POSITION = "Mount"


def _rows(location):
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    try:
        return index.rows()
    finally:
        index.close()


def _extracted_queue(markup: str) -> str:
    return markup.split('<ul class="queue">', 1)[1].split("</ul>", 1)[0]


def _get_form(base: str, form: dict[str, object], **overrides: str) -> str:
    fields = dict(form["inputs"])
    fields.update(form["textareas"])
    fields.update(overrides)
    action = str(form["action"])
    glue = "&" if "?" in action else "?"
    return _get(base + action + glue + urlencode(fields))


def _button_tag(markup: str, label: str) -> str:
    for attrs, text in re.findall(r"<button\b([^>]*)>(.*?)</button>", markup, re.S):
        if " ".join(text.split()) == label:
            return attrs
    raise AssertionError(f"missing button {label}")


def test_coach_creates_and_places_a_technique_outside_the_extracted_index(tmp_path):
    location = _index(tmp_path)
    _catalog(tmp_path)
    before = _rows(location)
    assert len(before) == 1

    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        home = _get(base + "/curate")
        section = home.split('id="curate-queue"', 1)[1].split("</section>", 1)[0]
        queue_at = section.index('<ul class="queue"')
        control_at = section.index(">New technique<")
        assert queue_at < control_at
        tag = _button_tag(home, "New technique")
        assert 'tabindex="-1"' not in tag
        assert "disabled" not in tag
        accept = _get(base + "/accept")
        assert ">New technique<" not in accept

        opener = next(
            form
            for form in _Placement(home).forms
            if any(button["label"] == "New technique" for button in form["buttons"])
        )
        button = next(
            item for item in opener["buttons"] if item["label"] == "New technique"
        )
        query = dict(opener["inputs"])
        query[button["name"]] = button["value"]
        opened = _get(base + opener["action"] + "?" + urlencode(query))
        assert "Save and Accept" not in opened
        for label in (
            "Name",
            "Ruleset",
            "Start occupancy",
            "Type of move",
            "Start position",
            "End occupancy",
            "End position",
            "Main ideas",
            "Steps",
        ):
            assert label in opened
        create = next(
            form
            for form in _Placement(opened).forms
            if any(button["value"] == "save_technique" for button in form["buttons"])
        )
        created = _post_form(
            base,
            create,
            name=NAME,
            ruleset=RULESET,
            start_occupancy=START_OCCUPANCY,
            move_type=MOVE_TYPE,
            start_position=START_POSITION,
            end_occupancy=END_OCCUPANCY,
            end_position=END_POSITION,
            main_ideas=IDEAS,
            steps=STEPS,
            action="save_technique",
        )
        assert NAME not in _extracted_queue(created)
        assert NAME in created.split('class="authored-block"', 1)[1]
        assert f"Curated {NAME}." in created
        assert "No unique identifier." in created
        held = _rows(location)
        assert len(held) == 1
        assert held[0].named_move == before[0].named_move
        assert held[0].technique_steps == before[0].technique_steps
        assert held[0].unique_identifier == before[0].unique_identifier

        draft = CuratedStore.open(tmp_path)
        drafted = [item for item in draft.citations() if item.movement == NAME]
        assert len(drafted) == 1
        assert drafted[0].unique_identifier == ""
        assert drafted[0].named_move_id == ""
        assert drafted[0].instructor is None
        assert drafted[0].volume is None
        assert drafted[0].showings == ()

        href = next(link for link, label in _Page(created).links if label == NAME)
        sitting = _get(base + href)
        assert "Save placement" in sitting
        assert "The catalog stays closed until you search." in sitting
        assert "Save and Accept" not in sitting
        search = next(
            form
            for form in _Placement(sitting).forms
            if "named_move_search" in form["inputs"]
        )
        searched = _get_form(base, search, named_move_search="Hip bump")
        hip_href = next(link for link, label in _Page(searched).links if HIP_BUMP in label)
        chosen = _get(base + hip_href)
        form = _placement_form(chosen)
        hip_id = form["inputs"]["named_move_id"]
        assert hip_id
        placed = _post_form(base, form, coach_notes=NOTES, action="save_placement")
        assert f"Curated {NAME}." in placed
        assert f"Linked to {HIP_BUMP}." in placed
        assert "No unique identifier." in placed
        assert NAME not in _extracted_queue(placed)
        assert STEPS not in placed.split('class="queue-banner"', 1)[1].split("</p>", 1)[0]

    store = CuratedStore.open(tmp_path)
    written = [item for item in store.citations() if item.movement == NAME]
    assert len(written) == 1
    citation = written[0]
    assert citation.id
    assert citation.unique_identifier == ""
    assert citation.named_move_id == hip_id
    assert citation.coach_notes == NOTES
    assert citation.movement == NAME
    assert citation.ruleset == RULESET
    assert citation.start_occupancy == START_OCCUPANCY
    assert citation.move_type == MOVE_TYPE
    assert citation.start_position == START_POSITION
    assert citation.end_occupancy == END_OCCUPANCY
    assert citation.end_position == END_POSITION
    assert citation.main_ideas == IDEAS
    assert citation.steps == STEPS
    assert citation.step_bullets == (
        "Clamp the collar.",
        "Drag them past the near knee.",
    )
    assert citation.instructor is None
    assert citation.instructional is None
    assert citation.volume is None
    assert citation.chapter is None
    assert citation.cleaned_statement is None
    assert citation.showings == ()

    after = _rows(location)
    assert len(after) == 1
    assert after[0].named_move == before[0].named_move
    assert after[0].technique_steps == before[0].technique_steps
    assert after[0].unique_identifier == before[0].unique_identifier
    assert all(row.named_move != NAME for row in after)
