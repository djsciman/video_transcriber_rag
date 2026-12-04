"""Accept one technique from Look for Words. Drive HTTP, then the extracted index."""

import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urlparse

from coach_app.app import CoachApp
from coach_app.extracted_index import ExtractedIndex
from coach_app.settings import set_extracted_index_path
from tests.test_coach_app_shell import _Chrome, _Page, _get, _post
from tests.test_extracted_index import (
    PROCESS_TECHNIQUE,
    RESHOOT_TECHNIQUE,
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


def test_look_for_words_hop_chip_and_sentence_call_the_budgeted_finds(tmp_path):
    from tests.test_extracted_index_sentence_find import (
        TYPED_SENTENCE,
        _chat_bottom_butterfly_sweep_reshoot,
    )

    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _reshoot_chapter())
    index.ingest_chapter(
        _volume(),
        {
            "title": "HIP BUMP",
            "start": 20.0,
            "techniques": [
                {
                    **PROCESS_TECHNIQUE,
                    "named_move": "Hip bump",
                    "start_position": "closed-guard",
                    "technique_steps": "Sit up and bump.",
                    "main_ideas": "Come up to the hip.",
                    "suggested_tags": [],
                }
            ],
        },
    )
    index.ingest_chapter(
        _volume(),
        {
            "title": "KNEE SLICE",
            "start": 30.0,
            "techniques": [
                {
                    **PROCESS_TECHNIQUE,
                    "named_move": "Knee slice",
                    "start_occupancy": "top",
                    "start_position": "half-guard",
                    "move_type": "pass",
                    "technique_steps": "Slice the knee.",
                    "main_ideas": "Reshoot is a different movement.",
                    "suggested_tags": ["reshoot"],
                }
            ],
        },
    )
    index.close()
    set_extracted_index_path(location)

    def names_for(rows):
        return [row.named_move for row in rows if row.kind == "technique"]

    with CoachApp(
        tmp_path,
        embedder=_stub_embedder,
        chat=_chat_bottom_butterfly_sweep_reshoot,
    ) as app:
        base = app.url.rstrip("/")
        home = _Page(_get(base + "/accept"))
        assert any(label == "Sentence" for _href, label in home.links) or "Sentence" in home.text
        assert any("start_occupancy=bottom" in href for href, _label in home.links)
        words = _queue_labels(
            _get(base + "/accept?" + urlencode({"words": "reshoot"}))
        )
        chip = _queue_labels(
            _get(base + "/accept?" + urlencode({"start_occupancy": "bottom"}))
        )
        sentence = _queue_labels(
            _get(
                base
                + "/accept?"
                + urlencode({"find": "sentence", "words": TYPED_SENTENCE})
            )
        )
    opened = ExtractedIndex.open(location, embedder=_stub_embedder, chat=_chat_bottom_butterfly_sweep_reshoot)
    try:
        assert words == names_for(opened.keyword_search("reshoot", kind="techniques"))
        assert chip == names_for(opened.hop_walk(start_occupancy="bottom"))
        assert sentence == names_for(opened.sentence_find(TYPED_SENTENCE, kind="techniques"))
    finally:
        opened.close()
    assert words == ["Knee slice", "Butterfly sweep"]
    assert chip == ["Hip bump", "Butterfly sweep"]
    assert sentence == ["Butterfly sweep", "Knee slice", "Hip bump"]
    assert words != chip


def _queue_labels(markup: str) -> list[str]:
    page = _Page(markup)
    return [
        label
        for href, label in page.links
        if href.startswith("/accept?") and "video_file=" in href
    ]


def test_look_for_words_shows_matching_techniques_only(tmp_path):
    _seed_index(tmp_path)
    with CoachApp(tmp_path) as app:
        home = _Page(_get(app.url.rstrip("/") + "/accept"))
        form = next(item for item in home.forms if "words" in item["inputs"])
        assert form["method"] == "get"
        assert form["action"] == "/accept"
        markup = _get(
            app.url.rstrip("/") + "/accept?" + urlencode({"words": "reshoot"})
        )
    page = _Page(markup)
    sittings = [
        (href, label)
        for href, label in page.links
        if "video_file=" in href and href.startswith("/accept?")
    ]
    assert [label for _href, label in sittings] == ["Butterfly sweep"]
    query = parse_qs(urlparse(sittings[0][0]).query)
    assert query["words"] == ["reshoot"]
    assert query["chapter_title"] == ["SHOOT & RESHOOT"]
    assert CONCEPT_ABOUT_RESHOOT not in page.text
    assert "Knee slice" not in page.text
    assert "<h2>Accept</h2>" in markup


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
        queue = _Page(
            _get(app.url.rstrip("/") + "/accept?" + urlencode({"words": "reshoot"}))
        )
        href = next(href for href, label in queue.links if label == "Butterfly sweep")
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

    def handle_endtag(self, tag) -> None:
        if tag == "textarea" and self._form is not None and self._textarea:
            self._form["textareas"][self._textarea] = "".join(self._textarea_chunks)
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
        href = next(href for href, label in _Page(queue).links if label == "Butterfly sweep")
        opener = re.search(r'id="(opener-[^"]+)"', queue).group(1)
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

        again_href = next(
            link for link, label in _Page(accepted).links if label == "Butterfly sweep"
        )
        again = _get(base + again_href)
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
