"""Icon cards, Curate icon colors, and instructor thumbnails."""

from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import Flask, g

from coach_app.app import CoachApp
from coach_app.extracted_index import ExtractedIndex
from coach_app.marks import ICON_COLOR, icon_card_html, value_html
from coach_app.settings import set_extracted_index_path
from coach_app.store import CuratedStore, EnrichmentNode
from tests.test_coach_app_shell import _get
from tests.test_extracted_index import _stub_embedder

_PNG = bytes.fromhex(
    "89504e470d0a1a0a"
    "0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db4"
    "0000000049454e44ae426082"
)


def test_each_icon_keeps_one_card_color():
    butterfly = value_html("start_position", "Butterfly guard")
    closed = value_html("start_position", "Closed guard")
    turtle = value_html("end_position", "Turtle")
    choke = value_html("end_position", "Rear naked choke")
    assert _background(butterfly) == ICON_COLOR["guard"]
    assert _background(closed) == ICON_COLOR["guard"]
    assert _background(turtle) == ICON_COLOR["turtle"]
    assert _background(turtle) != _background(butterfly)
    assert 'data-icon="guard"' in butterfly
    assert 'class="icon-card"' in butterfly
    assert _background(choke) == ICON_COLOR["submission"]
    assert 'data-icon="submission"' in choke
    colors = {ICON_COLOR[icon] for icon in ICON_COLOR}
    assert len(colors) == len(ICON_COLOR)


def test_a_saved_icon_and_color_follow_that_position():
    node = EnrichmentNode(
        kind="position",
        name="Closed guard",
        id="closed-guard",
        family="guard",
        mark_icon="turtle",
        mark_color="#14532d",
    )
    app = Flask(__name__)
    with app.test_request_context("/"):
        g.mark_nodes = (node,)
        html = value_html("start_position", "Closed guard")
    assert 'data-icon="turtle"' in html
    assert "background:#14532d" in html
    assert icon_card_html("not-an-icon") == ""


def test_a_bjj_more_icon_keeps_its_card_color():
    from coach_app.marks import MORE_ICONS

    assert len(MORE_ICONS) == 25
    node = EnrichmentNode(
        kind="position",
        name="Closed guard",
        id="closed-guard",
        family="guard",
        mark_icon="kimono",
        mark_color="#172554",
    )
    app = Flask(__name__)
    with app.test_request_context("/"):
        g.mark_nodes = (node,)
        html = value_html("start_position", "Closed guard")
    assert 'data-icon="kimono"' in html
    assert "background:#172554" in html


def test_older_catalog_nodes_keep_working_without_mark_fields(tmp_path):
    store = CuratedStore.open(tmp_path / "store")
    node = store.enrichment_node("closed-guard")
    del node.__dict__["mark_icon"]
    del node.__dict__["mark_color"]
    store._persist()
    restored = CuratedStore.open(tmp_path / "store").enrichment_node("closed-guard")
    assert restored.name == "Closed guard"
    assert restored.mark_icon == ""
    assert restored.mark_color == ""


def test_curate_picks_an_icon_and_sets_its_card_color(tmp_path):
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        editor = _get(
            base + "/curate?" + urlencode(
                {"editor": "catalog", "kind": "position", "node": "closed-guard"}
            )
        )
        assert 'name="mark_icon" value="guard" checked' in editor
        assert 'name="mark_color"' in editor
        assert 'type="color"' in editor
        assert f'background:{ICON_COLOR["guard"]}' in editor
        dialog = editor.split('class="detail-window', 1)[1]
        assert "catalog-values" not in dialog
        assert "<h2 id=\"sitting-title\">Closed guard</h2>" in dialog
        assert "<summary>More icons</summary>" in dialog
        assert 'class="more-icons"' in dialog
        assert 'class="more-icons" open' not in dialog
        assert dialog.count('name="mark_icon"') == 9 + 25
        for icon in (
            "kimono",
            "grab",
            "high-kick",
            "kneeling",
            "pull",
            "biceps",
            "back-pain",
            "padlock",
            "barefoot",
            "cartwheel",
            "handcuffs",
            "falling",
            "muscle-up",
        ):
            assert f'value="{icon}"' in dialog
        saved = _post(
            base + "/curate",
            {
                "editor": "catalog",
                "action": "rename_hop",
                "node": "closed-guard",
                "kind": "position",
                "hop_name": "Closed guard",
                "mark_icon": "turtle",
                "mark_color": "#14532D",
                "return_to": "/curate?section=catalog&kind=position",
            },
        )
        chunk = saved.split("node=closed-guard", 1)[1].split("</a>", 1)[0]
        assert 'data-icon="turtle"' in chunk
        assert "background:#14532d" in chunk
        node = CuratedStore.open(tmp_path).enrichment_node("closed-guard")
        assert node.mark_icon == "turtle"
        assert node.mark_color == "#14532d"


def test_catalog_add_button_creates_a_hop_item(tmp_path):
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        catalog = _get(base + "/curate?section=catalog&kind=position")
        head = catalog.split('class="catalog-head"', 1)[1].split("</div>", 1)[0]
        assert "Hop catalog" in head
        assert 'class="catalog-add"' in head
        assert head.index("Hop catalog") < head.index("catalog-add")
        assert "add=1" in head
        assert "kind=position" in head
        occupancy = _get(base + "/curate?section=catalog&kind=occupancy")
        assert 'class="catalog-add"' not in occupancy
        instructors = _get(base + "/curate?section=catalog&kind=instructor")
        add_instructor = instructors.split('class="catalog-add"', 1)[1].split("</a>", 1)[0]
        assert "kind=instructor" in add_instructor
        assert "add=1" not in add_instructor
        editor = _get(
            base + "/curate?" + urlencode(
                {
                    "editor": "catalog",
                    "kind": "position",
                    "add": "1",
                    "return_to": "/curate?section=catalog&kind=position",
                }
            )
        )
        dialog = editor.split('class="detail-window', 1)[1]
        assert "<h2 id=\"sitting-title\">Add position</h2>" in dialog
        assert "catalog-values" not in dialog
        assert 'value="add_hop"' in dialog
        refused = _post(
            base + "/curate",
            {
                "editor": "catalog",
                "action": "add_hop",
                "kind": "position",
                "add": "1",
                "hop_name": "  ",
                "return_to": "/curate?section=catalog&kind=position",
            },
        )
        assert "A hop catalog value needs a name." in refused
        saved = _post(
            base + "/curate",
            {
                "editor": "catalog",
                "action": "add_hop",
                "kind": "position",
                "add": "1",
                "hop_name": "Coach shelf",
                "mark_icon": "weight",
                "mark_color": "#3f6212",
                "return_to": "/curate?section=catalog&kind=position",
            },
        )
        assert "Coach shelf" in saved
        assert 'role="dialog"' not in saved
        created = next(
            node
            for node in CuratedStore.open(tmp_path).enrichment_nodes()
            if node.name == "Coach shelf"
        )
        assert created.kind == "position"
        assert created.mark_icon == "weight"
        assert created.mark_color == "#3f6212"


def test_instructor_catalog_skips_wikidata_and_a_429_stays_on_the_page(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("COACH_APP_WIKIDATA", "1")
    calls = []

    def fetch(name):
        calls.append(name)
        raise HTTPError(
            "https://www.wikidata.org/w/api.php",
            429,
            "Too Many Requests",
            None,
            None,
        )

    from coach_app.marks import instructor_mark

    mark = instructor_mark("John Danaher", fetch=fetch)
    assert calls == ["John Danaher"]
    assert ">JD<" in mark
    assert not list((tmp_path / "instructors").glob("*.credit.json"))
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
                {"named_move": "Butterfly sweep", "technique_steps": "Sweep."}
            ],
        },
    )
    index.close()
    set_extracted_index_path(location)

    def boom(name):
        raise AssertionError(name)

    monkeypatch.setattr("coach_app.marks.fetch_commons", boom)
    with CoachApp(tmp_path / "store", embedder=_stub_embedder) as app:
        page = _get(
            app.url.rstrip("/")
            + "/curate?"
            + urlencode({"section": "catalog", "kind": "instructor"})
        )
    assert "John Danaher" in page
    assert ">JD<" in page


def test_curate_lists_instructors_and_stores_a_thumbnail(tmp_path):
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
                    "technique_steps": "Sweep.",
                }
            ],
        },
    )
    index.close()
    set_extracted_index_path(location)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        catalog = _get(
            base + "/curate?" + urlencode({"section": "catalog", "kind": "instructor"})
        )
        assert "Instructors" in catalog
        assert "John Danaher" in catalog
        assert "Add instructor" in catalog
        editor = _get(
            base + "/curate?" + urlencode(
                {
                    "editor": "catalog",
                    "kind": "instructor",
                    "instructor": "John Danaher",
                    "return_to": "/curate?section=catalog&kind=instructor",
                }
            )
        )
        assert 'name="thumbnail"' in editor
        assert 'type="file"' in editor
        assert 'enctype="multipart/form-data"' in editor
        saved = _post_file(
            base + "/curate",
            {
                "editor": "catalog",
                "action": "save_instructor",
                "kind": "instructor",
                "instructor_name": "Ada Lovelace",
                "return_to": "/curate?section=catalog&kind=instructor",
            },
            _PNG,
        )
        assert "Ada Lovelace" in saved
        assert 'src="/instructor-photo/ada-lovelace"' in saved
        with urlopen(base + "/instructor-photo/ada-lovelace", timeout=5) as response:
            assert response.read().startswith(b"\x89PNG")
        missing = _post(
            base + "/curate",
            {
                "editor": "catalog",
                "action": "save_instructor",
                "kind": "instructor",
                "instructor_name": "  ",
                "return_to": "/curate",
            },
        )
        assert "An instructor needs a name." in missing


def test_catalog_editor_returns_to_the_same_hop(tmp_path):
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        submissions = _get(base + "/curate?section=catalog&kind=submission")
        assert "return_to=%2Fcurate%3Fsection%3Dcatalog%26kind%3Dsubmission" in submissions
        moves = _get(base + "/curate?" + urlencode({"section": "catalog", "kind": "type of move"}))
        assert "kind%3Dtype%2Bof%2Bmove" in moves


def test_closing_a_window_keeps_the_sheet_place():
    from coach_app.leave_script import LEAVE_SCRIPT

    assert "coach-app-place" in LEAVE_SCRIPT
    assert "coach-app-sheet-depth" in LEAVE_SCRIPT
    assert "history.go" in LEAVE_SCRIPT
    assert 'position = "fixed"' in LEAVE_SCRIPT
    assert "if (document.querySelector(\".detail-window\")) return;" in LEAVE_SCRIPT


def _background(html: str) -> str:
    return html.split('style="background:', 1)[1].split('"', 1)[0]


def _post(url: str, fields: dict[str, str]) -> str:
    request = Request(
        url,
        data=urlencode(fields).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urlopen(request, timeout=10) as response:
        return response.read().decode("utf-8")


def _post_file(url: str, fields: dict[str, str], data: bytes) -> str:
    boundary = "----coachicon"
    body = b""
    for key, value in fields.items():
        body += (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
            f"{value}\r\n"
        ).encode("utf-8")
    body += (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="thumbnail"; filename="ada.png"\r\n'
        "Content-Type: image/png\r\n\r\n"
    ).encode("utf-8")
    body += data + f"\r\n--{boundary}--\r\n".encode("utf-8")
    request = Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urlopen(request, timeout=10) as response:
        return response.read().decode("utf-8")
