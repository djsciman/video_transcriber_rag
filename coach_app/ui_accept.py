"""Accept job: Look for Words, then one technique or concept sitting."""

from __future__ import annotations

import html
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse

from flask import render_template, request

from coach_app.citations import resolve_video_playback
from coach_app.enrichment import FIXED_OCCUPANCY, FIXED_RULESET
from coach_app.extracted_index import (
    HOP_FIELDS,
    HOP_WALK_FILTERS,
    ExtractedIndex,
    Playback,
)
from coach_app.queue_select import batch_title, parse_index_pick, pick_token, queue_edit_form
from coach_app.field_grid import (
    ADVANCED_SEARCH_HOPS,
    TECHNIQUE_GRID as _HOP_CHOICES,
    join_hop_values,
    split_hop_values,
)
from coach_app.marks import instructor_mark, menu_html, value_html
from coach_app.queue_table import apply_sort, render_queue_table
from coach_app.settings import extracted_index_path, transcript_folder, video_root

_DEFAULT_HOP = "named_move"
_NUMBERED_STEP = re.compile(r"(?:^|\s)\d+\.\s")
_NUMBER_BREAK = re.compile(r"\s+(?=\d+\.\s)")
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
_CURATED_HOPS = frozenset(
    {
        "ruleset",
        "start_occupancy",
        "end_occupancy",
        "start_position",
        "end_position",
        "move_type",
    }
)


def accept_body(
    fields: dict[str, list[str]],
    *,
    embedder=None,
    chat=None,
    store=None,
    partial: bool = False,
) -> str:
    words = _text(fields, "words")
    find = _text(fields, "find")
    kind = _kind(fields)
    rows = ()
    sitting = None
    catalog = _hop_catalog_options(store)
    index = _open_index(embedder, chat)
    try:
        hop_filters = _queue_hop_filters(fields)
        if index is not None:
            rows = _matching_rows(index, words, find, kind, hop_filters, fields)
        sittings = _find_rows(index, fields) if index is not None else ()
        sitting = sittings[0] if sittings else None
        siblings = ()
        playback = None
        if index is not None and sitting is not None:
            siblings = index.siblings(sitting)
            if len(sittings) == 1:
                playback = _playback_view(index, sitting)
        edit_hiddens = _queue_pairs(fields)
        find_list = _queue(
            words,
            rows,
            fields,
            find=find,
            kind=kind,
            index=index,
            edit_hiddens=edit_hiddens,
        )
        placeholder = (
            "A sentence, such as Marcelo butterfly sweep from the underhook"
            if find == "sentence"
            else "Words in the named move, steps, concept, instructor…"
        )
        find_panel = render_template(
            "accept_find_panel.html",
            words=words,
            find=find,
            placeholder=placeholder,
            kind=kind,
            find_list=find_list,
        )
        if partial:
            return find_panel
        window = _window(
            words,
            sittings,
            fields,
            siblings,
            playback,
            find=find,
            catalog=catalog,
        )
    finally:
        if index is not None:
            index.close()
    return render_template(
        "accept_frame.html",
        section_class="panel sheet-behind" if sitting is not None else "panel",
        dimmed=sitting is not None,
        hint=_text(fields, "hint") == "1",
        queue_edit=queue_edit_form("/accept", []),
        find_panel=find_panel,
        window=window,
    )


def post_accept(
    fields: dict[str, list[str]], *, embedder=None, chat=None, store=None
) -> str:
    del store
    words = _text(fields, "words")
    find = _text(fields, "find")
    action = _text(fields, "action")
    queue_back = _safe_queue_return(_text(fields, "return_to"), fields)
    index = _open_index(embedder, chat)
    try:
        rows = _find_rows(index, fields) if index is not None else ()
        row = rows[0] if rows else None
        if index is None or row is None or action == "back":
            return _leave_queue(queue_back, row=row)
        if action == "save":
            for item in rows:
                index.save(item, _edits(item, fields, baseline=rows[0]))
            return _sitting_path(words, rows, fields, find=find, settled="1")
        if action == "save_and_accept":
            for item in rows:
                index.save_and_accept(item, _edits(item, fields, baseline=rows[0]))
            return _sitting_path(words, rows, fields, find=find, settled="1")
        if action in {"update_corpus", "write_corpus"}:
            root = _corpus_root()
            for item in rows:
                index.save(
                    item,
                    _edits(item, fields, baseline=rows[0]),
                    write_back_corpus=True,
                    corpus_root=root,
                )
            return _sitting_path(words, rows, fields, find=find, settled="1")
        if action == "skip_corpus":
            if _text(fields, "then") == "leave":
                return _leave_queue(queue_back, row=row, hint=True)
            return _sitting_path(words, rows, fields, find=find, settled="1")
        return _leave_queue(queue_back, row=row)
    finally:
        if index is not None:
            index.close()


def _window(
    words: str,
    rows,
    fields,
    siblings,
    playback,
    *,
    find: str = "",
    catalog=None,
) -> str:
    rows = tuple(rows or ())
    if not rows:
        return ""
    row = rows[0]
    back = _queue_path(fields, row=row)
    hidden = _hidden(_identity_query(words, row, find=find))
    hidden += (
        '<input type="hidden" name="return_to" value="'
        + html.escape(_queue_path(fields), quote=True)
        + '">\n'
    )
    hidden += _pick_hiddens(rows)
    href_for = lambda item: "/accept?" + urlencode(
        _queue_pairs(fields) + [("pick", pick_token(item))]
    )
    if row.kind == "concept":
        single = row.concept or "Concept"
    else:
        single = row.named_move or "Technique"
    title = batch_title(len(rows), single)
    show_player = len(rows) == 1
    player = _player_pane(playback) if show_player else ""
    if row.kind == "concept":
        body = _concept_field(row) + _siblings(siblings, href_for)
    else:
        body = (
            f"{_technique_grid(row, fields, catalog=catalog)}"
            f"{step_note(_shown_steps(row), row.technique_steps)}"
            f"{_siblings(siblings, href_for)}\n"
        )
    form = (
        f'<form class="sitting" method="post" action="/accept" data-return="'
        f'{html.escape(back, quote=True)}">\n'
        '<div class="sitting-main">\n'
        '<button type="submit" name="action" value="back" data-leave>Back</button>\n'
        f'<h2 id="sitting-title">{html.escape(title)}</h2>\n'
        f"{_next_step()}"
        f"{body}"
        f"{hidden}"
        '<p id="sitting-status" class="save-status"></p>\n'
        f"{_stay_button('save', 'Save')}"
        f"{_stay_button('save_and_accept', 'Save and Accept')}"
        f"{_stay_button('update_corpus', 'Update Corpus')}"
        "</div>\n"
        f"{player}"
        "</form>\n"
    )
    settled = _text(fields, "settled") == "1"
    state = "is-settled" if settled else "is-open"
    if 'class="sitting-player"' in player:
        state += " wide"
    return render_template("catalog_window.html", state=state, body=form)


_ATTRIBUTE_FIELDS = _HOP_CHOICES + (
    ("instructor", "Instructor", False),
    ("instructional", "Instructional name", False),
)


def _technique_grid(row, fields=None, options=(), *, catalog=None) -> str:
    del fields, options
    ideas = row.main_ideas or ""
    steps = _shown_steps(row)
    return (
        _attribute_inputs(row, _ATTRIBUTE_FIELDS, catalog=catalog)
        + '<label for="main_ideas">Main ideas</label>\n'
        + f'<textarea id="main_ideas" name="main_ideas">{html.escape(ideas)}</textarea>\n'
        + '<label for="technique_steps">Steps</label>\n'
        + f'<textarea id="technique_steps" name="technique_steps">{html.escape(steps)}</textarea>\n'
    )


def _attribute_inputs(row, specs, *, catalog=None) -> str:
    catalog = catalog or {}
    parts = ['<fieldset class="attributes">\n', "<legend>Attributes</legend>\n"]
    for name, label, _long in specs:
        value = getattr(row, name) or ""
        if name in _CURATED_HOPS:
            parts.append(
                _hop_select(
                    name,
                    label,
                    catalog.get(name, ()),
                    split_hop_values(value),
                )
            )
            continue
        badge = instructor_mark(value) if name == "instructor" and value else ""
        parts.append(
            f'<label for="attr-{html.escape(name, quote=True)}">{html.escape(label)}</label>\n'
            f'<span class="instructor-field">{badge}'
            f'<input id="attr-{html.escape(name, quote=True)}" '
            f'name="{html.escape(name, quote=True)}" type="text" '
            f'value="{html.escape(value, quote=True)}"></span>\n'
        )
    parts.append("</fieldset>\n")
    return "".join(parts)


def _hop_select(
    name: str, label: str, options: tuple[tuple[str, str], ...], selected: list[str]
) -> str:
    """One catalog value. A blank option keeps an empty field empty."""
    current = next((item for item in selected if item), "")
    return menu_html(name, label, options, current, element_id=f"attr-{name}")


def _hop_catalog_options(store) -> dict[str, tuple[tuple[str, str], ...]]:
    positions = _catalog_choices(store, "position")
    submissions = _catalog_choices(store, "submission")
    move_types = _catalog_choices(store, "type of move")
    return {
        "ruleset": tuple((value, value) for value in FIXED_RULESET),
        "start_occupancy": tuple((value, value) for value in FIXED_OCCUPANCY),
        "end_occupancy": tuple((value, value) for value in FIXED_OCCUPANCY),
        "start_position": positions,
        "end_position": positions + submissions,
        "move_type": move_types,
    }


def _catalog_choices(store, kind: str) -> tuple[tuple[str, str], ...]:
    if store is None:
        return ()
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for node in store.enrichment_nodes():
        if node.kind != kind:
            continue
        value = str(getattr(node, "id", "") or node.name or "").strip()
        label = str(node.name or value).strip()
        if not value or value in seen:
            continue
        seen.add(value)
        found.append((value, label or value))
    found.sort(key=lambda item: item[1].casefold())
    return tuple(found)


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
    )


def _playback_view(index, row):
    if not row.video_file:
        return None
    root = video_root() or ""
    if row.showings:
        playback = index.resolve_playback(row, row.showings[0], video_root=root)
    else:
        path, speech_start, available = resolve_video_playback(
            video_root=root,
            transcript_folder=row.transcript_folder,
            video_file=row.video_file,
            speech_start=row.chapter_start,
        )
        playback = Playback(
            path=path, speech_start=speech_start, available=available
        )
    return playback, row.video_file, row.transcript_folder or ""


def _playback_markup(view) -> str:
    return _player_pane(view)


def _player_pane(view) -> str:
    if view is None:
        return ""
    playback, volume, folder = view
    stamp = _start_text(playback.speech_start)
    note = (
        f'<p class="playback-note">{html.escape(stamp)} · {html.escape(volume)}</p>\n'
    )
    if not playback.available:
        return (
            '<div class="sitting-player-pane">\n'
            '<p id="playback">Playback</p>\n'
            f"{note}"
            "</div>\n"
        )
    src = "/media?" + urlencode(
        {"video_file": volume, "transcript_folder": folder}
    )
    return (
        '<div class="sitting-player-pane">\n'
        "<p>Playback</p>\n"
        f'<video id="playback" class="sitting-player" controls playsinline '
        f'preload="metadata" data-start="{html.escape(stamp, quote=True)}" '
        f'src="{html.escape(src, quote=True)}"></video>\n'
        "<script>(function(){var v=document.getElementById('playback');"
        "if(!v)return;function go(){v.playbackRate=2;"
        "var t=Number(v.getAttribute('data-start'));"
        "if(!t)return;if(Math.abs(v.currentTime-t)>0.25)v.currentTime=t;}"
        "if(v.readyState>=1)go();else v.addEventListener('loadedmetadata',go);"
        "})();</script>\n"
        f"{note}"
        "</div>\n"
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


def _selected_first(values: list[str], chosen: list[str]) -> list[str]:
    by_key: dict[str, str] = {}
    for value in values:
        by_key.setdefault(value.rstrip("*"), value)
    ordered: list[str] = []
    seen: set[str] = set()
    for value in chosen:
        key = value.rstrip("*")
        if not key or key in seen:
            continue
        seen.add(key)
        ordered.append(by_key.get(key, value))
    rest = [value for value in values if value.rstrip("*") not in seen]
    return ordered + rest


def _chips(rows, field: str) -> list[str]:
    found: dict[str, str] = {}
    attr = "video_file" if field == "volume" else field
    for row in rows:
        raw = getattr(row, attr, "") or ""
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


def _concept_field(row) -> str:
    concept = row.concept or ""
    return (
        _attribute_inputs(
            row,
            (
                ("instructor", "Instructor", False),
                ("instructional", "Instructional name", False),
            ),
        )
        + '<label for="concept">Concept</label>\n'
        + f'<textarea id="concept" name="concept">{html.escape(concept)}</textarea>\n'
    )


def _posted_text(fields: dict[str, list[str]], name: str) -> str | None:
    if name not in fields:
        return None
    if name in HOP_FIELDS:
        values: list[str] = []
        for item in fields.get(name, []):
            if isinstance(item, str) and item.strip() and item not in values:
                values.append(item)
        return join_hop_values(values) if values else ""
    return _raw(fields, name)


def _edits(row, fields: dict[str, list[str]], *, baseline=None) -> dict[str, str]:
    source = row if baseline is None else baseline
    if row.kind == "concept":
        names = ("concept", "instructor", "instructional")
    else:
        names = HOP_FIELDS + ("technique_steps", "main_ideas", "instructor", "instructional")
    edits: dict[str, str] = {}
    for name in names:
        posted = _posted_text(fields, name)
        if posted is None:
            continue
        current = getattr(source, name) or ""
        if posted != current:
            edits[name] = posted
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


def _advanced_open(fields: dict[str, list[str]]) -> bool:
    """Advanced Search opens only from the toggle (advanced=1), never from Find or kind."""
    return _text(fields, "advanced") == "1"


def _queue_pairs(fields: dict[str, list[str]]) -> list[tuple[str, str]]:
    """Search state for the Accept queue: words, kind filter, hops, sort."""
    pairs: list[tuple[str, str]] = []
    words = _text(fields, "words")
    if words:
        pairs.append(("words", words))
    find = _text(fields, "find")
    if find == "sentence":
        pairs.append(("find", "sentence"))
    kind = _kind(fields)
    if kind != "both":
        pairs.append(("kind", kind))
    if _text(fields, "unreviewed") == "1":
        pairs.append(("unreviewed", "1"))
    if _advanced_open(fields):
        pairs.append(("advanced", "1"))
    for key in ("sort", "dir"):
        raw = _text(fields, key)
        if raw:
            pairs.append((key, raw))
    for name, _label, _long in ADVANCED_SEARCH_HOPS:
        for value in fields.get(name) or []:
            if isinstance(value, str) and value.strip():
                pairs.append((name, value))
    return pairs


def _queue_path(fields: dict[str, list[str]], *, hint: bool = False, row=None) -> str:
    pairs = list(_queue_pairs(fields))
    if hint:
        pairs.append(("hint", "1"))
    location = "/accept"
    if pairs:
        location += "?" + urlencode(pairs)
    if row is not None:
        location += "#" + _opener_id(row)
    return location


def _list_path(words: str, row=None, *, hint: bool = False, find: str = "") -> str:
    fields: dict[str, list[str]] = {}
    if words:
        fields["words"] = [words]
    if find == "sentence":
        fields["find"] = ["sentence"]
    return _queue_path(fields, hint=hint, row=row)


def _leave_queue(queue_back: str, *, row=None, hint: bool = False) -> str:
    location = queue_back or "/accept"
    if hint and "hint=" not in location:
        location += ("&" if "?" in location else "?") + "hint=1"
    if row is not None and "#" not in location:
        location += "#" + _opener_id(row)
    return location


def _safe_queue_return(value: str, fields: dict[str, list[str]]) -> str:
    text = str(value or "").strip()
    path = text.split("?", 1)[0]
    if (
        text.startswith("/")
        and not text.startswith("//")
        and "://" not in text
        and "\\" not in text
        and path in {"/accept", "/"}
    ):
        if path == "/":
            return "/accept" + text[1:]
        return text
    return _queue_path(fields)


def _ask_corpus(words: str, rows, fields, *, find: str, then: str) -> str:
    return _sitting_path(words, rows, fields, find=find, corpus="ask", then=then)


def _sitting_path(
    words: str,
    rows,
    fields=None,
    *,
    find: str = "",
    corpus: str = "",
    then: str = "",
    settled: str = "",
) -> str:
    if not isinstance(rows, (list, tuple)):
        rows = (rows,)
    source = fields or {}
    fallback: dict[str, list[str]] = {}
    if words:
        fallback["words"] = [words]
    if find == "sentence":
        fallback["find"] = ["sentence"]
    queue = _safe_queue_return(_text(source, "return_to"), fallback or source)
    pairs = [
        (key, value)
        for key, value in parse_qsl(urlparse(queue).query, keep_blank_values=True)
        if key not in {"pick", "return_to", "hint", "hop", "hop_q", "corpus", "then"}
    ]
    pairs.append(("return_to", queue.split("#", 1)[0]))
    for item in rows:
        pairs.append(("pick", pick_token(item)))
    if "hop" in source:
        pairs.append(("hop", _open_hop(source)))
    if _text(source, "hop_q"):
        pairs.append(("hop_q", _text(source, "hop_q")))
    if corpus:
        pairs.append(("corpus", corpus))
    if then:
        pairs.append(("then", then))
    if settled:
        pairs.append(("settled", settled))
    return "/accept?" + urlencode(pairs)


def _stay_button(action: str, label: str) -> str:
    return (
        f'<button type="submit" name="action" value="{html.escape(action, quote=True)}" '
        'hx-post="/accept" hx-target="#sitting-status" hx-swap="outerHTML" '
        'hx-push-url="false">'
        f"{html.escape(label)}</button>\n"
    )


def step_note(shown: str, stored: str) -> str:
    """Line breaks shown in the sitting are not in the index until Save."""
    if shown == stored:
        return ""
    return (
        '<p class="step-note">Line breaks added for this sitting. '
        "Save writes this correction to the index. "
        "It is written to the corpus file only if you update the corpus.</p>\n"
    )


def corpus_prompt(action: str, hidden: str, then: str) -> str:
    """Ask whether the saved index row should also replace the corpus slot."""
    safe_action = html.escape(action, quote=True)
    safe_then = html.escape(then or "stay", quote=True)
    return (
        '<dialog class="corpus-prompt" open>\n'
        "<p>Update the corpus JSON file for this chapter?</p>\n"
        f'<form method="post" action="{safe_action}">\n'
        f"{hidden}"
        f'<input type="hidden" name="then" value="{safe_then}">\n'
        '<button type="submit" name="action" value="write_corpus">Update the corpus</button>\n'
        '<button type="submit" name="action" value="skip_corpus">Leave the corpus</button>\n'
        "</form>\n"
        "</dialog>\n"
    )


def _pick_hiddens(rows) -> str:
    parts = []
    for row in rows:
        parts.append(
            '<input type="hidden" name="pick" value="'
            + html.escape(pick_token(row), quote=True)
            + '">'
        )
    return "\n".join(parts) + ("\n" if parts else "")


def _find_rows(index, fields: dict[str, list[str]]):
    if index is None:
        return ()
    found = []
    seen = set()
    for token in fields.get("pick") or []:
        if not isinstance(token, str) or not token.strip():
            continue
        parsed = parse_index_pick(token)
        if parsed is None:
            continue
        row = _find_row(index, parsed)
        if row is None:
            continue
        key = _row_key(row)
        if key in seen:
            continue
        seen.add(key)
        found.append(row)
    if found:
        return tuple(found)
    row = _find_row(index, fields)
    return (row,) if row is not None else ()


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
    return index.row_at(
        video_file=video,
        chapter_title=title,
        chapter_start=start,
        kind=kind,
        array_index=array_index,
    )


def _queue(
    words: str,
    rows,
    fields,
    *,
    find: str = "",
    kind: str = "both",
    index=None,
    edit_hiddens=(),
) -> str:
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
    table = render_queue_table(
        "/accept",
        fields,
        [
            {
                "row": row,
                "pick": pick_token(row),
                "opener": opener_id(row),
            }
            for row in shown
        ],
        empty_message=empty,
        return_to=_request_path("/accept"),
    )
    chips = _hop_chip_views(fields, words, find, kind)
    filter_hiddens = [
        (name, value)
        for name, _label, _long in ADVANCED_SEARCH_HOPS
        for value in (hop_filters.get(name) or [])
    ]
    return render_template(
        "find_list.html",
        empty_message=empty,
        hop_chips=chips,
        hop_browse=_hop_browse(index, fields, visible),
        hop_open=_advanced_open(fields),
        kind_tools=_kind_tools(fields, words, find, kind),
        unreviewed=unreviewed,
        queue_count=total if words or hop_filters else None,
        queue_capped=capped,
        queue_table=table,
        edit_hiddens=list(edit_hiddens),
        filter_hiddens=filter_hiddens,
    )


def _kind(fields) -> str:
    for raw in fields.get("kind") or []:
        if isinstance(raw, str) and raw in {"techniques", "concepts", "both"}:
            return raw
    return "both"


def _kind_tools(fields, words: str, find: str, kind: str) -> list[dict[str, object]]:
    del words, find
    specs = (
        ("both", "All"),
        ("techniques", "Techniques"),
        ("concepts", "Concepts"),
    )
    tools = []
    for value, label in specs:
        tools.append(
            {
                "value": value,
                "kind": {"techniques": "technique", "concepts": "concept"}.get(
                    value, "both"
                ),
                "label": label,
                "current": kind == value,
                "href": _kind_href(fields, value),
            }
        )
    return tools


def _kind_href(fields, kind_value: str) -> str:
    """Kind links keep the search, selected hops, and Advanced Search open state."""
    overrides = {key: list(value) for key, value in fields.items()}
    if kind_value == "both":
        overrides.pop("kind", None)
    else:
        overrides["kind"] = [kind_value]
    # Drop the in-drawer hop field cursor; keep advanced=1 and hop filter chips.
    overrides.pop("hop", None)
    overrides.pop("hop_q", None)
    pairs = _queue_pairs(overrides)
    if not pairs:
        return "/accept"
    return "/accept?" + urlencode(pairs)


def _queue_hop_filters(fields) -> dict[str, list[str]]:
    filters: dict[str, list[str]] = {}
    for name, _label, _long in ADVANCED_SEARCH_HOPS:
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
            return apply_sort(found, fields)
        keys = {_row_key(item) for item in walked}
        return apply_sort(
            tuple(item for item in found if _row_key(item) in keys), fields
        )
    if walked is not None:
        return apply_sort(walked, fields)
    return ()


def _row_key(row) -> tuple:
    return (row.kind, row.video_file, row.chapter_title, row.chapter_start, row.array_index)


def _hop_chip_views(fields, words: str, find: str, kind: str) -> list[dict[str, str]]:
    del words, find, kind
    chips = []
    for name, label, _long in ADVANCED_SEARCH_HOPS:
        values = _queue_hop_filters(fields).get(name) or []
        for value in values:
            overrides = {key: list(items) for key, items in fields.items()}
            overrides[name] = [
                item
                for item in (overrides.get(name) or [])
                if item != value
            ]
            if not overrides[name]:
                overrides.pop(name, None)
            pairs = _queue_pairs(overrides)
            chips.append(
                {
                    "label": f"{label}: {value}",
                    "html": f"{html.escape(label)}: {value_html(name, value)}",
                    "href": "/accept?" + urlencode(pairs) if pairs else "/accept",
                }
            )
    return chips


def hop_browse_markup(
    index,
    fields,
    rows,
    *,
    hop_choices=None,
    extra_hiddens=None,
    hop_filters=None,
) -> str:
    """Accordion hop browse used by Accept and Curate Advanced Search."""
    choices = hop_choices or ADVANCED_SEARCH_HOPS
    names = {name for name, _label, _long in choices}
    open_name = _last(fields, "hop")
    if open_name not in names:
        open_name = choices[0][0]
    long = any(name == open_name and is_long for name, _label, is_long in choices)
    selected = hop_filters if hop_filters is not None else _queue_hop_filters(fields)
    walk = {
        name: values
        for name, values in selected.items()
        if name in HOP_WALK_FILTERS
    }
    band = rows or ()
    wide = {name: values for name, values in walk.items() if name != open_name}
    chosen = list(selected.get(open_name) or [])
    # A non-empty band is already narrowed by the keyword search. An empty band
    # is the whole catalog. Either way, the open hop's own selection stays out
    # of this list so the other values remain.
    if index is not None and not band:
        remaining = list(index.hop_values(open_name, **wide))
        field_counts = index.hop_value_counts(
            (name for name, _label, _long in choices), **walk
        )
        field_counts[open_name] = index.hop_value_counts((open_name,), **wide)[open_name]
    else:
        remaining = _chips(band, open_name)
        field_counts = {
            name: len(_chips(band, name)) for name, _label, _long in choices
        }
    needle = _text(fields, "hop_q").casefold()
    if needle and long:
        remaining = [
            item
            for item in remaining
            if needle in item.casefold() or needle in item.rstrip("*").casefold()
        ]
    remaining = _selected_first(remaining, chosen)
    remaining_total = len(remaining)
    remaining = remaining[:20] if long else remaining[:40]
    picked = {value.rstrip("*") for value in chosen}
    remaining = [
        {
            "value": value,
            "html": value_html(open_name, value),
            "selected": value.rstrip("*") in picked,
        }
        for value in remaining
    ]
    field_views = [
        {
            "name": name,
            "label": label,
            "count": field_counts[name],
            "current": name == open_name,
        }
        for name, label, _long in choices
    ]
    # Selected hop chips are emitted once on the find panel outside this drawer.
    # Only the open hop-field cursor stays here so Find does not duplicate filters.
    hiddens = list(extra_hiddens or [])
    hiddens.append({"name": "hop", "value": open_name})
    open_label = next(label for name, label, _long in choices if name == open_name)
    return render_template(
        "hop_browse.html",
        fields=field_views,
        long=long,
        open_name=open_name,
        open_label=open_label,
        hop_q=_text(fields, "hop_q"),
        remaining=remaining,
        remaining_total=remaining_total,
        hiddens=hiddens,
    )


def _hop_browse(index, fields, rows) -> str:
    # words/find/kind/unreviewed/advanced already live on the outer find panel.
    # Re-emitting them here duplicates query params on every Find submit.
    # The open hop's own filter is left out of this list so its other values stay.
    catalog = rows
    if index is not None:
        selected = _queue_hop_filters(fields)
        open_name = _last(fields, "hop")
        names = {name for name, _label, _long in ADVANCED_SEARCH_HOPS}
        if open_name not in names:
            open_name = ADVANCED_SEARCH_HOPS[0][0]
        if open_name in selected:
            narrowed = {
                key: values for key, values in selected.items() if key != open_name
            }
            catalog = _matching_rows(
                index,
                _text(fields, "words"),
                _text(fields, "find"),
                _kind(fields),
                narrowed,
                fields,
            )
            if _text(fields, "unreviewed") == "1":
                catalog = tuple(row for row in catalog if row.status == "unreviewed")
    return hop_browse_markup(index, fields, catalog, extra_hiddens=[])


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


def _request_path(base: str) -> str:
    query = request.query_string.decode() if request.query_string else ""
    return base + (("?" + query) if query else "")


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
