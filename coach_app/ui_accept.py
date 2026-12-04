"""Accept job: Look for Words, then one technique or concept sitting."""

from __future__ import annotations

import html
import re
from pathlib import Path
from urllib.parse import urlencode

from coach_app.extracted_index import HOP_FIELDS, HOP_WALK_FILTERS, ExtractedIndex
from coach_app.settings import extracted_index_path, video_root

_HOP_CHOICES = (
    ("start_occupancy", "Start occupancy", False),
    ("start_position", "Start position", True),
    ("move_type", "Type of move", False),
    ("end_occupancy", "End occupancy", False),
    ("end_position", "End", True),
    ("named_move", "Named move", True),
    ("ruleset", "Ruleset", False),
)
_DEFAULT_HOP = "named_move"
_NUMBERED_STEP = re.compile(r"(?:^|\s)\d+\.\s")
_NUMBER_BREAK = re.compile(r"\s+(?=\d+\.\s)")
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")


def accept_body(fields: dict[str, list[str]], *, embedder=None, chat=None) -> str:
    words = _text(fields, "words")
    find = _text(fields, "find")
    rows = ()
    sitting = None
    index = _open_index(embedder, chat)
    try:
        if index is not None and words:
            if find == "sentence":
                rows = index.sentence_find(words, kind="techniques")
            else:
                rows = index.keyword_search(words, kind="both")
        sitting = _find_row(index, fields) if index is not None else None
        siblings = ()
        options: tuple[str, ...] = ()
        playback = None
        if index is not None and sitting is not None and sitting.kind == "technique":
            siblings = index.siblings(sitting)
            options = _hop_options(index, fields)
            playback = _playback_view(index, sitting)
    finally:
        if index is not None:
            index.close()
    hint = _text(fields, "hint") == "1"
    return (
        '<div class="accept-frame">\n'
        + _queue_section(
            words, rows, dimmed=sitting is not None, hint=hint, find=find
        )
        + _window(words, sitting, fields, siblings, options, playback, find=find)
        + f"<script>{_SITTING_SCRIPT}</script>\n"
        + "</div>\n"
    )


def post_accept(fields: dict[str, list[str]], *, embedder=None, chat=None) -> str:
    words = _text(fields, "words")
    find = _text(fields, "find")
    action = _text(fields, "action")
    index = _open_index(embedder, chat)
    try:
        row = _find_row(index, fields) if index is not None else None
        if index is None or row is None or action == "back":
            return _list_path(words, row, find=find)
        if action == "add_technique" and row.kind == "technique":
            created = index.add_unreviewed_technique(row)
            return _sitting_path(words, created, fields, find=find)
        edits = _edits(row, fields)
        if action == "save":
            return_fields = fields if row.kind == "technique" else None
            index.save(row, edits)
            return _sitting_path(words, row, return_fields, find=find)
        if action in {"save_and_accept", "save_and_accept_yes"}:
            if row.kind == "concept":
                write_back = _text(fields, "write_back") == "yes"
                index.save_and_accept(
                    row,
                    edits,
                    write_back_corpus=write_back,
                    corpus_root=_corpus_root() if write_back else None,
                )
            else:
                write_corpus = action == "save_and_accept_yes"
                index.save_and_accept(row, edits, write_back_corpus=write_corpus)
            return _list_path(words, row, hint=True, find=find)
        return _list_path(words, row, find=find)
    finally:
        if index is not None:
            index.close()


def _look_for(words: str) -> str:
    return (
        '<form method="get" action="/accept">\n'
        '<label for="words">Look for</label>\n'
        f'<input id="words" name="words" type="text" value="{html.escape(words, quote=True)}">\n'
        '<button type="submit">Words</button>\n'
        '<button type="submit" name="find" value="sentence">Sentence</button>\n'
        "</form>\n"
    )


def _queue_section(words: str, rows, *, dimmed: bool, hint: bool, find: str = "") -> str:
    classes = "panel sheet-behind" if dimmed else "panel"
    inert = " inert" if dimmed else ""
    hint_line = _next_step() if hint else ""
    return (
        f'<section class="{classes}" id="accept-queue"{inert}>\n'
        "<h2>Accept</h2>\n"
        f"{hint_line}"
        f"{_look_for(words)}\n"
        f"{_queue(words, rows, find=find)}\n"
        "</section>\n"
    )


def _window(words: str, row, fields, siblings, options, playback, *, find: str = "") -> str:
    if row is None:
        return ""
    back = html.escape(_list_path(words, row, find=find), quote=True)
    hidden = _hidden(_identity_query(words, row, find=find))
    if row.kind == "concept":
        title = row.concept or "Concept"
        body = _concept_field(row.concept)
        yes = ""
    else:
        title = row.named_move or "Technique"
        steps = html.escape(_shown_steps(row))
        note = ""
        if _shown_steps(row) != row.technique_steps:
            note = (
                '<p class="step-note">Line breaks added for this sitting. '
                "Accept writes this correction to the index. "
                "Yes also writes it to the corpus.</p>\n"
            )
        body = (
            f"{_hop_fields(row, fields, options)}"
            '<label for="technique_steps">Steps</label>\n'
            f'<textarea id="technique_steps" name="technique_steps">{steps}</textarea>\n'
            f"{note}"
            f"{_siblings(words, siblings)}\n"
            f"{_playback_markup(playback)}\n"
        )
        yes = (
            '<button type="submit" name="action" value="save_and_accept_yes" data-leave>'
            "Yes</button>\n"
        )
    return (
        '<aside class="detail-window is-open" role="dialog" aria-labelledby="sitting-title">\n'
        f'<form class="sitting" method="post" action="/accept" data-return="{back}">\n'
        '<button type="submit" name="action" value="back" data-leave>Back</button>\n'
        f'<h2 id="sitting-title">{html.escape(title)}</h2>\n'
        f"{_next_step()}"
        f"{body}"
        f"{hidden}"
        '<button type="submit" name="action" value="save">Save</button>\n'
        '<button type="submit" name="action" value="save_and_accept" data-leave>'
        "Save and Accept</button>\n"
        f"{yes}"
        "</form>\n"
        "</aside>\n"
    )


def _hop_fields(row, fields, options: tuple[str, ...]) -> str:
    open_name = _open_hop(fields)
    labels = {name: label for name, label, _long in _HOP_CHOICES}
    hiddens = [
        f'<input type="hidden" name="hop" value="{html.escape(open_name, quote=True)}">'
    ]
    buttons = []
    for name, label, _long in _HOP_CHOICES:
        current = ' aria-current="true"' if name == open_name else ""
        buttons.append(
            "<button type=\"submit\" "
            f'name="hop" value="{html.escape(name, quote=True)}" '
            f'formmethod="get"{current}>{html.escape(label)}</button>'
        )
        if name == open_name:
            continue
        for value in _chosen(fields, row, name):
            hiddens.append(
                f'<input type="hidden" name="{html.escape(name, quote=True)}" '
                f'value="{html.escape(value, quote=True)}">'
            )
    long = _is_long(open_name)
    filter_box = ""
    select_id = "hop-field"
    if long:
        select_id = "hop-values"
        query = _text(fields, "hop_q")
        filter_box = (
            f'<label for="hop-field">Filter {html.escape(labels[open_name])}</label>\n'
            f'<input id="hop-field" name="hop_q" type="text" '
            f'value="{html.escape(query, quote=True)}">\n'
        )
    chosen = {value.rstrip("*") for value in _chosen(fields, row, open_name)}
    option_html = []
    for value in options:
        selected = " selected" if value.rstrip("*") in chosen else ""
        option_html.append(
            f'<option value="{html.escape(value, quote=True)}"{selected}>'
            f"{html.escape(value)}</option>"
        )
    options_markup = "\n".join(option_html)
    return (
        '<div class="hop-fields">\n'
        + "\n".join(hiddens)
        + "\n"
        + "\n".join(buttons)
        + "\n</div>\n"
        + filter_box
        + f'<select id="{select_id}" name="{html.escape(open_name, quote=True)}" '
        + 'multiple size="8">\n'
        + options_markup
        + "\n</select>\n"
        + '<button type="submit" formmethod="get">Apply</button>\n'
    )


def _siblings(words: str, siblings) -> str:
    items = []
    for row in siblings:
        if row.kind == "technique":
            href = "/accept?" + urlencode(_identity_query(words, row))
            label = row.named_move or "Technique"
            items.append(
                "<li>"
                f'<a href="{html.escape(href, quote=True)}">{html.escape(label)}</a>'
                "</li>"
            )
        else:
            items.append(f"<li>{html.escape(row.concept or 'Concept')}</li>")
    body = "\n".join(items) if items else "<li>No siblings in this chapter yet.</li>"
    return (
        "<h3>Siblings</h3>\n"
        f'<ul class="siblings">\n{body}\n</ul>\n'
        '<button type="submit" name="action" value="add_technique">Add technique</button>'
    )


def _playback_view(index, row):
    if not row.showings:
        return None
    playback = index.resolve_playback(
        row, row.showings[0], video_root=video_root() or ""
    )
    return playback, row.video_file


def _playback_markup(view) -> str:
    if view is None:
        return ""
    playback, volume = view
    stamp = _start_text(playback.speech_start)
    if playback.available:
        href = html.escape(playback.path.as_uri() + "#t=" + stamp, quote=True)
        control = f'<a id="playback" href="{href}">Playback</a>'
    else:
        control = '<button type="button" id="playback">Playback</button>'
    return (
        f"{control}\n"
        f'<p class="playback-note">{html.escape(stamp)} · {html.escape(volume)}</p>'
    )


def _shown_steps(row) -> str:
    if row.kind != "technique" or row.status == "reviewed":
        return row.technique_steps
    return _present_steps(row.technique_steps)


def _present_steps(text: str) -> str:
    if "\n" in text:
        return text
    stripped = text.strip()
    if not stripped:
        return text
    if _NUMBERED_STEP.search(stripped):
        formatted = _NUMBER_BREAK.sub("\n", stripped).strip()
    else:
        parts = [
            part.strip() for part in _SENTENCE_BREAK.split(stripped) if part.strip()
        ]
        if len(parts) <= 1:
            return text
        formatted = "\n".join(
            f"{number}. {part}" for number, part in enumerate(parts, start=1)
        )
    if formatted == stripped:
        return text
    return formatted


def _hop_options(index, fields) -> tuple[str, ...]:
    open_name = _open_hop(fields)
    filters = {}
    for name, _label, _long in _HOP_CHOICES:
        if name == open_name or name not in fields:
            continue
        values = [item.strip() for item in fields.get(name, []) if item and item.strip()]
        if values:
            filters[name] = values
    walk_filters = {
        name: values for name, values in filters.items() if name in HOP_WALK_FILTERS
    }
    matched = index.hop_walk(**walk_filters) if walk_filters else index.hop_walk()
    for name, values in filters.items():
        if name in HOP_WALK_FILTERS:
            continue
        wanted = {value.rstrip("*") for value in values}
        matched = tuple(
            item
            for item in matched
            if str(getattr(item, name) or "").rstrip("*") in wanted
        )
    chips = _chips(matched, open_name)
    if _is_long(open_name):
        needle = _text(fields, "hop_q").casefold()
        if needle:
            chips = [
                item
                for item in chips
                if needle in item.casefold() or needle in item.rstrip("*").casefold()
            ]
    return tuple(chips)


def _chips(rows, field: str) -> list[str]:
    found: dict[str, str] = {}
    for row in rows:
        raw = getattr(row, field) or ""
        if not isinstance(raw, str) or not raw:
            continue
        key = raw.rstrip("*")
        previous = found.get(key)
        if previous is None or (raw.endswith("*") and not previous.endswith("*")):
            found[key] = raw
    return [found[key] for key in sorted(found, key=str.casefold)]


def _chosen(fields, row, name: str) -> list[str]:
    if name in fields:
        return [item for item in fields.get(name, []) if isinstance(item, str) and item.strip()]
    current = getattr(row, name) or ""
    return [current] if current else []


def _open_hop(fields) -> str:
    names = {name for name, _label, _long in _HOP_CHOICES}
    raw = _last(fields, "hop")
    return raw if raw in names else _DEFAULT_HOP


def _is_long(name: str) -> bool:
    return any(item[0] == name and item[2] for item in _HOP_CHOICES)


def _concept_field(concept: str) -> str:
    return (
        '<label for="concept">Concept</label>\n'
        f'<textarea id="concept" name="concept">{html.escape(concept)}</textarea>\n'
        '<fieldset>\n'
        "<legend>Write back</legend>\n"
        '<label><input type="radio" name="write_back" value="no" checked> No</label>\n'
        '<label><input type="radio" name="write_back" value="yes"> Yes</label>\n'
        "</fieldset>\n"
    )


def _edits(row, fields: dict[str, list[str]]) -> dict[str, str]:
    if row.kind == "concept":
        return {"concept": _raw(fields, "concept")}
    edits = {"technique_steps": _raw(fields, "technique_steps")}
    for name in HOP_FIELDS:
        values: list[str] = []
        for item in fields.get(name, []):
            if isinstance(item, str) and item.strip() and item not in values:
                values.append(item)
        if len(values) == 1:
            edits[name] = values[0]
    return edits


def _corpus_root():
    root = video_root()
    if not root:
        return None
    path = Path(root)
    if not path.is_dir():
        return None
    return path


def _last(fields: dict[str, list[str]], name: str) -> str:
    values = fields.get(name) or [""]
    raw = values[-1] if values else ""
    return raw.strip() if isinstance(raw, str) else ""


def _next_step() -> str:
    return '<p class="next-step">You can Curate this row.</p>\n'


def _hidden(fields: dict[str, str]) -> str:
    parts = []
    for name, value in fields.items():
        parts.append(
            f'<input type="hidden" name="{html.escape(name, quote=True)}" '
            f'value="{html.escape(value, quote=True)}">'
        )
    return "\n".join(parts) + "\n"


def _list_path(words: str, row=None, *, hint: bool = False, find: str = "") -> str:
    params: dict[str, str] = {}
    if words:
        params["words"] = words
    if find == "sentence":
        params["find"] = "sentence"
    if hint:
        params["hint"] = "1"
    location = "/accept"
    if params:
        location += "?" + urlencode(params)
    if row is not None:
        location += "#" + _opener_id(row)
    return location


def _sitting_path(words: str, row, fields=None, *, find: str = "") -> str:
    pairs = list(_identity_query(words, row, find=find).items())
    if fields and "hop" in fields:
        pairs.append(("hop", _open_hop(fields)))
    if fields and _text(fields, "hop_q"):
        pairs.append(("hop_q", _text(fields, "hop_q")))
    if fields:
        for name in HOP_FIELDS:
            if name not in fields:
                continue
            for value in fields[name]:
                if isinstance(value, str) and value:
                    pairs.append((name, value))
    return "/accept?" + urlencode(pairs)


_SITTING_SCRIPT = """
(function () {
  var opener = (window.location.hash || "").slice(1);
  var openerRow = opener ? document.getElementById(opener) : null;
  if (openerRow && openerRow.focus) openerRow.focus();
  var form = document.querySelector(".sitting");
  if (!form) return;
  function reduced() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }
  function leaveThen(run) {
    var panel = document.querySelector(".detail-window");
    if (!panel || reduced()) {
      run();
      return;
    }
    panel.classList.remove("is-open");
    panel.classList.add("is-leaving");
    window.setTimeout(run, 220);
  }
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    var href = form.getAttribute("data-return");
    if (!href) return;
    event.preventDefault();
    leaveThen(function () { window.location.assign(href); });
  });
  form.addEventListener("submit", function (event) {
    var submitter = event.submitter;
    if (!submitter || !submitter.hasAttribute("data-leave")) return;
    if (form.getAttribute("data-leaving") === "1" || reduced()) return;
    event.preventDefault();
    form.setAttribute("data-leaving", "1");
    leaveThen(function () { form.requestSubmit(submitter); });
  });
})();
"""


def _find_row(index, fields: dict[str, list[str]]):
    video = _text(fields, "video_file")
    title = _text(fields, "chapter_title")
    start_raw = _text(fields, "chapter_start")
    index_raw = _text(fields, "array_index")
    kind = _text(fields, "kind") or "technique"
    if not video or start_raw == "" or index_raw == "":
        return None
    try:
        start = float(start_raw)
        array_index = int(index_raw)
    except ValueError:
        return None
    for row in index.rows():
        if row.kind != kind:
            continue
        if row.video_file != video or row.array_index != array_index:
            continue
        if float(row.chapter_start) != start:
            continue
        if title and row.chapter_title != title:
            continue
        return row
    return None


def _queue(words: str, rows, *, find: str = "") -> str:
    if not words:
        return '<p class="empty">Look for words to see matching techniques and concepts.</p>'
    if not rows:
        return '<p class="empty">No matching techniques or concepts.</p>'
    items = []
    for row in rows:
        href = "/accept?" + urlencode(_identity_query(words, row, find=find))
        if row.kind == "concept":
            label = row.concept or "Concept"
        else:
            label = row.named_move or row.chapter_title or "Technique"
        opener = _opener_id(row)
        items.append(
            "<li>"
            f'<a id="{html.escape(opener, quote=True)}" '
            f'href="{html.escape(href, quote=True)}">{html.escape(label)}</a>'
            "</li>"
        )
    return '<ul class="queue">\n' + "\n".join(items) + "\n</ul>"


def _identity_query(words: str, row, *, find: str = "") -> dict[str, str]:
    query = {
        "words": words,
        "kind": row.kind,
        "video_file": row.video_file,
        "chapter_title": row.chapter_title,
        "chapter_start": _start_text(row.chapter_start),
        "array_index": str(row.array_index),
    }
    if find == "sentence":
        query["find"] = "sentence"
    return query


def _opener_id(row) -> str:
    start = _start_text(row.chapter_start).replace(".", "-")
    return f"opener-{row.kind}-{start}-{row.array_index}"


def _start_text(start: float) -> str:
    return format(float(start), ".10g")


def _open_index(embedder=None, chat=None):
    path = extracted_index_path()
    if path is None or not path.is_file():
        return None
    return ExtractedIndex.open(path, embedder=embedder, chat=chat)


def _text(fields: dict[str, list[str]], name: str) -> str:
    return _raw(fields, name).strip()


def _raw(fields: dict[str, list[str]], name: str) -> str:
    values = fields.get(name) or [""]
    raw = values[0] if values else ""
    return raw if isinstance(raw, str) else ""
