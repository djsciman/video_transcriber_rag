"""Finder screen: browse, search, and organize the live enrichment catalog."""

from __future__ import annotations

import html

from coach_app.app import render_shell
from coach_app.library import search_library
from coach_app.placement import put_catalog_system
from coach_app.store import CuratedStore, EnrichmentNode

_FAMILY_ORDER = (
    "standing",
    "guard",
    "leg-entanglement",
    "passing",
    "pin",
    "turtle",
    "back",
    "other",
)
_STYLE = """
<style>
.finder-layout { display: grid; grid-template-columns: 1fr 1fr; gap: 0.7rem; }
.row-form { margin: 0 0 0.2rem; }
.row-form button {
  width: 100%;
  text-align: left;
  display: flex;
  justify-content: space-between;
  gap: 0.5rem;
}
.row-form button.on { background: var(--inner-bg); color: var(--inner-ink); }
.family {
  font-size: 0.68rem;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--muted);
  padding: 0.45rem 0 0.15rem;
}
.leaf, .cite {
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 0.5rem 0.6rem;
  margin: 0.35rem 0;
  background: var(--surface);
}
[role="treeitem"]:focus { outline: 2px solid var(--accent); outline-offset: 2px; }
.cite { border-style: dashed; }
.xref { color: var(--muted); font-size: 0.8rem; margin: 0.2rem 0 0; }
.count { color: var(--muted); font-size: 0.78rem; }
</style>
"""


class _Target:
    def __init__(self, action: str = "/build", hidden: dict[str, str] | None = None) -> None:
        self.action = action
        self.hidden = hidden or {}


def catalog_browser(app, hidden: dict[str, str] | None = None) -> str:
    """Hierarchy browse, dimensional search, and catalog edits."""
    store = app.store
    walk = app.finder_walk
    fields = {"phase": "finder"}
    if hidden:
        fields.update(hidden)
    target = _Target(action="/build", hidden=fields)
    starts = store.browse_hierarchy()
    types = store.browse_hierarchy(walk["start"]) if walk["start"] else ()
    ends = (
        store.browse_hierarchy(walk["start"], walk["type_of_move"])
        if walk["start"] and walk["type_of_move"]
        else ()
    )
    leaves = _named_moves(store, walk["start"], walk["type_of_move"], walk["end"])
    hits = _search_hits(store, walk)
    uncategorized = tuple(
        citation for citation in store.citations() if not citation.named_move_id
    )
    systems = tuple(node for node in store.enrichment_nodes() if node.kind == "system")
    return (
        _STYLE
        + _search_panel(walk, target)
        + _search_results(hits)
        + '<div id="catalog-tree" role="tree" aria-label="Catalog">\n'
        + '<div class="finder-layout">\n'
        + _starts_panel(starts, walk, target)
        + _types_panel(types, walk, target)
        + _ends_panel(ends, walk, target)
        + _leaves_panel(leaves, walk)
        + "</div>\n"
        + _FINDER_NODE_KEY_SCRIPT
        + "</div>\n"
        + _systems_panel(store, systems)
        + _uncategorized_panel(uncategorized)
        + _organize_panel(walk, target)
    )


def get_finder(app) -> str:
    return render_shell(title="Finder", current="finder", body=catalog_browser(app))


def post_finder(app, fields: dict[str, list[str]]) -> str:
    store = app.store
    action = _field(fields, "action")
    walk = app.finder_walk
    if action == "search":
        for key in ("query", "position", "sweep", "submission", "instructor", "ruleset"):
            walk[key] = _field(fields, key)
    elif action == "select_start":
        walk["start"] = _field(fields, "start")
        walk["type_of_move"] = ""
        walk["end"] = ""
    elif action == "select_type":
        walk["type_of_move"] = _field(fields, "type_of_move")
        walk["end"] = ""
    elif action == "select_end":
        walk["end"] = _field(fields, "end")
    elif action == "add":
        _add_node(store, fields)
    elif action == "rename":
        node_id = _field(fields, "node_id")
        name = _field(fields, "name")
        if node_id and name:
            store.rename_enrichment_node(node_id, name)
    elif action == "move":
        node_id = _field(fields, "node_id")
        if node_id:
            store.move_enrichment_node(
                node_id,
                start_id=_field(fields, "start_id"),
                type_of_move=_field(fields, "type_of_move"),
                end_id=_field(fields, "end_id"),
            )
    elif action == "delete":
        node_id = _field(fields, "node_id")
        if node_id:
            store.delete_enrichment_node(node_id)
    return _return_path(fields)


def _return_path(fields: dict[str, list[str]]) -> str:
    target = _field(fields, "next")
    if (
        target.startswith("/build")
        and not target.startswith("//")
        and "://" not in target
    ):
        return target
    return "/build?phase=finder"


def _add_node(store: CuratedStore, fields: dict[str, list[str]]) -> None:
    kind = _field(fields, "kind")
    name = _field(fields, "name")
    if not name:
        return
    if kind == "position":
        store.put_enrichment_node(
            EnrichmentNode(
                kind="position",
                name=name,
                family=_field(fields, "family") or "other",
            )
        )
        return
    if kind == "type of move":
        store.put_enrichment_node(EnrichmentNode(kind="type of move", name=name))
        return
    if kind == "submission":
        store.put_enrichment_node(EnrichmentNode(kind="submission", name=name))
        return
    if kind == "named move":
        store.put_enrichment_node(
            EnrichmentNode(
                kind="named move",
                name=name,
                start_id=_field(fields, "start_id"),
                type_of_move=_field(fields, "type_of_move"),
                end_id=_field(fields, "end_id"),
                ruleset=_field(fields, "ruleset") or "both",
            )
        )
        return
    if kind == "system":
        members = _member_ids(store, _field(fields, "members"))
        if len(members) >= 2:
            put_catalog_system(store, name, members)


def _member_ids(store: CuratedStore, raw: str) -> tuple[str, ...]:
    ids = []
    for part in raw.replace(";", ",").split(","):
        token = part.strip()
        if not token:
            continue
        node = store.enrichment_node(token)
        if node is None:
            node = next(
                (
                    item
                    for item in store.enrichment_nodes()
                    if item.kind == "named move" and item.name.casefold() == token.casefold()
                ),
                None,
            )
        ids.append(node.id if node is not None else token)
    return tuple(ids)


def _search_hits(store: CuratedStore, walk: dict[str, str]):
    dims = {
        key: walk.get(key, "")
        for key in ("position", "sweep", "submission", "instructor", "ruleset", "query")
    }
    if not any(dims.values()):
        return ()
    seen = set()
    hits = []
    if dims["query"] and not any(
        dims[key] for key in ("position", "sweep", "submission", "instructor", "ruleset")
    ):
        for node in store.search_enrichment(dims["query"]):
            if node.id not in seen:
                seen.add(node.id)
                hits.append(node)
    for hit in search_library(store, **dims):
        hit_id = getattr(hit, "id", "")
        if not hit_id or hit_id in seen:
            continue
        if getattr(hit, "kind", None) not in {"named move", "system"}:
            continue
        seen.add(hit_id)
        hits.append(hit)
    return tuple(hits)


def _named_moves(store: CuratedStore, start: str, type_of_move: str, end: str):
    if not (start and type_of_move and end):
        return ()
    return tuple(
        node
        for node in store.enrichment_nodes()
        if node.kind == "named move"
        and node.start_id == start
        and node.type_of_move == type_of_move
        and node.end_id == end
    )


_FINDER_NODE_KEY_SCRIPT = """
<script>
(function () {
  var tree = document.getElementById("catalog-tree");
  if (!tree) return;
  var items = Array.prototype.slice.call(tree.querySelectorAll('[role="treeitem"]'));
  items.forEach(function (item, index) {
    item.tabIndex = index === 0 ? 0 : -1;
  });
  function applyNode(item) {
    var id = item.getAttribute("data-node-id") || "";
    ["rename-id", "move-id", "delete-id"].forEach(function (field) {
      var input = document.getElementById(field);
      if (input) input.value = id;
    });
  }
  function editControl() {
    var panel = document.getElementById("organize");
    if (!panel) return null;
    return panel.querySelector("select, textarea, button, input:not([type=hidden])");
  }
  tree.addEventListener("keydown", function (event) {
    var index = items.indexOf(document.activeElement);
    if (index < 0) return;
    var key = event.key;
    var next = null;
    if (key === "ArrowDown" || key === "ArrowRight") {
      next = items[(index + 1) % items.length];
    } else if (key === "ArrowUp" || key === "ArrowLeft") {
      next = items[(index - 1 + items.length) % items.length];
    } else if (key === "Tab" && !event.shiftKey) {
      applyNode(items[index]);
      var control = editControl();
      if (!control) return;
      event.preventDefault();
      control.focus();
      return;
    }
    if (!next) return;
    event.preventDefault();
    items[index].tabIndex = -1;
    next.tabIndex = 0;
    applyNode(next);
    next.focus();
  });
})();
</script>
"""


def _hidden_markup(target: _Target) -> str:
    return "".join(
        f'<input type="hidden" name="{html.escape(key, quote=True)}" '
        f'value="{html.escape(value, quote=True)}">'
        for key, value in target.hidden.items()
    )


def _search_panel(walk: dict[str, str], target: _Target) -> str:
    dims = (
        ("position", "Position"),
        ("sweep", "Type / sweep"),
        ("submission", "Submission"),
        ("instructor", "Instructor"),
        ("ruleset", "Ruleset"),
        ("query", "Name, alias, judo, wrestling"),
    )
    inputs = []
    for key, label in dims:
        value = html.escape(walk.get(key, ""), quote=True)
        inputs.append(
            f'<label for="{key}">{html.escape(label)}</label>\n'
            f'<input id="{key}" name="{key}" type="search" value="{value}">\n'
        )
    return (
        '<section class="panel" id="search-panel">\n'
        "<h2>Search</h2>\n"
        f'<form id="search" method="post" action="{html.escape(target.action, quote=True)}">\n'
        '<input type="hidden" name="action" value="search">\n'
        + _hidden_markup(target)
        + "".join(inputs)
        + '<button type="submit">Search</button>\n'
        "</form>\n"
        "</section>\n"
    )


def _search_results(hits: tuple[EnrichmentNode, ...]) -> str:
    if not hits:
        return ""
    items = []
    for node in hits:
        detail = html.escape(node.kind)
        if node.cross_refs:
            detail += " · " + html.escape(", ".join(node.cross_refs))
        items.append(
            '<div class="leaf">'
            f'<div class="name">{_marked_node(node)}</div>'
            f'<div class="xref">{detail}</div>'
            "</div>"
        )
    return (
        '<section class="panel" id="search-results">\n'
        "<h2>Search results</h2>\n"
        + "\n".join(items)
        + "\n</section>\n"
    )


def _starts_panel(
    starts: tuple[EnrichmentNode, ...], walk: dict[str, str], target: _Target
) -> str:
    grouped: dict[str, list[EnrichmentNode]] = {}
    for node in starts:
        grouped.setdefault(node.family or "other", []).append(node)
    families = [fam for fam in _FAMILY_ORDER if fam in grouped]
    families.extend(fam for fam in grouped if fam not in _FAMILY_ORDER)
    rows = []
    for family in families:
        rows.append(f'<div class="family">{html.escape(family.replace("-", " "))}</div>')
        for node in grouped[family]:
            rows.append(
                _select_row(
                    form_id=f"start-{node.id}",
                    action="select_start",
                    fields={"start": node.id},
                    label=node.name,
                    label_html=_marked_node(node),
                    selected=walk["start"] == node.id,
                    node_id=node.id,
                    target=target,
                )
            )
    return (
        '<section class="panel" id="starts">\n'
        "<h2>Starting position</h2>\n"
        + "\n".join(rows)
        + "\n</section>\n"
    )


def _types_panel(
    types: tuple[EnrichmentNode, ...], walk: dict[str, str], target: _Target
) -> str:
    if not walk["start"]:
        body = '<p class="xref">Pick a starting position.</p>'
    else:
        body = "\n".join(
            _select_row(
                form_id=f"type-{node.id}",
                action="select_type",
                fields={"type_of_move": node.id},
                label=node.name,
                label_html=_marked_node(node),
                selected=walk["type_of_move"] == node.id,
                node_id=node.id,
                target=target,
            )
            for node in types
        )
    return (
        '<section class="panel" id="types">\n'
        "<h2>Type of move</h2>\n"
        f"{body}\n"
        "</section>\n"
    )


def _ends_panel(
    ends: tuple[EnrichmentNode, ...], walk: dict[str, str], target: _Target
) -> str:
    if not walk["type_of_move"]:
        body = '<p class="xref">Pick a type of move.</p>'
    else:
        body = "\n".join(
            _select_row(
                form_id=f"end-{node.id}",
                action="select_end",
                fields={"end": node.id},
                label=node.name,
                label_html=_marked_node(node),
                selected=walk["end"] == node.id,
                extra=node.kind,
                node_id=node.id,
                target=target,
            )
            for node in ends
        )
    return (
        '<section class="panel" id="ends">\n'
        "<h2>Ending position or submission</h2>\n"
        f"{body}\n"
        "</section>\n"
    )


def _leaves_panel(leaves: tuple[EnrichmentNode, ...], walk: dict[str, str]) -> str:
    if not walk["end"]:
        body = '<p class="xref">Pick an ending.</p>'
    else:
        cards = []
        for node in leaves:
            aliases = (
                f'<div class="xref">Also: {html.escape(", ".join(node.aliases))}</div>'
                if node.aliases
                else ""
            )
            refs = (
                f'<div class="xref">{html.escape(" · ".join(node.cross_refs))}</div>'
                if node.cross_refs
                else ""
            )
            cards.append(
                '<div class="leaf" role="treeitem" tabindex="0" '
                f'data-node-id="{html.escape(node.id, quote=True)}" '
                'aria-controls="organize">'
                f'<div class="name">{html.escape(node.name)} '
                f'<span class="count">{_marked_node_ruleset(node)}</span></div>'
                f"{aliases}{refs}"
                "</div>"
            )
        body = "\n".join(cards)
    return (
        '<section class="panel" id="named-moves">\n'
        "<h2>Named-move leaves</h2>\n"
        f"{body}\n"
        "</section>\n"
    )


def _systems_panel(store: CuratedStore, systems: tuple[EnrichmentNode, ...]) -> str:
    if systems:
        cards = []
        for node in systems:
            names = []
            for member_id in node.members:
                member = store.enrichment_node(member_id)
                names.append(member.name if member is not None else member_id)
            cards.append(
                '<div class="leaf">'
                f'<div class="name">{html.escape(node.name)}</div>'
                f'<div class="xref">{html.escape(", ".join(names))}</div>'
                "</div>"
            )
        body = "\n".join(cards)
    else:
        body = '<p class="empty">No catalog systems yet.</p>'
    return (
        '<section class="panel" id="catalog-systems">\n'
        "<h2>Catalog systems</h2>\n"
        f"{body}\n"
        "</section>\n"
    )


def _uncategorized_panel(citations) -> str:
    if citations:
        cards = []
        for citation in citations:
            cards.append(
                '<div class="cite">'
                f"<strong>{html.escape(citation.movement)}</strong> "
                '<span class="count">Uncategorized</span>'
                "</div>"
            )
        body = "\n".join(cards)
    else:
        body = '<p class="empty">No uncategorized citations.</p>'
    return (
        '<section class="panel uncat" id="uncategorized">\n'
        "<h2>Uncategorized</h2>\n"
        f"{body}\n"
        "</section>\n"
    )


def _organize_panel(walk: dict[str, str], target: _Target) -> str:
    start = html.escape(walk["start"], quote=True)
    move = html.escape(walk["type_of_move"], quote=True)
    end = html.escape(walk["end"], quote=True)
    action = html.escape(target.action, quote=True)
    hidden = _hidden_markup(target)
    return (
        '<section class="panel" id="organize">\n'
        "<h2>Organize</h2>\n"
        f'<form id="add" method="post" action="{action}">\n'
        '<input type="hidden" name="action" value="add">\n'
        f"{hidden}"
        '<label for="add-kind">Kind</label>\n'
        '<select id="add-kind" name="kind">\n'
        '<option value="position">Position</option>\n'
        '<option value="type of move">Type of move</option>\n'
        '<option value="submission">Submission</option>\n'
        '<option value="named move">Named move</option>\n'
        '<option value="system">System</option>\n'
        "</select>\n"
        '<label for="add-name">Name</label>\n'
        '<input id="add-name" name="name" type="text">\n'
        '<label for="add-members">System members</label>\n'
        '<input id="add-members" name="members" type="text">\n'
        '<label for="add-family">Family</label>\n'
        '<input id="add-family" name="family" type="text" value="guard">\n'
        '<label for="add-start">Start</label>\n'
        f'<input id="add-start" name="start_id" type="text" value="{start}">\n'
        '<label for="add-type">Type of move</label>\n'
        f'<input id="add-type" name="type_of_move" type="text" value="{move}">\n'
        '<label for="add-end">End</label>\n'
        f'<input id="add-end" name="end_id" type="text" value="{end}">\n'
        '<label for="add-ruleset">Ruleset</label>\n'
        '<input id="add-ruleset" name="ruleset" type="text" value="both">\n'
        '<button type="submit">Add</button>\n'
        "</form>\n"
        f'<form id="rename" method="post" action="{action}">\n'
        '<input type="hidden" name="action" value="rename">\n'
        f"{hidden}"
        '<label for="rename-id">Node</label>\n'
        '<input id="rename-id" name="node_id" type="text">\n'
        '<label for="rename-name">New name</label>\n'
        '<input id="rename-name" name="name" type="text">\n'
        '<button type="submit">Rename</button>\n'
        "</form>\n"
        f'<form id="move" method="post" action="{action}">\n'
        '<input type="hidden" name="action" value="move">\n'
        f"{hidden}"
        '<label for="move-id">Named move</label>\n'
        '<input id="move-id" name="node_id" type="text">\n'
        '<label for="move-start">Start</label>\n'
        f'<input id="move-start" name="start_id" type="text" value="{start}">\n'
        '<label for="move-type">Type of move</label>\n'
        f'<input id="move-type" name="type_of_move" type="text" value="{move}">\n'
        '<label for="move-end">End</label>\n'
        f'<input id="move-end" name="end_id" type="text" value="{end}">\n'
        '<button type="submit">Move named move</button>\n'
        "</form>\n"
        f'<form id="delete" method="post" action="{action}">\n'
        '<input type="hidden" name="action" value="delete">\n'
        f"{hidden}"
        '<label for="delete-id">Node</label>\n'
        '<input id="delete-id" name="node_id" type="text">\n'
        '<button type="submit">Delete</button>\n'
        "</form>\n"
        "</section>\n"
    )


def _select_row(
    *,
    form_id: str,
    action: str,
    fields: dict[str, str],
    label: str,
    selected: bool,
    node_id: str,
    target: _Target,
    extra: str = "",
    label_html: str = "",
) -> str:
    hidden = [
        f'<input type="hidden" name="action" value="{html.escape(action, quote=True)}">'
    ]
    hidden.extend(
        f'<input type="hidden" name="{html.escape(name, quote=True)}" '
        f'value="{html.escape(value, quote=True)}">'
        for name, value in fields.items()
    )
    count = (
        f'<span class="count">{html.escape(extra)}</span>' if extra else ""
    )
    on = " on" if selected else ""
    return (
        f'<form id="{html.escape(form_id, quote=True)}" class="row-form" '
        f'method="post" action="{html.escape(target.action, quote=True)}">'
        + "".join(hidden)
        + _hidden_markup(target)
        + f'<button type="submit" class="row{on}" role="treeitem" tabindex="0" '
        f'data-node-id="{html.escape(node_id, quote=True)}" '
        f'aria-controls="organize">{label_html or html.escape(label)}{count}</button>'
        "</form>"
    )


def _marked_node(node) -> str:
    from coach_app.marks import value_html

    if node.kind == "position":
        return value_html("start_position", node.name)
    if node.kind == "submission":
        return value_html("end_position", node.name)
    if node.kind == "type of move":
        return value_html("move_type", node.name)
    if node.kind == "named move":
        return html.escape(node.name)
    return html.escape(node.name)


def _marked_node_ruleset(node) -> str:
    from coach_app.marks import value_html

    return value_html("ruleset", node.ruleset or "both")


def _field(fields: dict[str, list[str]], name: str, default: str = "") -> str:
    values = fields.get(name) or [default]
    return (values[0] if values else default).strip()


