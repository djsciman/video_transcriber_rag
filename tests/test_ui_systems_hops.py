"""Systems and the Hop catalog open from Curate and Build, not from Accept.

One HTTP sitting saves a catalog system and renames a hop. Both results are
read back through the curated store and the extracted index.
"""

import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from coach_app.app import CoachApp
from coach_app.extracted_index import ExtractedIndex, canonical_unique_identifier
from coach_app.settings import set_extracted_index_path
from coach_app.store import CuratedStore, EnrichmentNode
from tests.test_coach_app_shell import _get
from tests.test_extracted_index import _stub_embedder

VIDEO = "Butterfly by Marcelo Garcia - S01E01 - Volume 1.mp4"
CHAPTER = "SYSTEM HOPS"
HIP = "11111111-1111-4111-8111-111111111111"
KIMURA = "22222222-2222-4222-8222-222222222222"
HIP_MOVE = "system-hip"
TRIANGLE_MOVE = "system-triangle"
SYSTEM_NAME = "Tight waist trilemma"
OLD_POSITION = "Closed guard"
NEW_POSITION = "Closed Guard"
NEEDS_NAME = "A system needs a name and at least two named moves."
NEEDS_CURATED = (
    "An unreviewed member cannot join until it has been Accepted "
    "and Curated onto a named move."
)
FIXED = "Occupancy and ruleset stay fixed lists."


def _index(tmp_path):
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(
        {
            "video_file": VIDEO,
            "instructor": "Marcelo Garcia",
            "instructional": "Butterfly by Marcelo Garcia",
        },
        {
            "title": CHAPTER,
            "start": 20.0,
            "techniques": [
                _technique("Hip bump sweep", HIP),
                _technique("Kimura from guard", KIMURA),
                _technique("Loose elbow", ""),
                _technique("Still loose", ""),
            ],
        },
    )
    index.close()
    set_extracted_index_path(location)
    return location


def _technique(name, identifier):
    technique = {
        "named_move": name,
        "ruleset": "gi",
        "move_type": "Sweep",
        "start_occupancy": "bottom",
        "start_position": OLD_POSITION,
        "end_occupancy": "top",
        "end_position": "mount",
        "technique_steps": f"Finish {name}.",
        "main_ideas": "",
    }
    if identifier:
        technique["unique_identifier"] = identifier
    return technique


def _catalog(tmp_path):
    store = CuratedStore.open(tmp_path)
    store.put_enrichment_node(
        EnrichmentNode(kind="named move", name="System hip", id=HIP_MOVE)
    )
    store.put_enrichment_node(
        EnrichmentNode(kind="named move", name="System triangle", id=TRIANGLE_MOVE)
    )
    store.curate(HIP, named_move_id=HIP_MOVE)
    return store


def _rows(location):
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    try:
        return index.rows()
    finally:
        index.close()


def _row(location, name):
    return next(row for row in _rows(location) if row.named_move == name)


class _FormParser(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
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
                "data_return": attrs.get("data-return", ""),
                "inputs": [],
                "textareas": {},
                "buttons": [],
                "text": "",
            }
        elif tag == "input" and self._form is not None:
            name = attrs.get("name")
            if name:
                self._form["inputs"].append((name, attrs.get("value", "")))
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
        if self._form is not None:
            self._form["text"] += data
        if self._textarea is not None:
            self._chunks.append(data)
        if self._button is not None:
            self._button["label"] += data


def _forms(markup: str) -> list[dict[str, object]]:
    return _FormParser(markup).forms


def _form_with(markup: str, value: str) -> dict[str, object]:
    return next(
        form
        for form in _forms(markup)
        if any(button["value"] == value for button in form["buttons"])
    )


def _post_form(base: str, form: dict[str, object], **overrides: str) -> str:
    fields = list(form["inputs"])
    for name, value in form["textareas"].items():
        fields.append((name, value))
    replaced = set(overrides)
    fields = [(name, value) for name, value in fields if name not in replaced]
    fields.extend(overrides.items())
    return _post(base + form["action"], dict(fields))


def _post(url: str, fields) -> str:
    if isinstance(fields, dict):
        payload = []
        for key, value in fields.items():
            if isinstance(value, (list, tuple)):
                payload.extend((key, item) for item in value)
            else:
                payload.append((key, value))
    else:
        payload = list(fields)
    request = Request(
        url,
        data=urlencode(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urlopen(request, timeout=5) as response:
        return response.read().decode("utf-8")


def _window_tag(markup: str) -> str:
    return markup.split('class="detail-window', 1)[1].split(">", 1)[0]


def _sheet_tag(markup: str, element_id: str) -> str:
    marker = f'id="{element_id}"'
    at = markup.index(marker)
    return markup[markup.rfind("<", 0, at) : markup.index(">", at)]


def _list_items(markup: str, label: str) -> list[str]:
    chunk = markup.split(f'aria-label="{label}"', 1)[1]
    chunk = chunk.split("</ul>", 1)[0]
    return [
        re.sub(r"<[^>]+>", "", part.split("</li>", 1)[0]).strip()
        for part in chunk.split("<li>")[1:]
    ]


def _assert_window(markup: str, element_id: str) -> None:
    assert "is-open" in _window_tag(markup)
    assert 'role="dialog"' in markup
    sheet = _sheet_tag(markup, element_id)
    assert "inert" in sheet
    assert "sheet-behind" in sheet
    style = markup.split("</style>", 1)[0]
    assert "opacity: 0.38" in style
    assert "animation-duration: 220ms" in style
    reduced = style.split("prefers-reduced-motion: reduce", 1)[1]
    assert "animation: none" in reduced
    scripts = [
        chunk.split("</script>", 1)[0] for chunk in markup.split("<script>")[1:]
    ]
    assert any(
        "prefers-reduced-motion" in script and "220" in script and "Escape" in script
        for script in scripts
    )


def _systems(store):
    return tuple(node for node in store.enrichment_nodes() if node.kind == "system")


def test_system_save_and_hop_rename_use_the_store_and_the_index(tmp_path):
    location = _index(tmp_path)
    _catalog(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        accept = _get(base + "/accept")
        assert "editor=systems" not in accept
        assert "editor=catalog" not in accept
        assert "Hop catalog" not in accept
        assert ">Systems<" not in accept

        curate_systems = _get(base + "/curate?editor=systems")
        _assert_window(curate_systems, "curate-queue")
        assert "<h2 id=\"sitting-title\">Systems</h2>" in curate_systems
        assert 'href="/curate?section=catalog"' in curate_systems or 'href="/curate?editor=catalog' in curate_systems
        build_systems = _get(base + "/build?phase=finder&editor=systems")
        _assert_window(build_systems, "job-sheet")
        assert 'data-return="/build?phase=finder"' in build_systems
        curate_catalog = _get(base + "/curate?editor=catalog&node=closed-guard")
        _assert_window(curate_catalog, "curate-queue")
        assert "<h2 id=\"sitting-title\">Closed guard</h2>" in curate_catalog
        dialog = curate_catalog.split('class="detail-window', 1)[1]
        assert "catalog-values" not in dialog

        missing = _post_form(
            base,
            _form_with(curate_systems, "save_system"),
            system_name="",
            action="save_system",
        )
        assert NEEDS_NAME in missing
        assert 'role="dialog"' in missing
        assert _systems(CuratedStore.open(tmp_path)) == ()

        one_member = _post_form(
            base,
            _form_with(missing, "save_system"),
            system_name=SYSTEM_NAME,
            member=HIP_MOVE,
            action="save_system",
        )
        assert NEEDS_NAME in one_member
        assert _systems(CuratedStore.open(tmp_path)) == ()

        searched = _get(
            base
            + "/curate?"
            + urlencode(
                {
                    "editor": "systems",
                    "member_search": "Loose elbow",
                    "return_to": "/curate",
                }
            )
        )
        loose = next(
            form
            for form in _forms(searched)
            if "Loose elbow" in form["text"]
            and any(button["value"] == "add_member" for button in form["buttons"])
        )
        blocked = _post_form(base, loose, action="add_member")
        assert NEEDS_CURATED in blocked
        assert _row(location, "Loose elbow").status == "unreviewed"
        assert _systems(CuratedStore.open(tmp_path)) == ()

        accepted = _post_form(
            base,
            _form_with(blocked, "save_and_accept"),
            action="save_and_accept",
        )
        assert "is-settled" in _window_tag(accepted)
        assert "is-open" not in _window_tag(accepted)
        assert NEEDS_CURATED in accepted
        loose_row = _row(location, "Loose elbow")
        assert loose_row.status == "reviewed"
        assert canonical_unique_identifier(loose_row.unique_identifier)
        query = dict(_form_with(accepted, "save_placement")["inputs"])
        query.update(
            {
                "editor": "systems",
                "stage": "curate",
                "named_move_search": "System triangle",
                "settled": "1",
                "return_to": "/curate",
            }
        )
        found = _get(base + "/curate?" + urlencode(query))
        href = unescape(
            next(
                part.split('"', 1)[0]
                for part in found.split('href="')[1:]
                if "named_move_id=system-triangle" in part
            )
        )
        chosen = _get(base + href)
        joined = _post_form(base, _form_with(chosen, "save_placement"), action="save_placement")
        pending = [
            value
            for name, value in _form_with(joined, "save_system")["inputs"]
            if name == "member"
        ]
        assert TRIANGLE_MOVE in pending
        assert _systems(CuratedStore.open(tmp_path)) == ()

        hip_search = _get(
            base
            + "/curate?"
            + urlencode(
                [
                    ("editor", "systems"),
                    ("return_to", "/curate"),
                    ("member_search", "Hip bump sweep"),
                    ("member", TRIANGLE_MOVE),
                    ("settled", "1"),
                ]
            )
        )
        hip_form = next(
            form
            for form in _forms(hip_search)
            if "Hip bump sweep" in form["text"]
            and any(button["value"] == "add_member" for button in form["buttons"])
        )
        with_hip = _post_form(base, hip_form, action="add_member")
        members = [
            value
            for name, value in _form_with(with_hip, "save_system")["inputs"]
            if name == "member"
        ]
        assert members == [TRIANGLE_MOVE, HIP_MOVE]

        dropped = _post_form(
            base,
            _form_with(with_hip, "back"),
            system_name="Dropped trilemma",
            action="back",
        )
        assert 'role="dialog"' not in dropped
        assert _systems(CuratedStore.open(tmp_path)) == ()
        assert _row(location, "Hip bump sweep").start_position == OLD_POSITION

        saved = _post(
            base + "/curate",
            {
                "editor": "systems",
                "action": "save_system",
                "system_name": SYSTEM_NAME,
                "return_to": "/curate",
                "member": [TRIANGLE_MOVE, HIP_MOVE],
            },
        )
        assert 'role="dialog"' not in saved
        assert 'class="find-title">Find</h2>' in saved

        catalog = _get(
            base + "/build?phase=finder&editor=catalog&node=closed-guard"
        )
        _assert_window(catalog, "job-sheet")
        assert 'aria-label="Occupancy"' not in catalog
        assert 'aria-label="Ruleset"' not in catalog
        dialog = catalog.split('class="detail-window', 1)[1]
        assert "kind=occupancy" not in dialog
        assert "kind=ruleset" not in dialog
        assert "catalog-values" not in dialog
        assert 'value="Closed guard"' in dialog
        occupancy = _get(
            base
            + "/build?"
            + urlencode(
                {
                    "phase": "finder",
                    "editor": "catalog",
                    "kind": "occupancy",
                    "return_to": "/build?phase=finder",
                }
            )
        )
        assert _list_items(occupancy, "Occupancy") == ["top", "bottom", "neutral"]
        ruleset = _get(
            base
            + "/build?"
            + urlencode(
                {
                    "phase": "finder",
                    "editor": "catalog",
                    "kind": "ruleset",
                    "return_to": "/build?phase=finder",
                }
            )
        )
        assert _list_items(ruleset, "Ruleset") == ["gi", "no-gi", "both"]
        kept = _post_form(
            base,
            _form_with(catalog, "back"),
            hop_name="Not a position",
            action="back",
        )
        assert 'role="dialog"' not in kept
        assert 'name="phase"' in kept or "phase=finder" in kept
        store = CuratedStore.open(tmp_path)
        assert store.enrichment_node("closed-guard").name == OLD_POSITION
        assert _row(location, "Still loose").start_position == OLD_POSITION

        renamed = _post(
            base + "/build",
            {
                "editor": "catalog",
                "action": "rename_hop",
                "node": "closed-guard",
                "hop_name": NEW_POSITION,
                "return_to": "/build?phase=finder",
                "phase": "finder",
            },
        )
        assert 'role="dialog"' not in renamed
        finder = renamed.split('aria-label="Build phases"', 1)[1].split("</div>", 1)[0]
        assert 'aria-current="page">Finder</a>' in finder

        refused = _post(
            base + "/build",
            {
                "editor": "catalog",
                "action": "rename_fixed",
                "fixed": "occupancy",
                "hop_name": "side control",
                "return_to": "/build?phase=finder",
                "phase": "finder",
                "node": "closed-guard",
            },
        )
        assert FIXED in refused
        occupancy_after = _get(
            base
            + "/build?"
            + urlencode(
                {
                    "phase": "finder",
                    "editor": "catalog",
                    "kind": "occupancy",
                    "return_to": "/build?phase=finder",
                }
            )
        )
        assert _list_items(occupancy_after, "Occupancy") == ["top", "bottom", "neutral"]
        assert "side control" not in _list_items(occupancy_after, "Occupancy")

    store = CuratedStore.open(tmp_path)
    system = next(node for node in _systems(store) if node.name == SYSTEM_NAME)
    assert set(system.members) == {HIP_MOVE, TRIANGLE_MOVE}
    loose_row = _row(location, "Loose elbow")
    citations = {
        item.unique_identifier: item.named_move_id for item in store.citations()
    }
    assert citations[HIP] == HIP_MOVE
    assert citations[loose_row.unique_identifier] == TRIANGLE_MOVE
    assert store.enrichment_node("closed-guard").name == NEW_POSITION
    assert store.enrichment_node("closed-guard").id == "closed-guard"
    assert all(node.name != "side control" for node in store.enrichment_nodes())
    assert all(node.name != "Dropped trilemma" for node in store.enrichment_nodes())
    assert all(node.name != "Not a position" for node in store.enrichment_nodes())

    for name in ("Hip bump sweep", "Kimura from guard", "Loose elbow"):
        row = _row(location, name)
        assert row.status == "reviewed"
        assert row.start_position == NEW_POSITION
        assert row.start_occupancy == "bottom"
        assert row.ruleset == "gi"
        assert row.move_type == "Sweep"
    still = _row(location, "Still loose")
    assert still.status == "unreviewed"
    assert still.start_position == OLD_POSITION
    assert still.unique_identifier == ""
    assert _row(location, "Hip bump sweep").unique_identifier == HIP
    assert canonical_unique_identifier(loose_row.unique_identifier)
