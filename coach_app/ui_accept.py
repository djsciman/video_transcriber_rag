"""Accept job: Look for Words, then one technique or concept sitting."""

from __future__ import annotations

import html
from pathlib import Path
from urllib.parse import urlencode

from coach_app.extracted_index import ExtractedIndex
from coach_app.settings import extracted_index_path, video_root


def accept_body(fields: dict[str, list[str]], *, embedder=None) -> str:
    words = _text(fields, "words")
    rows = ()
    sitting = None
    index = _open_index(embedder)
    try:
        if index is not None and words:
            rows = index.keyword_search(words, kind="both")
        if index is not None:
            sitting = _find_row(index, fields)
    finally:
        if index is not None:
            index.close()
    hint = _text(fields, "hint") == "1"
    return (
        '<div class="accept-frame">\n'
        + _queue_section(words, rows, dimmed=sitting is not None, hint=hint)
        + _window(words, sitting)
        + f"<script>{_SITTING_SCRIPT}</script>\n"
        + "</div>\n"
    )


def post_accept(fields: dict[str, list[str]], *, embedder=None) -> str:
    words = _text(fields, "words")
    action = _text(fields, "action")
    index = _open_index(embedder)
    try:
        row = _find_row(index, fields) if index is not None else None
        if index is None or row is None or action == "back":
            return _list_path(words, row)
        edits = _edits(row, fields)
        if action == "save":
            index.save(row, edits)
            return _sitting_path(words, row)
        if action == "save_and_accept":
            write_back = row.kind == "concept" and _text(fields, "write_back") == "yes"
            index.save_and_accept(
                row,
                edits,
                write_back_corpus=write_back,
                corpus_root=_corpus_root() if write_back else None,
            )
            return _list_path(words, row, hint=True)
        return _list_path(words, row)
    finally:
        if index is not None:
            index.close()


def _look_for(words: str) -> str:
    return (
        '<form method="get" action="/accept">\n'
        '<label for="words">Look for</label>\n'
        f'<input id="words" name="words" type="text" value="{html.escape(words, quote=True)}">\n'
        '<button type="submit">Words</button>\n'
        "</form>\n"
    )


def _queue_section(words: str, rows, *, dimmed: bool, hint: bool) -> str:
    classes = "panel sheet-behind" if dimmed else "panel"
    inert = " inert" if dimmed else ""
    hint_line = _next_step() if hint else ""
    return (
        f'<section class="{classes}" id="accept-queue"{inert}>\n'
        "<h2>Accept</h2>\n"
        f"{hint_line}"
        f"{_look_for(words)}\n"
        f"{_queue(words, rows)}\n"
        "</section>\n"
    )


def _window(words: str, row) -> str:
    if row is None:
        return ""
    back = html.escape(_list_path(words, row), quote=True)
    hidden = _hidden(_identity_query(words, row))
    if row.kind == "concept":
        title = row.concept or "Concept"
        field = _concept_field(row.concept)
    else:
        title = row.named_move or "Technique"
        field = _steps_field(row.technique_steps)
    return (
        '<aside class="detail-window is-open" role="dialog" aria-labelledby="sitting-title">\n'
        f'<form class="sitting" method="post" action="/accept" data-return="{back}">\n'
        '<button type="submit" name="action" value="back" data-leave>Back</button>\n'
        f'<h2 id="sitting-title">{html.escape(title)}</h2>\n'
        f"{_next_step()}"
        f"{field}"
        f"{hidden}"
        '<button type="submit" name="action" value="save">Save</button>\n'
        '<button type="submit" name="action" value="save_and_accept" data-leave>'
        "Save and Accept</button>\n"
        "</form>\n"
        "</aside>\n"
    )


def _steps_field(steps: str) -> str:
    return (
        '<label for="technique_steps">Steps</label>\n'
        f'<textarea id="technique_steps" name="technique_steps">{html.escape(steps)}</textarea>\n'
    )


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
    return {"technique_steps": _raw(fields, "technique_steps")}


def _corpus_root():
    root = video_root()
    if not root:
        return None
    path = Path(root)
    if not path.is_dir():
        return None
    return path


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


def _list_path(words: str, row=None, *, hint: bool = False) -> str:
    params: dict[str, str] = {}
    if words:
        params["words"] = words
    if hint:
        params["hint"] = "1"
    location = "/accept"
    if params:
        location += "?" + urlencode(params)
    if row is not None:
        location += "#" + _opener_id(row)
    return location


def _sitting_path(words: str, row) -> str:
    return "/accept?" + urlencode(_identity_query(words, row))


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


def _queue(words: str, rows) -> str:
    if not words:
        return '<p class="empty">Look for words to see matching techniques and concepts.</p>'
    if not rows:
        return '<p class="empty">No matching techniques or concepts.</p>'
    items = []
    for row in rows:
        href = "/accept?" + urlencode(_identity_query(words, row))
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


def _identity_query(words: str, row) -> dict[str, str]:
    return {
        "words": words,
        "kind": row.kind,
        "video_file": row.video_file,
        "chapter_title": row.chapter_title,
        "chapter_start": _start_text(row.chapter_start),
        "array_index": str(row.array_index),
    }


def _opener_id(row) -> str:
    start = _start_text(row.chapter_start).replace(".", "-")
    return f"opener-{row.kind}-{start}-{row.array_index}"


def _start_text(start: float) -> str:
    return format(float(start), ".10g")


def _open_index(embedder=None):
    path = extracted_index_path()
    if path is None or not path.is_file():
        return None
    return ExtractedIndex.open(path, embedder=embedder)


def _text(fields: dict[str, list[str]], name: str) -> str:
    return _raw(fields, name).strip()


def _raw(fields: dict[str, list[str]], name: str) -> str:
    values = fields.get(name) or [""]
    raw = values[0] if values else ""
    return raw if isinstance(raw, str) else ""
