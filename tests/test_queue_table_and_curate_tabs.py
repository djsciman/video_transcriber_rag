"""Queue tables, range select copy, and Curate Systems/Hop catalog tabs."""

from urllib.parse import urlencode
from urllib.request import Request, urlopen

from coach_app.app import CoachApp
from coach_app.extracted_index import ExtractedIndex
from coach_app.settings import queue_columns, set_extracted_index_path, set_queue_columns
from coach_app.store import CuratedStore, EnrichmentNode
from tests.test_coach_app_shell import _Page, _get, edit_url, queue_labels
from tests.test_extracted_index import _stub_embedder


VIDEO_A = "Butterfly by Marcelo Garcia - S01E01 - Volume 1.mp4"
VIDEO_B = "Enter The System - S01E01 - Volume 1.mp4"
ELBOW = "Keep the far elbow glued"
SWEEP = "Butterfly sweep"


def _index(tmp_path):
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(
        {
            "video_file": VIDEO_A,
            "instructor": "Marcelo Garcia",
            "instructional": "Butterfly by Marcelo Garcia",
        },
        {
            "title": "ELBOW GLUE",
            "start": 12.0,
            "techniques": [
                {
                    "named_move": ELBOW,
                    "ruleset": "gi",
                    "move_type": "sweep",
                    "technique_steps": "Trap the posting arm.",
                    "unique_identifier": "a1b2c3d4-e5f6-4789-abcd-0123456789ab",
                }
            ],
            "concepts": ["A high posture has no home yet."],
        },
    )
    index.ingest_chapter(
        {
            "video_file": VIDEO_B,
            "instructor": "John Danaher",
            "instructional": "Enter The System",
        },
        {
            "title": "BUTTERFLY",
            "start": 40.0,
            "techniques": [
                {
                    "named_move": SWEEP,
                    "ruleset": "no-gi",
                    "move_type": "sweep",
                    "technique_steps": "Kick the far leg.",
                }
            ],
        },
    )
    index.close()
    set_extracted_index_path(location)
    return location


def _post(url: str, fields: dict[str, object]) -> str:
    payload = []
    for key, value in fields.items():
        if isinstance(value, (list, tuple)):
            payload.extend((key, item) for item in value)
        else:
            payload.append((key, value))
    request = Request(
        url,
        data=urlencode(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urlopen(request, timeout=5) as response:
        return response.read().decode("utf-8")


def test_queues_are_sortable_tables_with_default_columns(tmp_path):
    _index(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        curate = _get(base + "/curate")
        accept = _get(base + "/accept?" + urlencode({"words": "sweep"}))
        for markup in (curate, accept):
            assert 'class="queue-table"' in markup
            for header in (
                "Ruleset",
                "Type",
                "Instructor",
                "Volume",
                "Named move",
                "Name",
            ):
                assert f">{header}</" in markup or f">{header}<" in markup
            assert "Shift+click" in markup
            assert "event.shiftKey" in markup
        assert "Marcelo Garcia" in curate
        assert VIDEO_A in curate
        danaher_page = _get(base + "/curate?" + urlencode({"sort": "instructor"}))
        labels = queue_labels(danaher_page)
        assert labels.index(SWEEP) < labels.index(ELBOW)


def test_adding_a_queue_column_becomes_the_application_default(tmp_path):
    _index(tmp_path)
    assert queue_columns() == (
        "ruleset",
        "type",
        "instructor",
        "volume",
        "named_move",
        "name",
    )
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        home = _get(base + "/curate")
        assert "Start occupancy" not in home.split('class="queue-table"', 1)[1].split(
            "</thead>", 1
        )[0]
        _post(
            base + "/settings",
            {
                "queue_column": [
                    "ruleset",
                    "type",
                    "instructor",
                    "volume",
                    "named_move",
                    "name",
                    "start_occupancy",
                ],
                "return_to": "/curate",
            },
        )
        assert "start_occupancy" in queue_columns()
        later = _get(base + "/curate")
        header = later.split('class="queue-table"', 1)[1].split("</thead>", 1)[0]
        assert "Start occupancy" in header
        accept = _get(base + "/accept?" + urlencode({"words": "sweep"}))
        assert "Start occupancy" in accept.split('class="queue-table"', 1)[1].split(
            "</thead>", 1
        )[0]


def test_curate_systems_and_hop_catalog_tabs_stay_in_place(tmp_path):
    _index(tmp_path)
    store = CuratedStore.open(tmp_path)
    store.put_enrichment_node(
        EnrichmentNode(
            kind="system",
            name="Tight waist trilemma",
            id="tight-waist",
            members=("system-hip", "system-triangle"),
        )
    )
    store.put_enrichment_node(
        EnrichmentNode(kind="position", name="Closed guard", id="closed-guard")
    )
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        home = _get(base + "/curate")
        assert 'href="/curate?section=systems"' in home
        assert 'href="/curate?section=catalog"' in home
        systems = _get(base + "/curate?section=systems")
        assert 'aria-current="page"' in systems.split("Systems", 1)[0][-80:] or (
            'aria-current="page">Systems' in systems
        )
        assert 'role="dialog"' not in systems
        assert 'class="detail-window' not in systems
        assert "Tight waist trilemma" in systems
        assert "New system" in systems
        catalog = _get(base + "/curate?section=catalog")
        assert 'role="dialog"' not in catalog
        assert 'class="detail-window' not in catalog
        assert "Hop catalog" in catalog
        assert "Closed guard" in catalog
        assert "Positions" in catalog
        new_system = _get(base + "/curate?editor=systems&return_to=/curate?section=systems")
        assert 'role="dialog"' in new_system
        assert "is-open" in new_system.split('class="detail-window', 1)[1].split(">", 1)[0]
        rename = _get(
            base + "/curate?editor=catalog&node=closed-guard&return_to=/curate?section=catalog"
        )
        assert 'role="dialog"' in rename
        assert "<h2 id=\"sitting-title\">Closed guard</h2>" in rename
        assert "catalog-values" not in rename.split('class="detail-window', 1)[1]
        assert 'aria-label="Occupancy"' not in rename
        assert 'aria-label="Ruleset"' not in rename
        occupancy = _get(
            base + "/curate?" + urlencode(
                {
                    "section": "catalog",
                    "kind": "occupancy",
                }
            )
        )
        assert 'role="dialog"' not in occupancy
        assert 'aria-label="Occupancy"' in occupancy
        assert "top" in occupancy and "bottom" in occupancy and "neutral" in occupancy
        assert 'href="/curate?section=catalog&amp;kind=occupancy"' in catalog or (
            "kind=occupancy" in catalog
        )
        assert "kind=ruleset" in catalog


def test_queue_table_uses_chips_vanillagrid_and_exports_csv(tmp_path):
    _index(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        curate = _get(base + "/curate")
        accept = _get(base + "/accept?" + urlencode({"words": "sweep"}))
        for markup in (curate, accept):
            assert "chip chip-" in markup
            assert "data-chip=" in markup
            assert "Export CSV" in markup
            assert "/static/vanillagrid.js" in markup
            assert "cdn.jsdelivr" not in markup
            assert "unpkg.com" not in markup
            assert "tabulator" not in markup.lower()
            assert "new VanillaGrid" in markup
            assert "selectable: true" in markup
            assert "columnsMenu" in markup
            assert "event.shiftKey" in markup
            assert 'addEventListener("dblclick"' in markup
            assert "kind-technique" in markup
            assert "kind-concept" in markup
            assert 'class="queue-check"' in markup
            assert "closest(\".queue-row\")" in markup or "closest('.queue-row')" in markup
        assert 'data-kind="' in accept
        script = _get(base + "/static/vanillagrid.js")
        assert "VanillaGrid" in script
        css = _get(base + "/static/vanillagrid.css")
        assert ".vg-container" in css or ".vg-table" in css


def test_reordering_queue_columns_becomes_the_application_default(tmp_path):
    _index(tmp_path)
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        _post(
            base + "/settings",
            {
                "queue_column": [
                    "name",
                    "ruleset",
                    "type",
                    "instructor",
                    "volume",
                    "named_move",
                ],
                "return_to": "/curate",
            },
        )
        assert queue_columns()[0] == "name"
        later = _get(base + "/curate")
        header = later.split('class="queue-table"', 1)[1].split("</thead>", 1)[0]
        assert header.index("Name") < header.index("Ruleset")


def test_sitting_search_hits_are_a_table_and_outside_click_goes_back(tmp_path):
    _index(tmp_path)
    store = CuratedStore.open(tmp_path)
    store.put_enrichment_node(
        EnrichmentNode(kind="named move", name="Butterfly sweep", id="bf-sweep")
    )
    store.put_enrichment_node(
        EnrichmentNode(kind="named move", name="Hip bump sweep", id="hip-bump")
    )
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    row = next(item for item in index.rows() if item.named_move == SWEEP)
    index.save_and_accept(row, {})
    index.close()
    with CoachApp(tmp_path, embedder=_stub_embedder) as app:
        base = app.url.rstrip("/")
        queue = _get(base + "/curate?" + urlencode({"find": "sweep"}))
        sitting = _get(base + edit_url(queue, SWEEP) + "&named_move_search=sweep")
        hits = sitting.split('class="hit-table"', 1)[1].split("</table>", 1)[0]
        assert "Named move" in hits
        assert "Butterfly sweep" in hits
        assert "Hip bump sweep" in hits
        assert "closest(\".detail-window\")" in sitting or "closest('.detail-window')" in sitting
        assert "data-return" in sitting
