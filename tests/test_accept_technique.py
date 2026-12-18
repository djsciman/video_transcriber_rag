"""Accept one technique from Look for Words. Drive HTTP, then the extracted index."""

import json
import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urlparse

from coach_app.app import CoachApp
from coach_app.extracted_index import ExtractedIndex
from coach_app.settings import set_extracted_index_path, set_video_root
from tests.test_coach_app_shell import (
    _Chrome,
    _Page,
    _get,
    _post,
    edit_url,
    queue_label,
    queue_labels,
)
from tests.test_extracted_index import (
    PROCESS_TECHNIQUE,
    RESHOOT_TECHNIQUE,
    _process_chapter,
    _stub_embedder,
    _volume,
)
from tests.test_extracted_index_accept import _reshoot_chapter

CONCEPT_ABOUT_RESHOOT = "reshoot stays a concept"
CORRECTED_STEPS = "1. Close the distance and keep the elbow in."
SECOND_STEPS = "1. Finish on top and hold."
IDENTIFIER_SHAPE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)


def _seed_index(tmp_path):
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _reshoot_chapter())
    knee = {
        "title": "KNEE SLICE",
        "start": 10.0,
        "techniques": [{**PROCESS_TECHNIQUE, "named_move": "Knee slice"}],
        "concepts": [CONCEPT_ABOUT_RESHOOT],
    }
    index.ingest_chapter(_volume(), knee)
    index.close()
    set_extracted_index_path(location)
    return location


def test_look_for_words_shows_the_matching_technique_and_concept(tmp_path):
    _seed_index(tmp_path)
    with CoachApp(tmp_path) as app:
        home_markup = _get(app.url.rstrip("/") + "/accept")
        home = _Page(home_markup)
        assert 'class="hop-drawer" open' not in home_markup
        assert "not the video root or transcript folder" in home.text.lower()
        form = next(item for item in home.forms if "words" in item["inputs"])
        assert form["method"] == "get"
        assert form["action"] == "/accept"
        markup = _get(
            app.url.rstrip("/") + "/accept?" + urlencode({"words": "reshoot"})
        )
        opened = _get(app.url.rstrip("/") + edit_url(markup, "Butterfly sweep"))
        kind_page = _Page(markup)
        kind_links = {
            label: href
            for href, label in kind_page.links
            if label in {"All", "Techniques", "Concepts"}
        }
        assert set(kind_links) == {"All", "Techniques", "Concepts"}
        for href in kind_links.values():
            assert "hop=" not in href
        hopped_markup = _get(
            app.url.rstrip("/")
            + "/accept?"
            + urlencode({"words": "reshoot", "hop": "ruleset"})
        )
        assert 'class="hop-drawer" open' in hopped_markup
        hopped_links = {
            label: href
            for href, label in _Page(hopped_markup).links
            if label in {"All", "Techniques", "Concepts"}
        }
        for href in hopped_links.values():
            assert "hop=" not in href
            followed = _get(app.url.rstrip("/") + href)
            assert 'class="hop-drawer" open' not in followed
        techniques = _get(app.url.rstrip("/") + kind_links["Techniques"])
        assert 'class="hop-drawer" open' not in techniques
        assert "unsaved changes" in opened
    page = _Page(markup)
    labels = queue_labels(markup)
    assert labels == [
        CONCEPT_ABOUT_RESHOOT,
        "Butterfly sweep",
    ]
    assert 'class="edit-selected"' in markup
    assert 'id="queue-edit"' in markup
    assert not any(
        "video_file=" in href and href.startswith("/accept?")
        for href, label in page.links
        if label in {CONCEPT_ABOUT_RESHOOT, "Butterfly sweep"}
    )
    query = parse_qs(urlparse(edit_url(markup, "Butterfly sweep")).query)
    assert query["words"] == ["reshoot"]
    assert "pick" in query
    assert 'role="dialog"' in opened
    assert "Knee slice" not in page.text
    assert "<h2>Accept</h2>" in markup
    assert 'class="find-well"' in markup
    assert 'class="look"' in markup
    assert 'class="hop-slot"' in markup
    assert 'class="hop-acc"' in markup
    assert 'value="instructor"' in markup
    assert 'value="volume"' in markup
    assert "Queue" in page.text
    assert 'class="hop-drawer" open' not in markup
    assert 'id="advanced-search"' in markup
    look_at = markup.index('class="look"')
    drawer_at = markup.index('id="advanced-search"')
    tools_at = markup.index('class="queue-tools"')
    assert look_at < drawer_at < tools_at
    assert markup.index('class="hop-slot"') < drawer_at


class _Fields(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
        self.dialogs = 0
        self.textareas: dict[str, str] = {}
        self._textarea_name = ""
        self._textarea_chunks: list[str] = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs) -> None:
        attrs = dict(attrs)
        if tag == "textarea":
            self._textarea_name = attrs.get("name", "")
            self._textarea_chunks = []
        if attrs.get("role") == "dialog":
            self.dialogs += 1

    def handle_endtag(self, tag) -> None:
        if tag == "textarea" and self._textarea_name:
            self.textareas[self._textarea_name] = "".join(self._textarea_chunks)
            self._textarea_name = ""

    def handle_data(self, data) -> None:
        if self._textarea_name:
            self._textarea_chunks.append(data)


def test_one_click_opens_one_sitting_over_the_dimmed_queue(tmp_path):
    _seed_index(tmp_path)
    with CoachApp(tmp_path) as app:
        queue = _get(app.url.rstrip("/") + "/accept?" + urlencode({"words": "reshoot"}))
        href = edit_url(queue, "Butterfly sweep")
        markup = _get(app.url.rstrip("/") + href)
    sitting = _Fields(markup)
    assert sitting.dialogs == 1
    assert sitting.textareas["technique_steps"] == RESHOOT_TECHNIQUE["technique_steps"]
    assert PROCESS_TECHNIQUE["technique_steps"] not in sitting.textareas.values()
    queue_at = markup.index('id="accept-queue"')
    queue_tag = markup[markup.rfind("<", 0, queue_at) : markup.index(">", queue_at)]
    assert "inert" in queue_tag
    assert "sheet-behind" in queue_tag
    header = markup.split("</header>", 1)[0]
    assert "inert" not in header
    assert "Settings" in header
    assert 'role="tab"' in header
    style = markup.split("</style>", 1)[0]
    assert "opacity: 0.38" in style
    assert style.count("animation-duration: 220ms") >= 2
    reduced = style.split("prefers-reduced-motion: reduce", 1)[1]
    assert "animation: none" in reduced
    assert "transform: none" in reduced
    assert 'id="accept-queue"' in markup
    assert "Butterfly sweep" in markup


class _SittingPage(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
        self.markup = markup
        self.forms: list[dict[str, object]] = []
        self._form: dict[str, object] | None = None
        self._textarea: str | None = None
        self._textarea_chunks: list[str] = []
        self._button: dict[str, str] | None = None
        self._select: str | None = None
        self._option_value = ""
        self._option_selected = False
        self._select_values: list[str] = []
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
            if name:
                self._form["inputs"][name] = attrs.get("value", "")
        elif tag == "textarea" and self._form is not None:
            self._textarea = attrs.get("name", "")
            self._textarea_chunks = []
        elif tag == "button" and self._form is not None:
            self._button = {
                "name": attrs.get("name", ""),
                "value": attrs.get("value", ""),
                "tabindex": attrs.get("tabindex", ""),
                "label": "",
            }
        elif tag == "select" and self._form is not None:
            self._select = attrs.get("name", "")
            self._select_values = []
        elif tag == "option" and self._form is not None and self._select:
            self._option_value = attrs.get("value", "")
            self._option_selected = "selected" in attrs

    def handle_endtag(self, tag) -> None:
        if tag == "textarea" and self._form is not None and self._textarea:
            self._form["textareas"][self._textarea] = "".join(self._textarea_chunks)
            self._textarea = None
        elif tag == "option" and self._form is not None and self._select:
            if self._option_selected:
                self._select_values.append(self._option_value)
            self._option_value = ""
            self._option_selected = False
        elif tag == "select" and self._form is not None and self._select:
            self._form["inputs"][self._select] = (
                self._select_values[0] if self._select_values else ""
            )
            self._select = None
        elif tag == "button" and self._form is not None and self._button is not None:
            self._button["label"] = " ".join(self._button["label"].split())
            self._form["buttons"].append(self._button)
            self._button = None
        elif tag == "form" and self._form is not None:
            self.forms.append(self._form)
            self._form = None

    def handle_data(self, data) -> None:
        if self._textarea is not None:
            self._textarea_chunks.append(data)
        if self._button is not None:
            self._button["label"] += data


def _technique(location):
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    try:
        hits = index.keyword_search("reshoot", kind="techniques")
        assert len(hits) == 1
        return hits[0]
    finally:
        index.close()


def _sitting_form(markup: str) -> dict[str, object]:
    page = _SittingPage(markup)
    return next(form for form in page.forms if "technique_steps" in form["textareas"])


def _posted(base: str, form: dict[str, object], **overrides: str) -> str:
    fields = dict(form["inputs"])
    fields.update(form["textareas"])
    fields.update(overrides)
    return _post(base + form["action"], fields)


def test_back_drops_edits_and_save_and_accept_mints_one_identifier(tmp_path):
    location = _seed_index(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        queue = _get(base + "/accept?" + urlencode({"words": "reshoot"}))
        href = edit_url(queue, "Butterfly sweep")
        opener = re.search(
            r'id="(opener-[^"]+)"[^>]*>Butterfly sweep<', queue
        ).group(1)
        opened = _get(base + href)
        form = _sitting_form(opened)
        assert form["method"] == "post"
        labels = [button["label"] for button in form["buttons"]]
        assert labels[0] == "Back"
        assert "Save" in labels
        assert "Save and Accept" in labels
        for button in form["buttons"]:
            if button["label"] in {"Save", "Save and Accept"}:
                assert button["tabindex"] != "-1"
        steps_at = opened.index('name="technique_steps"')
        assert opened.index(">Back<") < steps_at
        assert steps_at < opened.index(">Save<") < opened.index(">Save and Accept<")
        assert form["data_return"].endswith("#" + opener)
        script = opened.split("<script>", 1)[1].split("</script>", 1)[0]
        assert "Escape" in script
        assert "data-return" in script
        assert "is-leaving" in script
        assert "220" in script
        assert "prefers-reduced-motion" in script
        assert "/curate" not in script
        returned = _posted(base, form, technique_steps=CORRECTED_STEPS, action="back")
        assert 'role="dialog"' not in returned
        assert f'id="{opener}"' in returned
        backed = _technique(location)
        assert backed.technique_steps == RESHOOT_TECHNIQUE["technique_steps"]
        assert backed.status == "unreviewed"
        assert backed.unique_identifier == ""

        reopened = _get(base + href)
        saved = _posted(
            base,
            _sitting_form(reopened),
            technique_steps=CORRECTED_STEPS,
            action="save",
        )
        assert 'role="dialog"' in saved
        assert _Fields(saved).textareas["technique_steps"] == CORRECTED_STEPS
        held = _technique(location)
        assert held.technique_steps == CORRECTED_STEPS
        assert held.status == "unreviewed"
        assert held.unique_identifier == ""
        accepted = _posted(
            base,
            _sitting_form(saved),
            technique_steps=CORRECTED_STEPS,
            action="save_and_accept",
        )
        assert 'role="dialog"' not in accepted
        hint = re.search(r'<p class="next-step">(.*?)</p>', accepted, re.S)
        assert hint is not None
        assert "Curate" in hint.group(1)
        assert "<a" not in hint.group(1)
        tabs = _Chrome(accepted).tabs
        assert tabs[0]["label"] == "Accept"
        assert tabs[0]["current"] == "page"
        assert tabs[1]["current"] != "page"
        minted = _technique(location)
        assert minted.status == "reviewed"
        assert minted.technique_steps == CORRECTED_STEPS
        assert IDENTIFIER_SHAPE.fullmatch(minted.unique_identifier)

        again = _get(base + edit_url(accepted, "Butterfly sweep"))
        _posted(
            base,
            _sitting_form(again),
            technique_steps=SECOND_STEPS,
            action="save_and_accept",
        )
        kept = _technique(location)
        assert kept.status == "reviewed"
        assert kept.technique_steps == SECOND_STEPS
        assert kept.unique_identifier == minted.unique_identifier


PACKED_STEPS = (
    "Close the distance and keep the elbow in. Scoop and finish on top."
)
PRESENTED_STEPS = (
    "1. Close the distance and keep the elbow in.\n"
    "2. Scoop and finish on top."
)
OTHER_VIDEO = "Enter The System - S01E01 - Volume 1.mp4"


def _packed_index(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_APP_SETTINGS_PATH", str(tmp_path / "settings.json"))
    monkeypatch.chdir(tmp_path)
    packed = {**RESHOOT_TECHNIQUE, "technique_steps": PACKED_STEPS}
    payload = {
        "video_file": "Butterfly by Marcelo Garcia - S01E01 - Volume 1.mp4",
        "instructor": "Marcelo Garcia",
        "instructional": "Butterfly by Marcelo Garcia",
        "chapters": [
            {
                "title": "SHOOT & RESHOOT",
                "start": 1627.0,
                "end": 1897.0,
                "techniques": [packed],
                "concepts": [CONCEPT_ABOUT_RESHOOT],
            }
        ],
    }
    (tmp_path / "volume.json").write_text(json.dumps(payload), encoding="utf-8")
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(
        {
            "video_file": payload["video_file"],
            "instructor": "Marcelo Garcia",
            "instructional": "Butterfly by Marcelo Garcia",
        },
        payload["chapters"][0],
        corpus_json_path="volume.json",
    )
    index.ingest_chapter(
        {
            "video_file": payload["video_file"],
            "instructor": "Marcelo Garcia",
            "instructional": "Butterfly by Marcelo Garcia",
        },
        {
            "title": "KNEE SLICE",
            "start": 10.0,
            "techniques": [{**PROCESS_TECHNIQUE, "named_move": "Knee slice"}],
        },
    )
    index.ingest_chapter(
        {
            "video_file": OTHER_VIDEO,
            "instructor": "John Danaher",
            "instructional": "Enter The System",
        },
        {
            "title": "SHOOT & RESHOOT",
            "start": 1627.0,
            "techniques": [{**PROCESS_TECHNIQUE, "named_move": "Other sweep"}],
        },
    )
    index.close()
    set_extracted_index_path(location)
    return location


def _sibling_labels(markup: str) -> list[str]:
    class _List(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.labels: list[str] = []
            self._on = False
            self._chunks: list[str] = []

        def handle_starttag(self, tag, attrs) -> None:
            if tag == "ul" and dict(attrs).get("class") == "siblings":
                self._on = True

        def handle_endtag(self, tag) -> None:
            if tag == "ul" and self._on:
                self._on = False
            if tag == "li" and self._on:
                self.labels.append(" ".join("".join(self._chunks).split()))
                self._chunks = []

        def handle_data(self, data) -> None:
            if self._on:
                self._chunks.append(data)

    parser = _List()
    parser.feed(markup)
    return parser.labels


def test_add_technique_sibling_and_accept_stores_presented_steps(tmp_path, monkeypatch):
    location = _packed_index(tmp_path, monkeypatch)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        queue = _get(base + "/accept?" + urlencode({"words": "reshoot"}))
        href = edit_url(queue, "Butterfly sweep")
        opened = _get(base + href)
        form = _sitting_form(opened)
        assert form["textareas"]["technique_steps"] == PRESENTED_STEPS
        labels = _sibling_labels(opened)
        assert CONCEPT_ABOUT_RESHOOT in labels
        assert "Knee slice" not in labels
        assert "Other sweep" not in labels
        added_page = _posted(base, form, action="add_technique")
        assert 'role="dialog"' in added_page
        assert _Fields(added_page).textareas["technique_steps"] == ""

        index = ExtractedIndex.open(location, embedder=_stub_embedder)
        try:
            original = index.keyword_search("reshoot", kind="techniques")[0]
            siblings = index.siblings(original)
        finally:
            index.close()
        created = [row for row in siblings if row.kind == "technique"]
        assert len(created) == 1
        assert created[0].status == "unreviewed"
        assert created[0].unique_identifier == ""
        assert created[0].named_move == ""
        assert created[0].instructional == original.instructional
        assert created[0].video_file == original.video_file
        assert created[0].chapter_title == original.chapter_title
        assert created[0].chapter_start == original.chapter_start
        assert any(row.kind == "concept" and row.concept == CONCEPT_ABOUT_RESHOOT for row in siblings)

        reopened = _get(base + href)
        held = _posted(
            base,
            _sitting_form(reopened),
            technique_steps=PRESENTED_STEPS,
            action="save_and_accept",
        )
        assert 'role="dialog"' not in held
        corpus = json.loads((tmp_path / "volume.json").read_text(encoding="utf-8"))
        assert corpus["chapters"][0]["techniques"][0]["technique_steps"] == PACKED_STEPS
        index = ExtractedIndex.open(location, embedder=_stub_embedder)
        try:
            stored = index.keyword_search("reshoot", kind="techniques")[0]
            assert stored.technique_steps == PRESENTED_STEPS
            assert stored.status == "reviewed"
            yes_page = _get(base + edit_url(held, "Butterfly sweep"))
            _posted(
                base,
                _sitting_form(yes_page),
                technique_steps=PRESENTED_STEPS,
                action="save_and_accept_yes",
            )
            stored = index.keyword_search("reshoot", kind="techniques")[0]
        finally:
            index.close()
        written = json.loads((tmp_path / "volume.json").read_text(encoding="utf-8"))
        assert written["chapters"][0]["techniques"][0]["technique_steps"] == PRESENTED_STEPS
        assert stored.technique_steps == PRESENTED_STEPS


def test_numbered_packed_steps_gain_line_breaks(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_APP_SETTINGS_PATH", str(tmp_path / "settings.json"))
    packed = {
        **RESHOOT_TECHNIQUE,
        "technique_steps": "1. Close the distance. 2. Finish on top.",
    }
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _reshoot_chapter(techniques=[packed]))
    index.close()
    set_extracted_index_path(location)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        opened = _open_reshoot(app.url.rstrip("/"))
    assert _sitting_form(opened)["textareas"]["technique_steps"] == (
        "1. Close the distance.\n2. Finish on top."
    )


def _option_values(markup: str, name: str) -> list[tuple[str, str]]:
    match = re.search(
        rf'<select[^>]*name="{re.escape(name)}"[^>]*>(.*?)</select>',
        markup,
        re.S,
    )
    assert match is not None
    return re.findall(r'<option value="([^"]*)"([^>]*)>', match.group(1))


def _hop_index(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_APP_SETTINGS_PATH", str(tmp_path / "settings.json"))
    starred = {**RESHOOT_TECHNIQUE, "named_move": "Butterfly sweep*"}
    closed = {
        **PROCESS_TECHNIQUE,
        "named_move": "Hip bump sweep",
        "start_position": "closed-guard",
        "end_position": "mount",
    }
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _reshoot_chapter(techniques=[starred]))
    index.ingest_chapter(_volume(), _process_chapter())
    index.ingest_chapter(
        _volume(),
        {
            "title": "HIP BUMP",
            "start": 40.0,
            "techniques": [closed],
        },
    )
    index.close()
    set_extracted_index_path(location)
    return location


def _open_reshoot(base: str, **params: str) -> str:
    queue = _get(base + "/accept?" + urlencode({"words": "reshoot"}))
    href = edit_url(queue, queue_label(queue, "Butterfly sweep"))
    query = parse_qs(urlparse(href).query)
    pairs = [(key, value) for key, values in query.items() for value in values]
    pairs.extend(params.items())
    return _get(base + "/accept?" + urlencode(pairs))


def test_attribute_fields_include_instructor_and_instructional_name(
    tmp_path, monkeypatch
):
    location = _hop_index(tmp_path, monkeypatch)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        opened = _open_reshoot(base)
        dialog = opened.split('role="dialog"', 1)[1]
        form = _sitting_form(opened)
        for name in (
            "named_move",
            "ruleset",
            "start_occupancy",
            "start_position",
            "end_occupancy",
            "end_position",
            "move_type",
            "instructor",
            "instructional",
        ):
            assert f'name="{name}"' in dialog
            assert name in form["inputs"]
        assert "Instructional name" in dialog
        assert "Instructor" in dialog
        assert form["inputs"]["named_move"].startswith("Butterfly sweep")
        _posted(
            base,
            form,
            instructor="New Instructor",
            instructional="New Instructional",
            named_move="Hip bump sweep",
            action="save",
        )
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    try:
        edited = index.keyword_search("reshoot", kind="techniques")[0]
    finally:
        index.close()
    assert edited.named_move == "Hip bump sweep"
    assert edited.instructor == "New Instructor"
    assert edited.instructional == "New Instructional"
    assert edited.status == "unreviewed"


def _open_with(base: str, extra: list[tuple[str, str]]) -> str:
    queue = _get(base + "/accept?" + urlencode({"words": "reshoot"}))
    href = edit_url(queue, queue_label(queue, "Butterfly sweep"))
    identity = parse_qs(urlparse(href).query)
    pairs = [(key, value) for key, values in identity.items() for value in values]
    return _get(base + "/accept?" + urlencode(pairs + extra))


def test_playback_starts_at_first_showing_and_keeps_a_missing_file(tmp_path, monkeypatch):
    _packed_index(tmp_path, monkeypatch)
    videos = tmp_path / "videos"
    videos.mkdir()
    set_video_root(videos)
    video_name = "Butterfly by Marcelo Garcia - S01E01 - Volume 1.mp4"
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        missing = _open_reshoot(base)
        note = re.search(r'<p class="playback-note">(.*?)</p>', missing).group(1)
        assert "1637.22" in note
        assert "1627" not in note
        assert video_name in note
        assert 'id="sitting-title">Butterfly sweep</h2>' in missing
        assert "<video" not in missing
        assert "wide" not in missing.split('class="detail-window', 1)[1].split(">", 1)[0]
        (videos / video_name).write_bytes(b"video-bytes")
        ready = _open_reshoot(base)
        tag = re.search(r'<video id="playback"[^>]*>', ready).group(0)
        assert 'class="sitting-player"' in tag
        assert 'data-start="1637.22"' in tag
        assert "/media?" in tag
        assert "wide" in ready.split('class="detail-window', 1)[1].split(">", 1)[0]
        ready_note = re.search(r'<p class="playback-note">(.*?)</p>', ready).group(1)
        assert "1637.22" in ready_note
        assert video_name in ready_note
        assert 'id="sitting-title">Butterfly sweep</h2>' in ready
        src = unescape(re.search(r'src="([^"]+)"', tag).group(1))
        media = _get(base + src)
        assert media == "video-bytes"


def test_tab_reaches_the_open_hop_field_add_technique_and_playback(tmp_path, monkeypatch):
    _packed_index(tmp_path, monkeypatch)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        opened = _open_reshoot(base)
    dialog = opened.split('role="dialog"', 1)[1]
    name_at = dialog.index('id="attr-instructional"')
    add_at = dialog.index(">Add technique<")
    play_at = dialog.index(">Playback<")
    assert name_at < add_at < play_at
    name_tag = dialog[dialog.rfind("<", 0, name_at) : dialog.index(">", name_at)]
    add_tag = dialog[dialog.rfind("<", 0, add_at) : add_at]
    play_tag = dialog[dialog.rfind("<", 0, play_at) : play_at]
    assert "tabindex" not in name_tag
    assert "tabindex" not in add_tag
    assert "tabindex" not in play_tag
    assert 'name="instructor"' in dialog
    assert 'name="instructional"' in dialog


def test_edit_applies_the_same_save_to_every_selected_row(tmp_path):
    _seed_index(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        queue = _get(base + "/accept?" + urlencode({"words": "distance"}))
        assert "ctrlKey" in queue
        assert "edit-selected" in queue
        labels = queue_labels(queue)
        assert "Butterfly sweep" in labels
        assert "Knee slice" in labels
        href = edit_url(queue, "Butterfly sweep", "Knee slice")
        opened = _get(base + href)
        assert 'id="sitting-title">Edit 2 items</h2>' in opened
        assert 'class="sitting-player"' not in opened
        assert " wide" not in opened.split('class="detail-window', 1)[1].split(">", 1)[0]
        form = _sitting_form(opened)
        picks = [
            unescape(value)
            for value in re.findall(
                r'name="pick" value="([^"]*)"',
                opened.split('class="sitting"', 1)[1].split("</form>", 1)[0],
            )
        ]
        assert len(picks) == 2
        fields = dict(form["inputs"])
        fields.update(form["textareas"])
        fields["technique_steps"] = CORRECTED_STEPS
        fields["action"] = "save"
        fields["pick"] = picks
        saved = _post(base + form["action"], fields)
        assert 'id="sitting-title">Edit 2 items</h2>' in saved
    index = ExtractedIndex.open(tmp_path / "extracted.sqlite", embedder=_stub_embedder)
    try:
        rows = {row.named_move: row for row in index.rows() if row.kind == "technique"}
    finally:
        index.close()
    assert rows["Butterfly sweep"].technique_steps == CORRECTED_STEPS
    assert rows["Knee slice"].technique_steps == CORRECTED_STEPS
    assert rows["Butterfly sweep"].status == "unreviewed"
    assert rows["Knee slice"].status == "unreviewed"
