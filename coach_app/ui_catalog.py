"""Systems and Hop catalog in the same detail window as a sitting."""

from __future__ import annotations

from html import escape

from coach_app.marks import value_html
from pathlib import Path
from urllib.parse import urlencode

from coach_app.enrichment import (
    CATALOG_HOP_FIELDS,
    FIXED_LISTS,
    FIXED_OCCUPANCY,
    FIXED_RULESET,
    rename_catalog_hop,
)
from coach_app.extracted_index import ExtractedIndex
from coach_app.placement import SYSTEM_REQUIRES_TWO
from coach_app.settings import extracted_index_path
from coach_app.system import (
    UNCURATED_MEMBER,
    named_move_ready_for_system,
    save_catalog_system,
)

_PAGE_KEYS = ("phase", "name", "ruleset")
_EDITOR_KEYS = (
    "editor",
    "return_to",
    "settled",
    "reason",
    "stage",
    "node",
    "kind",
    "system_name",
    "member_search",
    "named_move_search",
    "named_move_id",
    "member_video",
    "member_title",
    "member_start",
    "member_index",
    "member_kind",
)
_KINDS = (
    ("position", "Positions"),
    ("type of move", "Types of move"),
    ("submission", "Submissions"),
    ("named move", "Named moves"),
    ("occupancy", "Occupancy"),
    ("ruleset", "Ruleset"),
)
_FIXED_KIND_VALUES = {
    "occupancy": FIXED_OCCUPANCY,
    "ruleset": FIXED_RULESET,
}
_REASONS = {
    "needs-name": SYSTEM_REQUIRES_TWO,
    "needs-curated": UNCURATED_MEMBER,
    "fixed-list": FIXED_LISTS,
    "needs-hop-name": "A hop catalog value needs a name.",
}
def editor_of(fields: dict[str, list[str]]) -> str:
    editor = _text(fields, "editor")
    if editor in {"systems", "catalog"}:
        return editor
    return ""


def safe_return(value: str, default: str) -> str:
    text = str(value or "").strip()
    if not text.startswith("/") or text.startswith("//"):
        return default
    if "\\" in text or "://" in text:
        return default
    if text.split("?", 1)[0] not in {"/curate", "/build"}:
        return default
    return text


def post_catalog(app, fields, *, page_path: str, default_return: str) -> str | None:
    editor = editor_of(fields)
    if not editor:
        return None
    action = _text(fields, "action")
    if action == "back":
        if _text(fields, "stage"):
            return _location(
                page_path,
                fields,
                stage=None,
                reason=None,
                named_move_id=None,
                named_move_search=None,
                settled="1",
            )
        return safe_return(_text(fields, "return_to"), default_return)
    if action == "save_system" and editor == "systems":
        return _save_system(app, fields, page_path, default_return)
    if action == "add_member" and editor == "systems":
        return _add_member(app, fields, page_path)
    if action == "save_and_accept" and _text(fields, "stage") == "accept":
        return _accept_member(app, fields, page_path)
    if action == "save_placement" and editor == "systems":
        return _curate_member(app, fields, page_path)
    if action == "rename_hop" and editor == "catalog":
        return _rename_hop(app, fields, page_path, default_return)
    if action == "rename_fixed":
        return _location(page_path, fields, reason="fixed-list", settled="1")
    return None


def render_window(app, fields, *, page_path: str, default_return: str) -> str:
    editor = editor_of(fields)
    if not editor:
        return ""
    if not _text(fields, "return_to"):
        fields = {key: list(value) for key, value in fields.items()}
        fields["return_to"] = [default_return]
    index = _open_index(app)
    try:
        if editor == "systems":
            body = _systems_body(app, fields, page_path, index)
            title = "Systems"
        else:
            body = _catalog_body(app.store, fields, page_path)
            title = "Hop catalog"
    finally:
        if index is not None:
            index.close()
    state = "is-settled" if _text(fields, "settled") == "1" else "is-open"
    from flask import render_template

    return render_template("catalog_window.html", state=state, body=body)


def _systems_body(app, fields, page_path: str, index) -> str:
    stage = _text(fields, "stage")
    if stage == "accept":
        return _accept_body(fields, page_path, index)
    if stage == "curate":
        return _member_curate_body(app, fields, page_path, index)
    return _system_form(app, fields, page_path, index)


def _system_form(app, fields, page_path: str, index) -> str:
    members = _members(fields)
    hidden = _hiddens(
        fields,
        drop=(
            "stage",
            "reason",
            "member_video",
            "member_title",
            "member_start",
            "member_index",
            "member_kind",
            "named_move_id",
            "named_move_search",
        ),
    )
    names = []
    for member in members:
        node = app.store.enrichment_node(member)
        label = node.name if node is not None else member
        names.append(f"<li>{escape(label)}</li>")
    listed = "<ul>" + "".join(names) + "</ul>" if names else "<p>None yet.</p>"
    reason = _reason(fields)
    search = _member_search(fields, page_path)
    candidates = _candidate_forms(app, fields, page_path, index)
    return (
        f'<form class="sitting" method="post" action="{escape(page_path, quote=True)}" '
        f'data-return="{escape(_return_path(fields, page_path), quote=True)}">\n'
        '<button type="submit" name="action" value="back" data-leave>Back</button>\n'
        '<h2 id="sitting-title">Systems</h2>\n'
        f"{reason}"
        '<label for="system_name">Name</label>\n'
        f'<input id="system_name" name="system_name" type="text" '
        f'value="{escape(_raw(fields, "system_name"), quote=True)}">\n'
        "<p>Named-move members</p>\n"
        f"{listed}\n"
        f"{hidden}\n"
        '<button type="submit" name="action" value="save_system" data-leave>Save</button>\n'
        "</form>\n"
        f"{search}"
        f"{candidates}"
    )


def _accept_body(fields, page_path: str, index) -> str:
    row = _member_row(index, fields) if index is not None else None
    hidden = _hiddens(fields, drop=("reason",))
    if row is not None and row.kind == "concept":
        field = (
            '<label for="concept">Concept</label>\n'
            f'<textarea id="concept" name="concept">{escape(row.concept)}</textarea>\n'
        )
    else:
        steps = row.technique_steps if row is not None else ""
        field = (
            '<label for="technique_steps">Steps</label>\n'
            f'<textarea id="technique_steps" name="technique_steps">{escape(steps)}</textarea>\n'
        )
    return (
        f'<form class="sitting" method="post" action="{escape(page_path, quote=True)}" '
        f'data-return="{escape(_return_path(fields, page_path), quote=True)}">\n'
        '<button type="submit" name="action" value="back">Back</button>\n'
        '<h2 id="sitting-title">Systems</h2>\n'
        f"{_reason(fields)}"
        "<p>Accept this member, then Curate it onto a named move.</p>\n"
        f"{field}"
        f"{hidden}\n"
        '<input type="hidden" name="stage" value="accept">\n'
        '<button type="submit" name="action" value="save_and_accept">Save and Accept</button>\n'
        "</form>\n"
    )


def _member_curate_body(app, fields, page_path: str, index) -> str:
    hidden = _hiddens(fields, drop=("reason", "named_move_search"))
    chosen = _text(fields, "named_move_id")
    node = app.store.enrichment_node(chosen) if chosen else None
    chosen_html = ""
    if node is not None and node.kind == "named move":
        chosen_html = (
            f'<p class="chosen-line">{escape(node.name)}</p>\n'
            f'<input type="hidden" name="named_move_id" value="{escape(node.id, quote=True)}">\n'
        )
    hits = _named_move_hits(app.store, fields, page_path)
    return (
        f'<form class="sitting" method="post" action="{escape(page_path, quote=True)}" '
        f'data-return="{escape(_return_path(fields, page_path), quote=True)}">\n'
        '<button type="submit" name="action" value="back">Back</button>\n'
        '<h2 id="sitting-title">Systems</h2>\n'
        f"{_reason(fields)}"
        "<p>Curate this member onto a named move.</p>\n"
        f"{chosen_html}"
        f"{hidden}\n"
        '<input type="hidden" name="stage" value="curate">\n'
        '<button type="submit" name="action" value="save_placement">Save placement</button>\n'
        "</form>\n"
        f"{_named_move_search(fields, page_path)}"
        f"{hits}"
    )


def catalog_tab_body(store, fields, *, page_path: str = "/curate") -> str:
    kind = _catalog_kind(store, fields)
    return_to = "/curate?section=catalog"
    kinds = _kind_tabs(page_path, fields, kind, in_place=True)
    listing = _kind_listing(store, fields, page_path, kind, return_to=return_to)
    return (
        '<section class="panel catalog-home">\n'
        "<h2>Hop catalog</h2>\n"
        '<p class="kind-row">' + " ".join(kinds) + "</p>\n"
        f"{listing}"
        "</section>\n"
    )


def _catalog_body(store, fields, page_path: str) -> str:
    kind = _catalog_kind(store, fields)
    node = _catalog_node(store, fields, kind)
    kinds = _kind_tabs(page_path, fields, kind, in_place=False)
    listing = _kind_listing(store, fields, page_path, kind, return_to=None)
    if kind in _FIXED_KIND_VALUES:
        editor = f"<p>{escape(FIXED_LISTS)}</p>\n"
    elif node is None:
        editor = "<p>Pick a value.</p>"
    else:
        editor = (
            f'<input type="hidden" name="node" value="{escape(node.id, quote=True)}">\n'
            '<label for="hop_name">Name</label>\n'
            f'<input id="hop_name" name="hop_name" type="text" '
            f'value="{escape(node.name, quote=True)}">\n'
            '<button type="submit" name="action" value="rename_hop" data-leave>Save</button>\n'
        )
    hidden = _hiddens(fields, drop=("reason", "hop_name", "node"))
    return (
        f'<form class="sitting" method="post" action="{escape(page_path, quote=True)}" '
        f'data-return="{escape(_return_path(fields, page_path), quote=True)}">\n'
        '<button type="submit" name="action" value="back" data-leave>Back</button>\n'
        '<h2 id="sitting-title">Hop catalog</h2>\n'
        f"{_reason(fields)}"
        '<p class="kind-row">' + " ".join(kinds) + "</p>\n"
        f"{listing}"
        f"{editor}"
        f"{hidden}\n"
        '<input type="hidden" name="editor" value="catalog">\n'
        "</form>\n"
    )


def _kind_tabs(page_path: str, fields, kind: str, *, in_place: bool) -> list[str]:
    kinds = []
    for key, label in _KINDS:
        if in_place:
            href = page_path + "?" + urlencode({"section": "catalog", "kind": key})
        else:
            href = _location(
                page_path, fields, kind=key, node=None, reason=None, settled=None
            )
        current = ' aria-current="true"' if key == kind else ""
        kinds.append(
            f'<a href="{escape(href, quote=True)}"{current}>{escape(label)}</a>'
        )
    return kinds


def _marked(kind: str, text: str) -> str:
    column = {
        "ruleset": "ruleset",
        "occupancy": "start_occupancy",
        "position": "start_position",
        "type of move": "move_type",
        "submission": "end_position",
    }.get(kind)
    if column is None:
        return escape(text)
    return value_html(column, text)


def _kind_listing(store, fields, page_path: str, kind: str, *, return_to: str | None) -> str:
    if kind in _FIXED_KIND_VALUES:
        items = "".join(
            f"<li>{_marked(kind, item)}</li>" for item in _FIXED_KIND_VALUES[kind]
        )
        label = "Occupancy" if kind == "occupancy" else "Ruleset"
        return (
            f"<p>{escape(FIXED_LISTS)}</p>\n"
            f'<ul aria-label="{escape(label, quote=True)}">{items}</ul>\n'
        )
    rows = []
    source = fields
    if return_to is not None:
        source = {"editor": ["catalog"], "return_to": [return_to], "kind": [kind]}
    for item in _kind_nodes(store, kind):
        href = _location(
            page_path,
            source,
            kind=kind,
            node=item.id,
            reason=None,
            settled=None,
        )
        rows.append(
            f'<a href="{escape(href, quote=True)}">{_marked(kind, item.name)}</a>'
        )
    if rows:
        return '<div class="catalog-values">' + " ".join(rows) + "</div>\n"
    return '<p class="empty">No values in this hop yet.</p>\n'


def _save_system(app, fields, page_path: str, default_return: str) -> str:
    try:
        save_catalog_system(
            app.store, _text(fields, "system_name"), fields.get("member") or ()
        )
    except ValueError:
        return _location(page_path, fields, reason="needs-name", settled="1", stage=None)
    return safe_return(_text(fields, "return_to"), default_return)


def _add_member(app, fields, page_path: str) -> str:
    index = _open_index(app)
    try:
        row = _member_row(index, fields) if index is not None else None
    finally:
        if index is not None:
            index.close()
    ready = named_move_ready_for_system(app.store, row)
    if not ready:
        stage = "accept"
        if (
            row is not None
            and row.status == "reviewed"
            and row.unique_identifier
        ):
            stage = "curate"
        return _location(
            page_path,
            fields,
            stage=stage,
            reason="needs-curated",
            settled="1",
            **_member_over(row),
        )
    members = _members(fields)
    if ready not in members:
        members.append(ready)
    return _location(
        page_path,
        fields,
        member=members,
        stage=None,
        reason=None,
        settled="1",
        member_video=None,
        member_title=None,
        member_start=None,
        member_index=None,
        member_kind=None,
    )


def _accept_member(app, fields, page_path: str) -> str:
    index = _open_index(app)
    try:
        row = _member_row(index, fields) if index is not None else None
        if index is None or row is None:
            return _location(
                page_path, fields, stage="accept", reason="needs-curated", settled="1"
            )
        if row.kind == "concept":
            concept = _raw(fields, "concept") if "concept" in fields else row.concept
            index.save_and_accept(row, {"concept": concept})
        else:
            if "technique_steps" in fields:
                steps = _raw(fields, "technique_steps")
            else:
                steps = row.technique_steps
            index.save_and_accept(row, {"technique_steps": steps})
    finally:
        if index is not None:
            index.close()
    return _location(
        page_path, fields, stage="curate", reason="needs-curated", settled="1"
    )


def _curate_member(app, fields, page_path: str) -> str:
    named_move_id = _text(fields, "named_move_id")
    node = app.store.enrichment_node(named_move_id)
    index = _open_index(app)
    try:
        row = _member_row(index, fields) if index is not None else None
    finally:
        if index is not None:
            index.close()
    if (
        row is None
        or row.status != "reviewed"
        or not row.unique_identifier
        or node is None
        or node.kind != "named move"
    ):
        return _location(
            page_path, fields, stage="curate", reason="needs-curated", settled="1"
        )
    app.store.curate(row.unique_identifier, named_move_id=node.id)
    members = _members(fields)
    if node.id not in members:
        members.append(node.id)
    return _location(
        page_path,
        fields,
        member=members,
        stage=None,
        reason=None,
        named_move_id=None,
        named_move_search=None,
        settled="1",
    )


def _rename_hop(app, fields, page_path: str, default_return: str) -> str:
    index = _open_index(app)
    try:
        reason = rename_catalog_hop(
            app.store, index, _text(fields, "node"), _raw(fields, "hop_name")
        )
    finally:
        if index is not None:
            index.close()
    if not reason:
        return safe_return(_text(fields, "return_to"), default_return)
    code = "fixed-list" if reason == FIXED_LISTS else "needs-hop-name"
    return _location(page_path, fields, reason=code, settled="1")


def _member_search(fields, page_path: str) -> str:
    hidden = _hiddens(
        fields,
        drop=("member_search", "stage", "reason", "action"),
        method_get=True,
    )
    return (
        f'<form method="get" action="{escape(page_path, quote=True)}">\n'
        f"{hidden}\n"
        '<label for="member_search">Add from techniques/concepts</label>\n'
        f'<input id="member_search" type="search" name="member_search" '
        f'value="{escape(_raw(fields, "member_search"), quote=True)}">\n'
        '<button type="submit">Search</button>\n'
        "</form>\n"
    )


def _candidate_forms(app, fields, page_path: str, index) -> str:
    if index is None:
        return ""
    needle = _text(fields, "member_search").casefold()
    forms = []
    for row in index.rows():
        label = row.concept if row.kind == "concept" else (row.named_move or "Technique")
        if needle and needle not in f"{label} {row.instructor}".casefold():
            continue
        status = "accepted" if row.status == "reviewed" else "unreviewed"
        hidden = _hiddens(
            fields,
            drop=(
                "stage",
                "reason",
                "member_search",
                "named_move_search",
                "named_move_id",
                "member_video",
                "member_title",
                "member_start",
                "member_index",
                "member_kind",
            ),
        )
        forms.append(
            "<tr>"
            f"<td>{escape(label)}</td>"
            f"<td>{escape(status)}</td>"
            "<td>"
            f'<form method="post" action="{escape(page_path, quote=True)}">\n'
            f"{hidden}\n"
            f"{_member_fields(row)}\n"
            f"<span>{escape(label)}</span> "
            '<button type="submit" name="action" value="add_member">Add</button>\n'
            "</form>"
            "</td>"
            "</tr>\n"
        )
        if len(forms) == 8:
            break
    if not forms:
        return ""
    return (
        '<table class="hit-table">\n'
        "<thead><tr><th>Name</th><th>Status</th><th></th></tr></thead>\n"
        "<tbody>\n"
        + "".join(forms)
        + "</tbody>\n"
        "</table>\n"
    )


def _named_move_search(fields, page_path: str) -> str:
    hidden = _hiddens(fields, drop=("named_move_search", "reason"), method_get=True)
    return (
        f'<form method="get" action="{escape(page_path, quote=True)}">\n'
        f"{hidden}\n"
        '<input type="hidden" name="stage" value="curate">\n'
        '<input type="search" name="named_move_search" aria-label="Search named moves" '
        f'value="{escape(_raw(fields, "named_move_search"), quote=True)}">\n'
        '<button type="submit">Search</button>\n'
        "</form>\n"
    )


def _named_move_hits(store, fields, page_path: str) -> str:
    query = _text(fields, "named_move_search")
    if not query:
        return '<p class="hint">The catalog stays closed until you search.</p>'
    needle = query.casefold()
    hits = [
        node
        for node in store.enrichment_nodes()
        if node.kind == "named move" and needle in node.name.casefold()
    ]
    hits.sort(key=lambda node: node.name.casefold())
    if not hits:
        return '<p class="hint">No named move with that name.</p>'
    rows = []
    for node in hits[:8]:
        href = _location(
            page_path,
            fields,
            named_move_id=node.id,
            named_move_search=None,
            stage="curate",
            settled="1",
            reason="needs-curated",
        )
        rows.append(
            "<tr>"
            f'<td><a href="{escape(href, quote=True)}">{escape(node.name)}</a></td>'
            "</tr>"
        )
    return (
        '<table class="hit-table">\n'
        "<thead><tr><th>Named move</th></tr></thead>\n"
        "<tbody>\n"
        + "".join(rows)
        + "</tbody>\n"
        "</table>\n"
    )


def _catalog_kind(store, fields) -> str:
    requested = _text(fields, "kind")
    if requested in CATALOG_HOP_FIELDS or requested in _FIXED_KIND_VALUES:
        return requested
    node = store.enrichment_node(_text(fields, "node"))
    if node is not None and node.kind in CATALOG_HOP_FIELDS:
        return node.kind
    return "position"


def _catalog_node(store, fields, kind: str):
    node = store.enrichment_node(_text(fields, "node"))
    if node is not None and node.kind == kind:
        return node
    return None


def _kind_nodes(store, kind: str):
    nodes = [node for node in store.enrichment_nodes() if node.kind == kind]
    nodes.sort(key=lambda node: node.name.casefold())
    return nodes


def _member_over(row) -> dict:
    if row is None:
        return {}
    return {
        "member_video": row.video_file,
        "member_title": row.chapter_title,
        "member_start": _start_text(row.chapter_start),
        "member_index": str(row.array_index),
        "member_kind": row.kind,
    }


def _member_fields(row) -> str:
    values = _member_over(row)
    return "\n".join(
        f'<input type="hidden" name="{escape(key, quote=True)}" '
        f'value="{escape(value, quote=True)}">'
        for key, value in values.items()
    )


def _member_row(index, fields):
    if index is None:
        return None
    video = _text(fields, "member_video")
    title = _text(fields, "member_title")
    start_raw = _text(fields, "member_start")
    index_raw = _text(fields, "member_index")
    kind = _text(fields, "member_kind") or "technique"
    if not video or start_raw == "" or index_raw == "":
        return None
    try:
        start = float(start_raw)
        array_index = int(index_raw)
    except ValueError:
        return None
    for row in index.rows():
        if row.kind != kind or row.video_file != video or row.array_index != array_index:
            continue
        if float(row.chapter_start) != start:
            continue
        if title and row.chapter_title != title:
            continue
        return row
    return None


def _members(fields) -> list[str]:
    found = []
    for item in fields.get("member") or []:
        if item and item not in found:
            found.append(item)
    return found


def _reason(fields) -> str:
    text = _REASONS.get(_text(fields, "reason"), "")
    if not text:
        return ""
    return f'<p class="reason">{escape(text)}</p>\n'


def _return_path(fields, page_path: str) -> str:
    fallback = "/curate" if page_path == "/curate" else "/build"
    return safe_return(_text(fields, "return_to"), fallback)


def _hiddens(fields, *, drop: tuple[str, ...] = (), method_get: bool = False) -> str:
    skip = set(drop)
    parts = []
    editor = editor_of(fields)
    if editor and "editor" not in skip:
        parts.append(
            f'<input type="hidden" name="editor" value="{escape(editor, quote=True)}">'
        )
        skip.add("editor")
    for key in _PAGE_KEYS + _EDITOR_KEYS:
        if key in skip:
            continue
        for value in fields.get(key) or []:
            if value == "":
                continue
            parts.append(
                '<input type="hidden" name="'
                + escape(key, quote=True)
                + '" value="'
                + escape(value, quote=True)
                + '">'
            )
    if not method_get:
        for member in _members(fields):
            parts.append(
                f'<input type="hidden" name="member" value="{escape(member, quote=True)}">'
            )
    else:
        for member in _members(fields):
            parts.append(
                f'<input type="hidden" name="member" value="{escape(member, quote=True)}">'
            )
    return "\n".join(parts)


def _location(page_path: str, fields, **over) -> str:
    data: dict[str, list[str]] = {}
    editor = editor_of(fields)
    if editor:
        data["editor"] = [editor]
    for key in _PAGE_KEYS + _EDITOR_KEYS:
        values = [item for item in (fields.get(key) or []) if item != ""]
        if values and key != "editor":
            data[key] = values
    members = _members(fields)
    if members:
        data["member"] = members
    for key, value in over.items():
        if value is None or value == "":
            data.pop(key, None)
        elif isinstance(value, (list, tuple)):
            cleaned = [str(item) for item in value if str(item) != ""]
            if cleaned:
                data[key] = cleaned
            else:
                data.pop(key, None)
        else:
            data[key] = [str(value)]
    pairs = []
    for key in ("editor",) + _PAGE_KEYS + _EDITOR_KEYS + ("member",):
        for item in data.get(key, ()):
            pairs.append((key, item))
    encoded = urlencode(pairs)
    return page_path + (("?" + encoded) if encoded else "")


def _open_index(app):
    path = extracted_index_path()
    if path is None or not Path(path).is_file():
        return None
    return ExtractedIndex.open(
        path,
        embedder=getattr(app, "embedder", None),
        chat=getattr(app, "chat", None),
    )


def _start_text(start: float) -> str:
    return format(float(start), ".10g")


def _text(fields, name: str) -> str:
    return _raw(fields, name).strip()


def _raw(fields, name: str) -> str:
    values = fields.get(name) or [""]
    raw = values[0] if values else ""
    return raw if isinstance(raw, str) else ""
