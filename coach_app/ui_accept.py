"""Accept job: Look for Words, then one technique or concept sitting."""

from __future__ import annotations

import html
import re
from pathlib import Path
from urllib.parse import urlencode

from flask import render_template

from coach_app.extracted_index import HOP_FIELDS, HOP_WALK_FILTERS, ExtractedIndex
from coach_app.field_grid import (
    TECHNIQUE_GRID as _HOP_CHOICES,
    join_hop_values,
    render_technique_grid,
    split_hop_values,
)
from coach_app.settings import extracted_index_path, transcript_folder, video_root

_DEFAULT_HOP = "named_move"
_NUMBERED_STEP = re.compile(r"(?:^|\s)\d+\.\s")
_NUMBER_BREAK = re.compile(r"\s+(?=\d+\.\s)")
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")


def accept_body(
    fields: dict[str, list[str]], *, embedder=None, chat=None, partial: bool = False
) -> str:
    words = _text(fields, "words")
    find = _text(fields, "find")
    kind = _kind(fields)
    rows = ()
    sitting = None
    index = _open_index(embedder, chat)
    try:
        hop_filters = _queue_hop_filters(fields)
        if index is not None:
            rows = _matching_rows(index, words, find, kind, hop_filters, fields)
        sitting = _find_row(index, fields) if index is not None else None
        siblings = ()
        options: tuple[str, ...] = ()
        playback = None
        if index is not None and sitting is not None:
            siblings = index.siblings(sitting)
            if sitting.kind == "technique":
                options = _hop_options(index, fields)
                playback = _playback_view(index, sitting)
        find_list = _queue(
            words,
            rows,
            fields,
            find=find,
            kind=kind,
            index=index,
        )
        if partial:
            return find_list
        window = _window(words, sitting, fields, siblings, options, playback, find=find)
    finally:
        if index is not None:
            index.close()
    placeholder = (
        "A sentence, such as Marcelo butterfly sweep from the underhook"
        if find == "sentence"
        else "Words in the named move, steps, concept, instructor…"
    )
    return render_template(
        "accept_frame.html",
        section_class="panel sheet-behind" if sitting is not None else "panel",
        dimmed=sitting is not None,
        hint=_text(fields, "hint") == "1",
        words=words,
        find=find,
        placeholder=placeholder,
        find_list=find_list,
        window=window,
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
        if action == "add_technique":
            created = index.add_unreviewed_technique(row)
            return _sitting_path(words, created, fields, find=find)
        if action == "add_concept":
            created = index.add_unreviewed_concept(row)
            return _sitting_path(words, created, fields, find=find)
        edits = _edits(row, fields)
        if action == "save":
            return_fields = fields if row.kind == "technique" else None
            index.save(row, edits)
            return _sitting_path(words, row, return_fields, find=find)
        if action in {"save_and_accept", "save_and_accept_yes"}:
            if row.kind == "concept":
                write_corpus = _text(fields, "write_back") == "yes"
            else:
                write_corpus = action == "save_and_accept_yes"
            index.save_and_accept(
                row,
                edits,
                write_back_corpus=write_corpus,
                corpus_root=_corpus_root() if write_corpus else None,
            )
            return _list_path(words, row, hint=True, find=find)
        return _list_path(words, row, find=find)
    finally:
        if index is not None:
            index.close()


def _window(words: str, row, fields, siblings, options, playback, *, find: str = "") -> str:
    if row is None:
        return ""
    back = html.escape(_list_path(words, row, find=find), quote=True)
    hidden = _hidden(_identity_query(words, row, find=find))
    href_for = lambda item: "/accept?" + urlencode(
        _identity_query(words, item, find=find)
    )
    if row.kind == "concept":
        title = row.concept or "Concept"
        body = _concept_field(row.concept) + _siblings(siblings, href_for)
        yes = ""
    else:
        title = row.named_move or "Technique"
        shown = _shown_steps(row)
        note = ""
        if shown != row.technique_steps:
            note = (
                '<p class="step-note">Line breaks added for this sitting. '
                "Accept writes this correction to the index. "
                "Yes also writes it to the corpus.</p>\n"
            )
        body = (
            f"{_technique_grid(row, fields, options)}"
            f"{note}"
            f"{_siblings(siblings, href_for)}\n"
            f"{_playback_markup(playback)}\n"
        )
        yes = (
            '<button type="submit" name="action" value="save_and_accept_yes" data-leave>'
            "Yes</button>\n"
        )
    form = (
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
    )
    return render_template("catalog_window.html", state="is-open", body=form)


def _technique_grid(row, fields, options) -> str:
    chosen = {name: _chosen(fields, row, name) for name, _label, _long in _HOP_CHOICES}
    if "main_ideas" in fields:
        ideas = _raw(fields, "main_ideas")
    else:
        ideas = row.main_ideas or ""
    if "technique_steps" in fields:
        steps = _raw(fields, "technique_steps")
    else:
        steps = _shown_steps(row)
    return render_technique_grid(
        mode="index",
        open_name=_open_hop(fields),
        chosen=chosen,
        options=list(options),
        filter_query=_text(fields, "hop_q"),
        steps_name="technique_steps",
        steps_value=steps,
        ideas_value=ideas,
    )


def _siblings(siblings, href_for) -> str:
    items = []
    for row in siblings:
        if row.kind == "concept":
            label = row.concept or "Concept"
        else:
            label = row.named_move or "Technique"
        href = href_for(row)
        items.append(
            "<li>"
            f'<a href="{html.escape(href, quote=True)}">{html.escape(label)}</a>'
            "</li>"
        )
    body = "\n".join(items) if items else "<li>No siblings in this chapter yet.</li>"
    return (
        "<h3>Siblings</h3>\n"
        f'<ul class="siblings">\n{body}\n</ul>\n'
        '<button type="submit" name="action" value="add_technique">Add technique</button>\n'
        '<button type="submit" name="action" value="add_concept">Add concept</button>'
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
    return split_hop_values(getattr(row, name) or "")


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
        if "concept" not in fields:
            return {}
        return {"concept": _raw(fields, "concept")}
    edits: dict[str, str] = {}
    if "technique_steps" in fields:
        edits["technique_steps"] = _raw(fields, "technique_steps")
    if "main_ideas" in fields:
        edits["main_ideas"] = _raw(fields, "main_ideas")
    for name in HOP_FIELDS:
        values: list[str] = []
        for item in fields.get(name, []):
            if isinstance(item, str) and item.strip() and item not in values:
                values.append(item)
        if values:
            edits[name] = join_hop_values(values)
    return edits


def _corpus_root():
    folder = transcript_folder()
    if not folder:
        return None
    path = Path(folder)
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


def _queue(words: str, rows, fields, *, find: str = "", kind: str = "both", index=None) -> str:
    hop_filters = _queue_hop_filters(fields)
    unreviewed = _text(fields, "unreviewed") == "1"
    visible = [row for row in rows if not unreviewed or row.status == "unreviewed"]
    total = len(visible)
    capped = total > 40
    shown = visible[:40]
    index_note = _index_note()
    if index is None:
        empty = index_note
    elif not words and not hop_filters:
        empty = (
            "Look for words to see matching techniques and concepts. "
            + index_note
        )
    elif not shown:
        empty = "No matching techniques or concepts. " + index_note
    else:
        empty = ""
    payload = []
    for row in shown:
        if row.kind == "concept":
            label = row.concept or "Concept"
        else:
            label = row.named_move or row.chapter_title or "Technique"
        payload.append(
            {
                "opener": opener_id(row),
                "href": "/accept?" + urlencode(_identity_query(words, row, find=find)),
                "label": label,
                "kind": row.kind,
            }
        )
    chips = _hop_chip_views(fields, words, find, kind)
    return render_template(
        "find_list.html",
        rows=payload,
        empty_message=empty,
        hop_chips=chips,
        hop_browse=_hop_browse(index, fields, visible) if index is not None else "",
        hop_open=bool(hop_filters),
        kind_tools=_kind_tools(kind),
        unreviewed=unreviewed,
        queue_count=total if words or hop_filters else None,
        queue_capped=capped,
    )


def _kind(fields) -> str:
    raw = _text(fields, "kind")
    if raw in {"techniques", "concepts", "both"}:
        return raw
    return "both"


def _kind_tools(kind: str) -> list[dict[str, object]]:
    return [
        {"value": "both", "label": "All", "current": kind == "both"},
        {"value": "techniques", "label": "Techniques", "current": kind == "techniques"},
        {"value": "concepts", "label": "Concepts", "current": kind == "concepts"},
    ]


def _queue_hop_filters(fields) -> dict[str, list[str]]:
    filters: dict[str, list[str]] = {}
    for name, _label, _long in _HOP_CHOICES:
        values = [
            item.strip()
            for item in fields.get(name, [])
            if isinstance(item, str) and item.strip()
        ]
        if values:
            filters[name] = values
    return filters


def _matching_rows(index, words: str, find: str, kind: str, hop_filters, fields):
    search_kind = kind if kind in {"techniques", "concepts"} else "both"
    walked = None
    walk_filters = {
        name: values
        for name, values in hop_filters.items()
        if name in HOP_WALK_FILTERS
    }
    extra = {
        name: values
        for name, values in hop_filters.items()
        if name not in HOP_WALK_FILTERS
    }
    if walk_filters or extra:
        walked = index.hop_walk(**walk_filters) if walk_filters else index.hop_walk()
        for name, values in extra.items():
            wanted = {value.rstrip("*") for value in values}
            walked = tuple(
                item
                for item in walked
                if str(getattr(item, name) or "").rstrip("*") in wanted
            )
        if search_kind != "both":
            wanted_kind = "technique" if search_kind == "techniques" else "concept"
            walked = tuple(item for item in walked if item.kind == wanted_kind)
    if words:
        if find == "sentence":
            found = index.sentence_find(words, kind=search_kind)
        else:
            found = index.keyword_search(words, kind=search_kind)
        if walked is None:
            return found
        keys = {_row_key(item) for item in walked}
        return tuple(item for item in found if _row_key(item) in keys)
    if walked is not None:
        return walked
    return ()


def _row_key(row) -> tuple:
    return (row.kind, row.video_file, row.chapter_title, row.chapter_start, row.array_index)


def _hop_chip_views(fields, words: str, find: str, kind: str) -> list[dict[str, str]]:
    chips = []
    for name, label, _long in _HOP_CHOICES:
        values = _queue_hop_filters(fields).get(name) or []
        for value in values:
            remaining = {
                key: [item for item in items if not (key == name and item == value)]
                for key, items in _queue_hop_filters(fields).items()
            }
            remaining = {key: items for key, items in remaining.items() if items}
            query = {"words": words, "kind": kind}
            if find == "sentence":
                query["find"] = "sentence"
            for key, items in remaining.items():
                query[key] = items[0] if len(items) == 1 else items
            # urlencode with doseq for lists
            pairs = []
            for key, item in query.items():
                if isinstance(item, list):
                    pairs.extend((key, part) for part in item)
                else:
                    pairs.append((key, item))
            chips.append(
                {
                    "label": f"{label}: {value}",
                    "href": "/accept?" + urlencode(pairs),
                }
            )
    return chips


def _hop_browse(index, fields, rows) -> str:
    open_name = _open_hop(fields)
    band = rows or index.hop_walk()
    remaining = _chips(band, open_name)
    needle = _text(fields, "hop_q").casefold()
    if needle and _is_long(open_name):
        remaining = [
            item
            for item in remaining
            if needle in item.casefold() or needle in item.rstrip("*").casefold()
        ]
    remaining_total = len(remaining)
    if _is_long(open_name):
        remaining = remaining[:20]
    else:
        remaining = remaining[:40]
    field_views = []
    for name, label, _long in _HOP_CHOICES:
        count = len(_chips(band, name))
        field_views.append(
            {
                "name": name,
                "label": label,
                "count": count,
                "current": name == open_name,
            }
        )
    hiddens = [{"name": "hop", "value": open_name}]
    if _text(fields, "words"):
        hiddens.append({"name": "words", "value": _text(fields, "words")})
    find = _text(fields, "find")
    if find == "sentence":
        hiddens.append({"name": "find", "value": "sentence"})
    kind = _kind(fields)
    if kind != "both":
        hiddens.append({"name": "kind", "value": kind})
    if _text(fields, "unreviewed") == "1":
        hiddens.append({"name": "unreviewed", "value": "1"})
    for name, values in _queue_hop_filters(fields).items():
        if name == open_name:
            continue
        for value in values:
            hiddens.append({"name": name, "value": value})
    return render_template(
        "hop_browse.html",
        fields=field_views,
        long=_is_long(open_name),
        open_name=open_name,
        open_label=next(label for name, label, _long in _HOP_CHOICES if name == open_name),
        hop_q=_text(fields, "hop_q"),
        remaining=remaining,
        remaining_total=remaining_total,
        hiddens=hiddens,
    )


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


def opener_id(row) -> str:
    start = _start_text(row.chapter_start).replace(".", "-")
    return f"opener-{row.kind}-{start}-{row.array_index}"


_opener_id = opener_id


def _start_text(start: float) -> str:
    return format(float(start), ".10g")


def _index_note() -> str:
    path = extracted_index_path()
    if path is None:
        return (
            "Look for searches the extracted index in Settings, "
            "not the video root or transcript folder."
        )
    if not path.is_file():
        return (
            f"No extracted index at {path}. "
            "Look for searches that file, not the video root or transcript folder."
        )
    return (
        f"Look for searches {path}, "
        "not the video root or transcript folder."
    )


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
