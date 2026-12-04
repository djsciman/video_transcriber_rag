"""Build a unit: open a topic and read the briefing memo over HTTP."""

from __future__ import annotations

from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urljoin
from urllib.request import Request, urlopen

from coach_app.app import CoachApp
from coach_app.briefing import BriefingAdvisor, brief_topic
from coach_app.store import (
    Class,
    CuratedStore,
    Lesson,
    OtherRulesetChoice,
    SetAside,
    Topic,
    Unit,
)
from tests.test_briefing import (
    ConflictingAdvisor,
    _accept,
    _half_guard_fixtures,
    _knee_lever_bullets,
)


class _Tablist(HTMLParser):
    """Tabs inside one tablist, named by its accessible label."""

    def __init__(self, markup: str, label: str) -> None:
        super().__init__()
        self._label = label
        self.tabs: list[dict[str, str]] = []
        self._depth = 0
        self._tab: dict[str, str] | None = None
        self.feed(markup)

    def handle_starttag(self, tag, attrs) -> None:
        attrs = dict(attrs)
        if self._depth == 0 and attrs.get("role") == "tablist":
            if attrs.get("aria-label") == self._label:
                self._depth = 1
            return
        if self._depth:
            self._depth += 1
            if attrs.get("role") == "tab":
                self._tab = {
                    "tag": tag,
                    "href": attrs.get("href", ""),
                    "current": attrs.get("aria-current", ""),
                    "tabindex": attrs.get("tabindex", ""),
                    "label": "",
                }

    def handle_endtag(self, tag) -> None:
        if self._tab is not None and tag == self._tab["tag"]:
            self._tab["label"] = " ".join(self._tab["label"].split())
            self.tabs.append(self._tab)
            self._tab = None
        if self._depth:
            self._depth -= 1

    def handle_data(self, data) -> None:
        if self._tab is not None:
            self._tab["label"] += data

    @property
    def labels(self) -> list[str]:
        return [tab["label"] for tab in self.tabs]

    @property
    def current(self) -> str:
        for tab in self.tabs:
            if tab["current"] == "page":
                return tab["label"]
        return ""


class _Page(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
        self.markup = markup
        self.text_parts: list[str] = []
        self.forms: list[dict[str, object]] = []
        self.fields: list[dict[str, str]] = []
        self.sections: dict[str, str] = {}
        self._current_form: dict[str, object] | None = None
        self._section_id = ""
        self._section_parts: list[str] = []
        self.feed(markup)
        self._flush_section()

    def handle_starttag(self, tag, attrs) -> None:
        attrs = dict(attrs)
        if tag == "form":
            self._current_form = {
                "action": attrs.get("action", ""),
                "method": attrs.get("method", "get").lower(),
                "fields": [],
            }
        elif tag in {"input", "button", "select", "textarea"}:
            field = {
                "tag": tag,
                "name": attrs.get("name", ""),
                "type": attrs.get("type", "submit" if tag == "button" else "text"),
                "value": attrs.get("value", ""),
            }
            self.fields.append(field)
            if self._current_form is not None:
                self._current_form["fields"].append(field)
        elif tag == "section":
            self._flush_section()
            self._section_id = attrs.get("id", "")
            self._section_parts = []

    def handle_endtag(self, tag) -> None:
        if tag == "form" and self._current_form is not None:
            self.forms.append(self._current_form)
            self._current_form = None
        elif tag == "section":
            self._flush_section()

    def handle_data(self, data) -> None:
        if data.strip():
            self.text_parts.append(data.strip())
            if self._section_id:
                self._section_parts.append(data.strip())

    def _flush_section(self) -> None:
        if self._section_id:
            self.sections[self._section_id] = " ".join(self._section_parts)
        self._section_id = ""
        self._section_parts = []

    @property
    def text(self) -> str:
        return " ".join(self.text_parts)


def _get(url: str) -> str:
    with urlopen(url, timeout=5) as response:
        return response.read().decode("utf-8")


def _post(url: str, fields: dict[str, str]) -> str:
    request = Request(
        url,
        data=urlencode(fields).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urlopen(request, timeout=5) as response:
        return response.read().decode("utf-8")


def _phases(markup: str) -> _Tablist:
    return _Tablist(markup, "Build phases")


def test_build_shows_five_phase_tabs_the_coach_can_move_across(tmp_path):
    """Briefing, Finder, Design, Draft, and Print are underline tabs inside Build."""
    with CoachApp(tmp_path) as app:
        markup = _get(app.url.rstrip("/") + "/build")
        finder = _get(app.url.rstrip("/") + "/build?phase=finder")

    phases = _phases(markup)
    assert phases.labels == ["Briefing", "Finder", "Design", "Draft", "Print"]
    assert phases.current == "Briefing"
    assert all(tab["tag"] == "a" and tab["href"] for tab in phases.tabs)
    assert all(tab["tabindex"] != "-1" for tab in phases.tabs)
    assert "ArrowLeft" in markup
    assert "ArrowRight" in markup
    assert "Tab" in markup
    jobs = _Tablist(markup, "Jobs")
    assert jobs.labels == ["Accept", "Curate", "Build a unit"]
    assert "<h2>Build a unit</h2>" in markup
    assert _phases(finder).current == "Finder"
    for tab in phases.tabs:
        query = parse_qs(tab["href"].split("?", 1)[-1])
        assert query["phase"] == [tab["label"].casefold()]


def _open_form(page: _Page) -> dict[str, object]:
    for form in page.forms:
        names = {field["name"] for field in form["fields"]}
        if {"name", "ruleset"} <= names and "video_root" not in names and "remove" not in names:
            return form
    raise AssertionError("Build is missing the open-topic form")


def _editable_named(page: _Page, name: str) -> list[dict[str, str]]:
    return [
        field
        for field in page.fields
        if field["name"] == name and field["type"] not in {"hidden", "submit", "radio"}
    ]


def test_coach_opens_a_topic_from_build_and_reads_the_memo(tmp_path):
    """Opening from Build shows the locked memo, then the topic is in the store."""
    seeded = CuratedStore.open(tmp_path)
    topic, underhook, tight_waist, giles, knee_cut = _half_guard_fixtures(seeded)
    camp = _accept(
        seeded,
        movement="Never camp the tight waist from half guard",
        instructor="Lachlan Giles",
        instructional="Half Guard Anthology Gi",
        video_file="Half Guard Anthology Gi - Volume 1.mp4",
        chapter="Sit up instead of a tight waist",
        cleaned_statement="From half guard never camp a tight waist; sit up and elevate.",
        step_bullets=(
            "inside shoulder sit up to their inside shoulder",
            "hips elevate instead of wrapping a tight waist",
        ),
        speech_start=100.0,
        ruleset="gi",
    )

    with CoachApp(tmp_path) as app:
        form = _open_form(_Page(_get(app.url.rstrip("/") + "/build")))
        opened = _Page(
            _post(
                urljoin(app.url, form["action"]),
                {"name": "half guard", "ruleset": "gi"},
            )
        )
        same = opened.sections.get("same-ruleset", "")
        other = opened.sections.get("other-ruleset-briefing", "")
        assert _phases(opened.markup).current == "Briefing"
        assert _Tablist(opened.markup, "Jobs").labels == [
            "Accept",
            "Curate",
            "Build a unit",
        ]
        app.store._briefing_advisor = ConflictingAdvisor(
            {tight_waist.movement, camp.movement}
        )
        conflicted = _Page(
            _get(
                app.url.rstrip("/")
                + "/build?"
                + urlencode(
                    {"name": "half guard", "ruleset": "gi", "phase": "briefing"}
                )
            )
        )

    assert underhook.movement in same
    assert tight_waist.movement in same
    assert knee_cut.movement not in same
    assert "John Danaher" in same
    assert "Half Guard BJJ Fundamentals - Go Further Faster" in same
    assert underhook.volume in same
    assert "Getting to Underhooks" in same
    for bullet in _knee_lever_bullets():
        assert bullet in same
    assert "@5.26" in opened.markup
    assert giles.movement in other
    assert "may transfer" in other.casefold()
    assert "depends" in other.casefold()
    assert "why" in other.casefold() and "differ" in other.casefold()
    assert "winner" not in other.casefold()
    assert "disagreement" not in opened.sections
    disagreement = conflicted.sections.get("disagreement", "")
    assert tight_waist.movement in disagreement
    assert camp.movement in disagreement
    assert giles.movement not in disagreement
    folded = opened.text.casefold()
    assert "class card" not in folded
    assert "class split" not in folded
    assert _editable_named(opened, "name") == []
    assert _editable_named(opened, "ruleset") == []
    store = CuratedStore.open(tmp_path)
    assert store.topic("half guard", "gi") == topic
    memo = brief_topic(store, "half guard", "gi", BriefingAdvisor())
    assert memo is not None
    assert memo.topic_name == "half guard"
    assert memo.topic_ruleset == "gi"
    assert not hasattr(memo, "classes")
    assert not hasattr(memo, "class_split")
    movements = {citation.movement for citation in memo.same_ruleset_citations}
    assert underhook.movement in movements
    assert knee_cut.movement not in movements
    assert giles in memo.other_ruleset_citations
    assert memo.caveat is not None
    conflict = brief_topic(
        store,
        "half guard",
        "gi",
        ConflictingAdvisor({tight_waist.movement, camp.movement}),
    )
    assert {side.citation.movement for side in conflict.disagreement} == {
        tight_waist.movement,
        camp.movement,
    }


def test_finder_design_draft_and_print_do_not_do_their_jobs_yet(tmp_path):
    """Those phases are tabs only: no browse, graph, pack, or print."""
    seeded = CuratedStore.open(tmp_path)
    topic, underhook, *_rest = _half_guard_fixtures(seeded)

    with CoachApp(tmp_path) as app:
        pages = {}
        for phase in ("finder", "design", "draft", "print"):
            pages[phase] = _Page(
                _get(
                    app.url.rstrip("/")
                    + "/build?"
                    + urlencode(
                        {
                            "name": topic.name,
                            "ruleset": topic.ruleset,
                            "phase": phase,
                        }
                    )
                )
            )

    for phase, page in pages.items():
        assert _phases(page.markup).current == phase.capitalize()
        assert page.sections.get(phase, "missing") == ""
        assert underhook.movement not in page.text
        assert "Knee slice pass" not in page.text
        assert "class card" not in page.text.casefold()
        assert "pack" not in page.text.casefold()
    assert "Print" in _phases(pages["print"].markup).labels
    store = CuratedStore.open(tmp_path)
    assert store.topic(topic.name, topic.ruleset) == topic
    assert store.classes() == ()
    assert store.lessons() == ()


def _topic_units(store: CuratedStore, name: str, ruleset: str) -> tuple[Unit, ...]:
    return tuple(
        unit
        for unit in store.units()
        if unit.topic_name == name and unit.topic_ruleset == ruleset
    )


def _remove_form(page: _Page) -> dict[str, object]:
    for form in page.forms:
        names = {field["name"] for field in form["fields"]}
        if "remove" in names:
            return form
    raise AssertionError("Build is missing the remove control")


def test_build_reopens_a_topic_and_remove_clears_what_belonged_to_it(tmp_path):
    """Same name and ruleset reopen; a blank name does not; remove clears the topic."""
    seeded = CuratedStore.open(tmp_path)
    seeded.put_topic(Topic(name="Knee cut", ruleset="gi", system="Cut to mount."))
    seeded.put_topic(Topic(name="Knee cut", ruleset="no-gi"))
    seeded.put_other_ruleset_choice(
        OtherRulesetChoice(
            topic_name="Knee cut",
            topic_ruleset="gi",
            instructional="Master The Move Arm Drags",
            yes=True,
        )
    )
    seeded.put_set_aside(
        SetAside(
            topic_name="Knee cut",
            topic_ruleset="gi",
            earlier_topic_name="Half guard",
            earlier_topic_ruleset="gi",
        )
    )
    unit = seeded.put_unit(Unit(topic_name="Knee cut", topic_ruleset="gi"))
    class_record = seeded.put_class(Class(purpose="Cut to mount.", unit_id=unit.id))
    seeded.put_lesson(
        Lesson(
            kind="drill",
            target="knee-cut",
            class_id=class_record.id,
            partner_job="Hold.",
        )
    )
    keep_unit = seeded.put_unit(Unit(topic_name="Knee cut", topic_ruleset="no-gi"))

    with CoachApp(tmp_path) as app:
        form = _open_form(_Page(_get(app.url.rstrip("/") + "/build")))
        action = urljoin(app.url, form["action"])
        blank = _Page(_post(action, {"name": "   ", "ruleset": "gi"}))
        reopened = _Page(_post(action, {"name": "Knee cut  ", "ruleset": "gi"}))
        _post(action, {"name": "Knee-cut", "ruleset": "gi"})
        remove = _remove_form(reopened)
        fields = {
            field["name"]: field["value"]
            for field in remove["fields"]
            if field["name"]
        }
        _post(urljoin(app.url, remove["action"]), fields)
        again = _open_form(_Page(_get(app.url.rstrip("/") + "/build")))
        _post(urljoin(app.url, again["action"]), {"name": "Knee cut", "ruleset": "gi"})

    assert "Knee cut" not in blank.text
    assert _open_form(blank)
    assert _editable_named(reopened, "name") == []
    assert _editable_named(reopened, "ruleset") == []
    store = CuratedStore.open(tmp_path)
    assert store.topic("Knee cut", "no-gi") is not None
    assert store.unit(keep_unit.id) == keep_unit
    assert store.topic("Knee-cut", "gi") is not None
    assert store.topic("Knee cut  ", "gi") is None
    reopened_topic = store.topic("Knee cut", "gi")
    assert reopened_topic is not None
    assert reopened_topic.name == "Knee cut"
    assert reopened_topic.ruleset == "gi"
    assert reopened_topic.system == ""
    assert store.other_ruleset_choice(
        "Knee cut", "gi", "Master The Move Arm Drags"
    ) is None
    assert store.set_asides("Knee cut", "gi") == ()
    assert store.unit(unit.id) is None
    assert store.class_record(class_record.id) is None
    gi_units = _topic_units(store, "Knee cut", "gi")
    assert len(gi_units) == 1
    assert gi_units[0].id != unit.id
