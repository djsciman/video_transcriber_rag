"""One color, icon, and avatar for each hop value."""

import re
from pathlib import Path
from urllib.parse import urlencode

from coach_app.app import CoachApp
from coach_app.extracted_index import ExtractedIndex
from coach_app.marks import (
    ICON_CREDIT,
    PAINT_CLASSES,
    TYPE_CLASS,
    choose_person,
    freely_licensed,
    instructor_html,
    instructor_hue_class,
    instructor_initials,
    value_html,
)
from coach_app.settings import set_extracted_index_path, set_queue_columns
from tests.test_coach_app_shell import _get, edit_url
from tests.test_extracted_index import _stub_embedder

_CSS = Path(__file__).resolve().parents[1] / "coach_app" / "shell.css"


def test_ruleset_paints_are_three_column_scoped_classes():
    classes = [_paint(value_html("ruleset", name)) for name in ("gi", "no-gi", "both")]
    assert len(set(classes)) == 3
    assert classes == ["chip-ruleset-gi", "chip-ruleset-no-gi", "chip-ruleset-both"]


def test_each_move_type_has_its_own_paint_and_unknown_does_not():
    paints = []
    for name in (
        "takedown",
        "sweep",
        "pass",
        "escape",
        "submission",
        "transition",
        "back take",
    ):
        paint = _paint(value_html("type", name))
        assert paint in TYPE_CLASS.values()
        paints.append(paint)
    assert len(set(paints)) == 7
    unknown = _paint(value_html("move_type", "guard pull"))
    assert unknown == "chip-type-other"
    assert unknown not in TYPE_CLASS.values()


def test_same_instructor_without_a_photo_repeats_initials_and_hue():
    first = instructor_html("John Danaher")
    second = instructor_html("John Danaher")
    assert instructor_initials("John Danaher") == "JD"
    assert first == second
    assert ">JD<" in first
    hue = instructor_hue_class("John Danaher")
    assert hue in first
    assert hue not in PAINT_CLASSES
    paints = _css_colors(r"\.chip-(?:ruleset|occupancy|type)-[\w-]+")
    avatars = _css_colors(r"\.avatar-h\d")
    assert len(avatars) == 8
    assert len(set(avatars)) == 8
    assert set(avatars).isdisjoint(paints)
    assert _css_color(rf"\.{hue}") not in paints


def test_local_instructor_photo_is_round_and_skips_wikidata(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_APP_SETTINGS_PATH", str(tmp_path / "settings.json"))
    folder = tmp_path / "instructors"
    folder.mkdir()
    (folder / "john-danaher.jpg").write_bytes(b"\xff\xd8\xff\xd9")
    calls = []

    def fetch(name):
        calls.append(name)
        raise AssertionError(name)

    html = value_html("instructor", "John Danaher")
    from coach_app.marks import instructor_mark

    mark = instructor_mark("John Danaher", fetch=fetch)
    assert calls == []
    assert 'class="avatar"' in mark
    assert "/instructor-photo/john-danaher" in mark
    assert "wikidata" not in mark.casefold()
    assert "John Danaher" in html
    css = _CSS.read_text(encoding="utf-8")
    avatar = css.split(".avatar {", 1)[1].split("}", 1)[0]
    assert "20px" in avatar
    assert "50%" in avatar


def test_no_single_free_commons_match_renders_initials_once(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_APP_SETTINGS_PATH", str(tmp_path / "settings.json"))
    monkeypatch.setenv("COACH_APP_WIKIDATA", "1")
    calls = []

    def fetch(name):
        calls.append(name)
        return None

    from coach_app.marks import instructor_html as render

    first = render("Ada Lovelace", fetch=fetch)
    second = render("Ada Lovelace", fetch=fetch)
    assert calls == ["Ada Lovelace"]
    assert ">AL<" in first
    assert "<img" not in first
    assert first == second
    people = {
        "Q1": _person("Ada Lovelace"),
        "Q2": _person("Ada Lovelace"),
    }
    assert choose_person(people, "ada lovelace") is None
    assert freely_licensed("CC BY-NC 4.0") is False
    assert freely_licensed("CC BY-SA 4.0") is True


def test_occupancy_paints_keep_neutral_off_the_ruleset_both_class():
    top = _paint(value_html("start_occupancy", "top"))
    bottom = _paint(value_html("end_occupancy", "bottom"))
    neutral = _paint(value_html("start_occupancy", "neutral"))
    starred = _paint(value_html("end_occupancy", "bottom*"))
    assert {top, bottom, neutral} == {
        "chip-occupancy-top",
        "chip-occupancy-bottom",
        "chip-occupancy-neutral",
    }
    assert starred == "chip-occupancy-bottom"
    assert "bottom*" in value_html("end_occupancy", "bottom*")
    assert neutral != "chip-ruleset-both"
    other = _paint(value_html("start_occupancy", "side control"))
    assert other == "chip-occupancy-other"
    assert other not in {"chip-occupancy-top", "chip-type-sweep", "chip-ruleset-gi"}


def test_guard_and_turtle_icons_follow_the_value():
    butterfly = value_html("start_position", "Butterfly guard")
    closed = value_html("start_position", "closed-guard")
    turtle = value_html("end_position", "Turtle")
    unknown = value_html("start_position", "not a real position")
    assert 'data-icon="guard"' in butterfly
    assert 'data-icon="guard"' in closed
    assert "Butterfly guard" in butterfly
    assert "closed-guard" in closed
    assert 'data-icon="turtle"' in turtle
    assert "Turtle" in turtle
    assert "data-icon" not in unknown
    assert "<svg" not in unknown
    assert unknown == "not a real position"


def test_queue_chips_hop_buttons_sitting_and_settings_share_marks(tmp_path):
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(
        {
            "video_file": "guards.mp4",
            "instructor": "John Danaher",
            "instructional": "Guards",
        },
        {
            "title": "GUARDS",
            "start": 1.0,
            "techniques": [
                {
                    "named_move": "Butterfly sweep",
                    "ruleset": "gi",
                    "move_type": "sweep",
                    "start_occupancy": "bottom",
                    "end_occupancy": "bottom*",
                    "start_position": "Butterfly guard",
                    "end_position": "Closed guard",
                    "technique_steps": "Mark this sweep.",
                },
                {
                    "named_move": "Turtle escape",
                    "ruleset": "no-gi",
                    "move_type": "escape",
                    "start_occupancy": "neutral",
                    "start_position": "Turtle",
                    "end_position": "Standing",
                    "technique_steps": "Mark this escape.",
                },
            ],
        },
    )
    index.close()
    set_extracted_index_path(location)
    set_queue_columns(
        [
            "ruleset",
            "type",
            "instructor",
            "start_occupancy",
            "end_occupancy",
            "start_position",
            "end_position",
            "name",
        ]
    )
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        page = _get(base + "/accept?" + urlencode({"words": "Mark", "ruleset": "gi"}))
        assert "chip-ruleset-gi" in page
        assert ICON_CREDIT in page
        hopped = _get(
            base
            + "/accept?"
            + urlencode({"words": "Mark", "hop": "move_type", "advanced": "1"})
        )
        assert 'name="move_type" value="sweep"' in hopped or "value=\"sweep\"" in hopped
        sweep = hopped.split('value="sweep"', 1)[1].split("</button>", 1)[0]
        assert "chip-type-sweep" in sweep
        positions = _get(
            base
            + "/accept?"
            + urlencode({"words": "Mark", "hop": "start_position"})
        )
        assert 'data-icon="guard"' in positions
        assert 'data-icon="turtle"' in positions
        assert positions.count('data-icon="guard"') >= 2
        opened = _get(base + edit_url(page, "Butterfly sweep"))
        select = re.search(
            r'<select[^>]*id="attr-ruleset"[^>]*>',
            opened,
        )
        assert select is not None
        assert "multiple" not in select.group(0)
        menu = opened.split('id="attr-ruleset"', 1)[0]
        face = menu.split('data-mark-face', 1)[1]
        assert "chip-ruleset-gi" in face
        assert "chip-ruleset-no-gi" in face
        assert "chip-ruleset-both" in face
        turtle = _get(base + edit_url(positions, "Turtle escape"))
        assert 'data-icon="turtle"' in turtle
        assert 'id="attr-start_position"' in turtle


def _paint(html: str) -> str:
    match = re.search(r"chip-(?:ruleset|occupancy|type)-[a-z0-9-]+", html)
    assert match is not None
    return match.group(0)


def _css_colors(selector: str) -> set[str]:
    css = _CSS.read_text(encoding="utf-8")
    return {
        color.casefold()
        for color in re.findall(selector + r"\s*\{[^}]*background:\s*(#[0-9a-fA-F]{3,8})", css)
    }


def _css_color(selector: str) -> str:
    colors = _css_colors(selector)
    assert len(colors) == 1
    return next(iter(colors))


def _person(label: str) -> dict:
    return {
        "labels": {"en": {"value": label}},
        "claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q5"}}}}]},
    }
