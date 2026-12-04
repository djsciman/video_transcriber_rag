"""Accept job: Look for Words, then one technique sitting."""

from __future__ import annotations

import html
from urllib.parse import urlencode

from coach_app.extracted_index import ExtractedIndex
from coach_app.settings import extracted_index_path


def accept_body(fields: dict[str, list[str]], *, embedder=None, chat=None) -> str:
    words = _text(fields, "words")
    find = _text(fields, "find")
    hops = _hop_filters(fields)
    rows = ()
    chips = ()
    sitting = None
    index = _open_index(embedder, chat)
    try:
        if index is not None:
            chips = _hop_chips(index)
            rows = _matching_rows(index, words, find, hops)
            sitting = _find_technique(index, fields)
    finally:
        if index is not None:
            index.close()
    hint = _text(fields, "hint") == "1"
    return (
        '<div class="accept-frame">\n'
        + _queue_section(
            words,
            rows,
            chips=chips,
            dimmed=sitting is not None,
            hint=hint,
            searching=_searching(words, find, hops),
            find=find,
            hops=hops,
        )
        + _window(words, sitting, find=find, hops=hops)
        + f"<script>{_SITTING_SCRIPT}</script>\n"
        + "</div>\n"
    )


def post_accept(fields: dict[str, list[str]], *, embedder=None, chat=None) -> str:
    words = _text(fields, "words")
    find = _text(fields, "find")
    hops = _hop_filters(fields)
    action = _text(fields, "action")
    index = _open_index(embedder, chat)
    try:
        row = _find_technique(index, fields) if index is not None else None
        if index is None or row is None or action == "back":
            return _list_path(words, row, find=find, hops=hops)
        edits = {"technique_steps": _raw(fields, "technique_steps")}
        if action == "save":
            index.save(row, edits)
            return _sitting_path(words, row, find=find, hops=hops)
        if action == "save_and_accept":
            index.save_and_accept(row, edits)
            return _list_path(words, row, hint=True, find=find, hops=hops)
        return _list_path(words, row, find=find, hops=hops)
    finally:
        if index is not None:
            index.close()


def _matching_rows(index, words: str, find: str, hops: dict[str, str]):
    if find == "sentence" and words:
        return tuple(
            row
            for row in index.sentence_find(words, kind="techniques")
            if row.kind == "technique"
        )
    if hops and find != "words":
        return index.hop_walk(**hops)
    if words:
        return index.keyword_search(words, kind="techniques")
    return ()


def _searching(words: str, find: str, hops: dict[str, str]) -> bool:
    if find == "sentence":
        return bool(words)
    return bool(words) or bool(hops)


def _look_for(words: str, chips) -> str:
    chip_html = "\n".join(
        f'<a href="{html.escape(href, quote=True)}">{html.escape(label)}</a>'
        for href, label in chips
    )
    return (
        '<form method="get" action="/accept">\n'
        '<label for="words">Look for</label>\n'
        f'<input id="words" name="words" type="text" value="{html.escape(words, quote=True)}">\n'
        '<button type="submit" name="find" value="words">Words</button>\n'
        '<button type="submit" name="find" value="sentence">Sentence</button>\n'
        "</form>\n"
        f'<div class="hop-chips">\n{chip_html}\n</div>\n'
    )


def _queue_section(
    words: str,
    rows,
    *,
    chips,
    dimmed: bool,
    hint: bool,
    searching: bool,
    find: str = "",
    hops: dict[str, str] | None = None,
) -> str:
    classes = "panel sheet-behind" if dimmed else "panel"
    inert = " inert" if dimmed else ""
    hint_line = _next_step() if hint else ""
    return (
        f'<section class="{classes}" id="accept-queue"{inert}>\n'
        "<h2>Accept</h2>\n"
        f"{hint_line}"
        f"{_look_for(words, chips)}\n"
        f"{_queue(words, rows, searching=searching, find=find, hops=hops)}\n"
        "</section>\n"
    )


def _window(words: str, row, *, find: str = "", hops: dict[str, str] | None = None) -> str:
    if row is None:
        return ""
    back = html.escape(_list_path(words, row, find=find, hops=hops), quote=True)
    steps = html.escape(row.technique_steps)
    hidden = _hidden(_identity_query(words, row, find=find, hops=hops))
    return (
        '<aside class="detail-window is-open" role="dialog" aria-labelledby="sitting-title">\n'
        f'<form class="sitting" method="post" action="/accept" data-return="{back}">\n'
        '<button type="submit" name="action" value="back" data-leave>Back</button>\n'
        f'<h2 id="sitting-title">{html.escape(row.named_move or "Technique")}</h2>\n'
        f"{_next_step()}"
        '<label for="technique_steps">Steps</label>\n'
        f'<textarea id="technique_steps" name="technique_steps">{steps}</textarea>\n'
        f"{hidden}"
        '<button type="submit" name="action" value="save">Save</button>\n'
        '<button type="submit" name="action" value="save_and_accept" data-leave>'
        "Save and Accept</button>\n"
        "</form>\n"
        "</aside>\n"
    )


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


def _list_path(
    words: str,
    row=None,
    *,
    hint: bool = False,
    find: str = "",
    hops: dict[str, str] | None = None,
) -> str:
    params: dict[str, str] = {}
    if words:
        params["words"] = words
    if find:
        params["find"] = find
    if hops:
        params.update(hops)
    if hint:
        params["hint"] = "1"
    location = "/accept"
    if params:
        location += "?" + urlencode(params)
    if row is not None:
        location += "#" + _opener_id(row)
    return location


def _sitting_path(
    words: str,
    row,
    *,
    find: str = "",
    hops: dict[str, str] | None = None,
) -> str:
    return "/accept?" + urlencode(_identity_query(words, row, find=find, hops=hops))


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


def _find_technique(index, fields: dict[str, list[str]]):
    video = _text(fields, "video_file")
    title = _text(fields, "chapter_title")
    start_raw = _text(fields, "chapter_start")
    index_raw = _text(fields, "array_index")
    if not video or start_raw == "" or index_raw == "":
        return None
    try:
        start = float(start_raw)
        array_index = int(index_raw)
    except ValueError:
        return None
    for row in index.rows():
        if row.kind != "technique":
            continue
        if row.video_file != video or row.array_index != array_index:
            continue
        if float(row.chapter_start) != start:
            continue
        if title and row.chapter_title != title:
            continue
        return row
    return None


def _queue(
    words: str,
    rows,
    *,
    searching: bool,
    find: str = "",
    hops: dict[str, str] | None = None,
) -> str:
    if not searching:
        return '<p class="empty">Look for words to see matching techniques.</p>'
    if not rows:
        return '<p class="empty">No matching techniques.</p>'
    items = []
    for row in rows:
        href = "/accept?" + urlencode(
            _identity_query(words, row, find=find, hops=hops)
        )
        label = row.named_move or row.chapter_title or "Technique"
        opener = _opener_id(row)
        items.append(
            "<li>"
            f'<a id="{html.escape(opener, quote=True)}" '
            f'href="{html.escape(href, quote=True)}">{html.escape(label)}</a>'
            "</li>"
        )
    return '<ul class="queue">\n' + "\n".join(items) + "\n</ul>"


def _identity_query(
    words: str,
    row,
    *,
    find: str = "",
    hops: dict[str, str] | None = None,
) -> dict[str, str]:
    query = {
        "video_file": row.video_file,
        "chapter_title": row.chapter_title,
        "chapter_start": _start_text(row.chapter_start),
        "array_index": str(row.array_index),
    }
    if words:
        query["words"] = words
    if find:
        query["find"] = find
    if hops:
        query.update(hops)
    return query


def _hop_filters(fields: dict[str, list[str]]) -> dict[str, str]:
    filters = {}
    for name in (
        "start_occupancy",
        "start_position",
        "move_type",
        "end_occupancy",
        "end_position",
        "named_move",
        "instructor",
    ):
        value = _text(fields, name)
        if value:
            filters[name] = value
    return filters


def _hop_chips(index) -> tuple[tuple[str, str], ...]:
    rows = index.hop_walk()
    chips = []
    for field in ("start_occupancy", "move_type"):
        seen: list[str] = []
        for row in rows:
            value = getattr(row, field)
            if not isinstance(value, str):
                continue
            chip = value.rstrip("*")
            if chip and chip not in seen:
                seen.append(chip)
        for chip in seen:
            chips.append(("/accept?" + urlencode({field: chip}), chip))
    return tuple(chips)


def _opener_id(row) -> str:
    start = _start_text(row.chapter_start).replace(".", "-")
    return f"opener-{start}-{row.array_index}"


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
