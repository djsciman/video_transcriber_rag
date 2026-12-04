"""Finder tab inside Build: browse and edit the live catalog over HTTP.

Headed browser is unavailable here; urllib is the stand-in. Keyboard reach is
the tab and arrow handlers on the catalog tree and its organize controls.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode, urljoin

from coach_app.app import CoachApp
from coach_app.placement import citations_for_lesson
from coach_app.store import Citation, CuratedStore, Instructional, Topic
from tests.test_finder import _Page, _form, _get, _named, _post
from tests.test_ui_build_briefing import _phases


def _finder_url(app: CoachApp) -> str:
    return app.url.rstrip("/") + "/build?" + urlencode(
        {"name": "Half guard", "ruleset": "gi", "phase": "finder"}
    )


def _submit(app: CoachApp, page: _Page, form_id: str, **updates: str) -> _Page:
    form = _form(page, form_id)
    fields = dict(form["inputs"])
    fields.update(updates)
    target = urljoin(app.url.rstrip("/") + "/", str(form["action"]))
    opened = _Page(_post(target, fields))
    assert "<h2>Build a unit</h2>" in opened.markup
    assert _phases(opened.markup).current == "Finder"
    return opened


def _catalog_script(markup: str) -> str:
    scripts = re.findall(r"<script>(.*?)</script>", markup, re.DOTALL)
    for script in scripts:
        if "treeitem" in script:
            return script
    raise AssertionError("catalog tree does not handle keys")


def test_build_finder_edit_survives_restart_in_the_curated_store(tmp_path):
    """An edit on the Finder tab is still the live catalog after a restart."""
    seeded = CuratedStore.open(tmp_path)
    seeded.put_topic(Topic(name="Half guard", ruleset="gi"))
    knee = _named(seeded, "Knee slice pass")
    old_school = _named(seeded, "Old school sweep")
    knee_citation = seeded.put_citation(
        Citation(movement="Knee cut", named_move_id=knee.id)
    )
    sweep_citation = seeded.put_citation(
        Citation(movement="Old school", named_move_id=old_school.id)
    )
    seeded.put_citation(Citation(movement="Knee weave pass"))
    seeded.put_instructional(
        Instructional(instructor="Emily Kwok", name="Old School", ruleset="gi")
    )
    seeded.put_citation(
        Citation(
            movement="Old school sweep",
            instructor="Emily Kwok",
            instructional="Old School",
            named_move_id=old_school.id,
        )
    )

    with CoachApp(tmp_path) as app:
        page = _Page(_get(_finder_url(app)))
        assert _phases(page.markup).current == "Finder"
        assert "Starting position" in page.text
        assert "Type of move" in page.text
        assert "Ending position or submission" in page.text
        assert "Named-move leaves" in page.text
        starts = page.sections.get("starts", "")
        assert "Mount" in starts
        assert "Loop choke" not in starts
        mount_start = _form(page, "start-mount")["inputs"]["start"]
        script = _catalog_script(page.markup)
        for key in ("ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Tab"):
            assert key in script
        assert 'role="tree"' in page.markup
        assert 'aria-label="Catalog"' in page.markup
        assert 'role="treeitem"' in page.markup
        assert 'tabindex="0"' in page.markup
        assert 'data-node-id="mount"' in page.markup
        assert 'aria-controls="organize"' in page.markup
        assert "rename-id" in script
        assert _form(page, "rename")["method"] == "post"
        assert _form(page, "move")["method"] == "post"
        assert _form(page, "delete")["method"] == "post"
        assert _form(page, "add")["method"] == "post"

        closed = _submit(app, page, "start-closed-guard")
        swept = _submit(app, closed, "type-sweep")
        ends = swept.sections.get("ends", "")
        assert "Mount" in ends
        assert "position" in ends
        mount_end = _form(swept, "end-mount")["inputs"]["end"]
        assert mount_start == mount_end == "mount"

        fresh = _Page(_get(_finder_url(app)))
        submitted = _submit(app, fresh, "start-closed-guard")
        submitted = _submit(app, submitted, "type-submission")
        assert "Armbar" in submitted.sections.get("ends", "")
        assert "submission" in submitted.sections.get("ends", "")
        assert "start-loop-choke" not in {form["id"] for form in submitted.forms}

        search = _submit(
            app,
            submitted,
            "search",
            position="Half guard",
            sweep="sweep",
            instructor="Emily Kwok",
            ruleset="gi",
        )
        assert "Old school sweep" in search.sections.get("search-results", "")

        added = _submit(
            app,
            search,
            "add",
            kind="position",
            name="Coach position",
            family="guard",
        )
        assert "Coach position" in added.sections.get("starts", added.text)
        half_id = _form(added, "start-half-guard")["inputs"]["start"]
        renamed = _submit(app, added, "rename", node_id=half_id, name="Half-guard")
        assert "Half-guard" in renamed.text
        _submit(app, renamed, "rename", node_id=knee.id, name="Coach knee slice")
        _submit(
            app,
            renamed,
            "move",
            node_id=knee.id,
            start_id="mount",
            type_of_move="pass",
            end_id="side-control",
        )
        _submit(app, renamed, "delete", node_id=old_school.id)

    with CoachApp(tmp_path) as later:
        page = _Page(_get(_finder_url(later)))
        assert "Coach position" in page.sections.get("starts", "")
        assert "Half-guard" in page.text
        uncategorized = page.sections.get("uncategorized", "")
        assert "Knee weave pass" in uncategorized
        assert "Old school" in uncategorized
        assert "Knee cut" not in uncategorized
        found = _submit(later, page, "search", query="Coach knee slice")
        assert "Coach knee slice" in found.sections.get("search-results", "")

    store = CuratedStore.open(tmp_path)
    added_node = next(
        node for node in store.enrichment_nodes() if node.name == "Coach position"
    )
    assert added_node.kind == "position"
    assert added_node.family == "guard"
    assert store.enrichment_node(half_id).name == "Half-guard"
    moved = store.enrichment_node(knee.id)
    assert moved.name == "Coach knee slice"
    assert moved.start_id == "mount"
    assert moved.type_of_move == "pass"
    assert moved.end_id == "side-control"
    assert store.citation(knee_citation.id).named_move_id == knee.id
    assert store.enrichment_node(old_school.id) is None
    assert store.citation(sweep_citation.id).named_move_id == ""
    offered = citations_for_lesson(store, knee.id)
    assert knee_citation in offered
    assert all(item.named_move_id == knee.id for item in offered)
    assert "Knee weave pass" not in {item.movement for item in offered}
    assert "Old school" not in {item.movement for item in offered}
    mounts = [node for node in store.enrichment_nodes() if node.name == "Mount"]
    assert len(mounts) == 1
    assert mounts[0].id == "mount"
    assert all(
        node.name != "Knee slice pass"
        for node in store.enrichment_nodes()
        if node.kind == "named move"
    )
