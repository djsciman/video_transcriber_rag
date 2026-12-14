"""Build a unit: phase tabs, briefing, the finder, Design, Draft, Print, and the catalog."""

from __future__ import annotations

import html
from urllib.parse import urlencode

from coach_app.app import Screen, add_screen, render_shell
from coach_app.briefing import brief_topic
from coach_app.store import CuratedStore, Topic
from coach_app.topics import open_topic, remove_topic
from coach_app.ui_briefing import _STYLE, _advisor, _memo
from coach_app.ui_catalog import editor_of, post_catalog, render_window
from coach_app.ui_design import apply_build_design, build_design_panel
from coach_app.ui_print import build_print_panel
from coach_app.ui_sheet import apply_build_draft, build_draft_panel
from coach_app.ui_finder import catalog_browser
from coach_app.topics import welcome_other_ruleset
from coach_app.ui_topics import _ensure_unit, _other_ruleset_panel

_PHASES = (
    ("briefing", "Briefing"),
    ("finder", "Finder"),
    ("design", "Design"),
    ("draft", "Draft"),
    ("print", "Print"),
)

_PHASE_TAB_KEY_SCRIPT = """
<script>
(function () {
  var list = document.querySelector('[aria-label="Build phases"]');
  if (!list) return;
  list.addEventListener("keydown", function (event) {
    var tabs = Array.prototype.slice.call(list.querySelectorAll('[role="tab"]'));
    var index = tabs.indexOf(document.activeElement);
    if (index < 0) return;
    var key = event.key;
    var next = null;
    if (key === "ArrowRight" || key === "ArrowDown") {
      next = tabs[(index + 1) % tabs.length];
    } else if (key === "ArrowLeft" || key === "ArrowUp") {
      next = tabs[(index - 1 + tabs.length) % tabs.length];
    } else if (key === "Tab") {
      if (event.shiftKey && index === 0) return;
      if (!event.shiftKey && index === tabs.length - 1) return;
      next = event.shiftKey
        ? tabs[(index - 1 + tabs.length) % tabs.length]
        : tabs[(index + 1) % tabs.length];
    }
    if (!next) return;
    event.preventDefault();
    next.focus();
    if (key !== "Tab" && next.href) window.location.assign(next.href);
  });
})();
</script>
"""


def _first(fields: dict[str, list[str]], key: str) -> str:
    values = fields.get(key) or [""]
    return values[0] if values else ""


def _selected_phase(fields: dict[str, list[str]]) -> str:
    phase = _first(fields, "phase")
    known = {item[0] for item in _PHASES}
    if phase in known:
        return phase
    return "briefing"


def _phase_href(phase: str, name: str, ruleset: str) -> str:
    query = {"phase": phase}
    if name:
        query["name"] = name
        query["ruleset"] = ruleset
    return "/build?" + urlencode(query)


def _phase_tabs(selected: str, name: str = "", ruleset: str = "") -> str:
    links = []
    for phase, label in _PHASES:
        href = _phase_href(phase, name, ruleset)
        current = ' aria-current="page"' if phase == selected else ""
        links.append(
            f'<a role="tab" href="{html.escape(href, quote=True)}"{current}>'
            f"{html.escape(label)}</a>"
        )
    return (
        '<div class="job-tabs" role="tablist" aria-label="Build phases">\n'
        + "\n".join(links)
        + "\n</div>\n"
        + _PHASE_TAB_KEY_SCRIPT
    )


def _topic_list(store: CuratedStore) -> str:
    topics = store.topics()
    if not topics:
        return '<p class="empty">No topics yet. Open a kept name plus gi or no-gi.</p>\n'
    items = []
    for topic in topics:
        href = _phase_href("briefing", topic.name, topic.ruleset)
        items.append(
            '<a class="row" href="'
            + html.escape(href, quote=True)
            + '"><h4>'
            + html.escape(topic.name)
            + f" ({html.escape(topic.ruleset)})</h4></a>"
        )
    return '<div class="row-list">\n' + "\n".join(items) + "\n</div>\n"


def _open_form() -> str:
    return (
        '<form class="find-well topic-strip" method="post" action="/build">\n'
        '<h2 class="find-title">Open a topic</h2>\n'
        '<div class="look">\n'
        '<label class="visually-hidden" for="topic_name">Topic name</label>\n'
        '<input id="topic_name" name="name" type="text" placeholder="Topic name">\n'
        '<div class="modes" role="group" aria-label="Topic ruleset">\n'
        '<label class="choice"><input type="radio" name="ruleset" value="gi"> gi</label>\n'
        '<label class="choice"><input type="radio" name="ruleset" value="no-gi"> no-gi</label>\n'
        "</div>\n"
        '<button class="find" type="submit">Open</button>\n'
        "</div>\n"
        "</form>\n"
    )


def _topic_identity(topic: Topic) -> str:
    return (
        f"<p>{html.escape(topic.name)} ({html.escape(topic.ruleset)})</p>\n"
        '<form method="post" action="/build">\n'
        f'<input type="hidden" name="name" value="{html.escape(topic.name, quote=True)}">\n'
        f'<input type="hidden" name="ruleset" value="{html.escape(topic.ruleset, quote=True)}">\n'
        '<input type="hidden" name="remove" value="1">\n'
        '<button type="submit">Remove</button>\n'
        "</form>\n"
    )


def _briefing_panel(store: CuratedStore, topic: Topic) -> str:
    memo = brief_topic(store, topic.name, topic.ruleset, _advisor(store))
    if memo is None:
        return '<p class="empty">That topic is not open.</p>\n'
    return (
        f"<style>{_STYLE}</style>\n"
        + _memo(store, topic, memo)
        + _other_ruleset_panel(store, topic)
    )


def _phase_panel(app, topic: Topic, phase: str, fields: dict[str, list[str]]) -> str:
    store = app.store
    if phase == "briefing":
        return _briefing_panel(store, topic)
    if phase == "finder":
        return catalog_browser(
            app,
            hidden={"next": _phase_href("finder", topic.name, topic.ruleset)},
        )
    if phase == "design":
        return build_design_panel(app, topic, focus=_first(fields, "focus"))
    if phase == "draft":
        return build_draft_panel(app, topic, fields)
    if phase == "print":
        return build_print_panel(app, topic)
    return f'<section id="{html.escape(phase, quote=True)}"></section>\n'


def _catalog_links(phase: str, name: str, ruleset: str) -> str:
    systems = _editor_href(phase, name, ruleset, "systems")
    catalog = _editor_href(phase, name, ruleset, "catalog")
    custom = "/build?view=custom"
    history = "/build?view=history"
    return (
        '<p class="catalog-open">\n'
        f'<a href="{html.escape(systems, quote=True)}">Systems</a>\n'
        f'<a href="{html.escape(catalog, quote=True)}">Hop catalog</a>\n'
        f'<a href="{html.escape(custom, quote=True)}">Custom</a>\n'
        f'<a href="{html.escape(history, quote=True)}">Unit history</a>\n'
        "</p>\n"
    )


def _editor_href(phase: str, name: str, ruleset: str, editor: str) -> str:
    return_to = _phase_href(phase, name, ruleset)
    query = {"phase": phase, "editor": editor, "return_to": return_to}
    if name:
        query["name"] = name
        query["ruleset"] = ruleset
    return "/build?" + urlencode(query)


def _library_panel(app, fields: dict[str, list[str]], topic: Topic | None) -> str:
    from coach_app.ui_library import custom_body, history_body

    view = _first(fields, "view")
    if view == "history":
        body = history_body(app.store, fields)
    else:
        body = custom_body(app)
    if topic is None:
        return body
    return _topic_identity(topic) + body


def render_build(app, fields: dict[str, list[str]]) -> str:
    store = app.store
    phase = _selected_phase(fields)
    topic = store.topic(_first(fields, "name"), _first(fields, "ruleset"))
    name = topic.name if topic is not None else ""
    ruleset = topic.ruleset if topic is not None else ""
    view = _first(fields, "view")
    if view in {"custom", "history"}:
        tabs = _phase_tabs("", name, ruleset)
        panel = _library_panel(app, fields, topic)
    elif topic is None:
        tabs = _phase_tabs(phase)
        finder = ""
        if phase == "finder":
            finder = catalog_browser(app, hidden={"next": "/build?phase=finder"})
        panel = _topic_list(store) + _open_form() + finder + _catalog_links(phase, "", "")
    else:
        tabs = _phase_tabs(phase, topic.name, topic.ruleset)
        panel = (
            _topic_identity(topic)
            + _phase_panel(app, topic, phase, fields)
            + _catalog_links(phase, topic.name, topic.ruleset)
        )
    editor = editor_of(fields)
    window = ""
    classes = "panel"
    inert = ""
    if editor:
        classes = "panel sheet-behind"
        inert = " inert"
        window = render_window(
            app,
            fields,
            page_path="/build",
            default_return=_phase_href(phase, name, ruleset),
        )
    body = (
        '<section class="panel">\n'
        "<h2>Build a unit</h2>\n"
        f"{tabs}"
        '<div class="accept-frame">\n'
        f'<section class="{classes}" id="job-sheet"{inert}>\n'
        f"{panel}"
        "</section>\n"
        f"{window}"
        "</div>\n"
        "</section>\n"
    )
    return render_shell(title="Build a unit", current="build", body=body)


def _design_post(fields: dict[str, list[str]]) -> bool:
    if _first(fields, "phase") != "design":
        return False
    if _first(fields, "action"):
        return True
    return any(_first(fields, step) for step in ("family", "position", "occupancy", "type", "end", "named move", "value"))


def submit_build(app, fields: dict[str, list[str]]) -> str:
    catalog = post_catalog(app, fields, page_path="/build", default_return="/build")
    if catalog is not None:
        return catalog
    store = app.store
    name = _first(fields, "name")
    ruleset = _first(fields, "ruleset")
    view = _first(fields, "view")
    if view == "custom":
        from coach_app.ui_library import post_custom

        return post_custom(app, fields)
    if view == "history":
        from coach_app.ui_library import post_history

        return post_history(store, fields)
    if _first(fields, "phase") == "finder":
        from coach_app.ui_finder import post_finder

        return post_finder(app, fields)
    action = _first(fields, "action")
    kept = name.rstrip(" ")
    if action == "mark":
        from coach_app.ui_curate import _mark_aside

        _mark_aside(store, fields)
        return _phase_href("briefing", kept, ruleset)
    if action in {"choose_system", "set_aside", "end_set_aside"}:
        from coach_app.ui_briefing import submit_briefing

        return submit_briefing(store, fields)
    if _first(fields, "welcome"):
        topic = store.topic(kept, ruleset)
        instructional = _first(fields, "instructional")
        if topic is not None and instructional:
            welcome_other_ruleset(
                store, topic, instructional, _first(fields, "welcome") == "yes"
            )
        return _phase_href("briefing", kept, ruleset)
    if _first(fields, "remove"):
        remove_topic(store, name, ruleset)
        return "/build"
    if _first(fields, "phase") == "draft":
        return apply_build_draft(app, fields)
    if _design_post(fields):
        return apply_build_design(store, fields)
    if _first(fields, "phase") == "print":
        topic = store.topic(name, ruleset)
        if topic is None:
            return "/build?phase=print"
        return _phase_href("print", topic.name, topic.ruleset)
    topic = open_topic(store, name, ruleset)
    if topic is None:
        return "/build"
    _ensure_unit(store, topic.name, topic.ruleset)
    return _phase_href("briefing", topic.name, topic.ruleset)


add_screen(Screen("build", "/build", "", get=render_build, post=submit_build))
