"""Coach screen: pick a volume, review proposals, accept or dismiss citations."""

from __future__ import annotations

import json
from html import escape
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlparse

from flask import render_template, request

from coach_app.app import Screen, add_screen, render_shell
from coach_app.field_grid import render_technique_grid
from coach_app.ui_accept import (
    _concept_field,
    _corpus_root,
    _edits,
    _hop_options,
    _playback_markup,
    _playback_view,
    _shown_steps,
    _siblings,
    opener_id,
)
from coach_app.cleanup import cleanup_volume
from coach_app.enrichment import suggest_named_moves
from coach_app.extracted_index import ExtractedIndex
from coach_app.placement import put_catalog_system
from coach_app.settings import extracted_index_path
from coach_app.statements import StatementDrafter, propose_statements
from coach_app.store import Citation, CuratedStore, Showing, coach_authored
from coach_app.ui_catalog import editor_of, post_catalog, render_window
from coach_app.topics import OTHER_RULESET_CAVEAT, mark_other_ruleset_showing

_STYLE = """
.cite-list { list-style: none; padding: 0; margin: 0; }
.cite-list > li { border-top: 1px solid var(--line); padding: .85rem 0; }
.cite-list > li:first-child { border-top: 0; }
.cite-head { display: flex; flex-wrap: wrap; gap: .4rem .6rem; align-items: center; margin-bottom: .35rem; font-weight: 650; }
.cite-meta { color: var(--muted); font-size: .86rem; margin-bottom: .35rem; }
a.play { color: var(--accent); text-decoration: underline; text-underline-offset: 2px; font-family: ui-monospace, Consolas, monospace; font-size: .85em; }
.steps { margin: .35rem 0 0; padding-left: 1.15rem; max-width: 72ch; }
.steps li { margin: .28rem 0; }
.speech { margin: .35rem 0 0; padding-left: 1.15rem; color: var(--muted); }
.untitled { font-weight: 650; }
textarea { font: inherit; border: 1px solid var(--line); border-radius: 8px; padding: .35rem .55rem; width: 100%; min-height: 4.5rem; }
.actions { display: flex; gap: .45rem; margin-top: .45rem; }
.caveat-box {
  background: #fef9c3;
  border: 1px solid #fde047;
  border-radius: 10px;
  padding: 1rem 1.1rem;
  margin: .45rem 0 0;
  max-width: 72ch;
}
.pill {
  display: inline-block;
  border-radius: 999px;
  padding: .12rem .55rem;
  font-size: .78rem;
  font-weight: 650;
  margin-right: .35rem;
}
.pill-caveat { background: #fef9c3; color: #854d0e; border: 1px solid #ca8a04; }
"""


def render_curate(app) -> str:
    store = app.store
    session = _session(app)
    body = [
        f"<style>{_STYLE}</style>",
        _picker(session),
        _parts(session),
        _proposals(store, session),
        _accepted(store, session),
    ]
    return render_shell(
        title="Curate a volume",
        current="curate",
        body="\n".join(part for part in body if part),
    )


def post_curate(app, fields: dict[str, list[str]]) -> str:
    store = app.store
    action = _field(fields, "action")
    if action == "load":
        _load(app, store, fields)
    elif action == "accept":
        _accept(app, store, fields)
    elif action == "dismiss":
        _dismiss(app, fields)
    elif action == "correct":
        _correct_accepted(store, fields)
    elif action == "remove":
        _remove_accepted(store, fields)
    elif action == "mark":
        _mark_aside(store, fields)
    return "/curate/volume"


def _load(app, store: CuratedStore, fields: dict[str, list[str]]) -> None:
    path = Path(_field(fields, "volume_path"))
    instructor = _field(fields, "instructor")
    instructional = _field(fields, "instructional")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        app.curate = {
            "volume_path": str(path),
            "instructor": instructor,
            "instructional": instructional,
            "video_file": "",
            "cleaned": {"video_file": "", "recording_title": "", "parts": []},
            "proposals": [],
        }
        return
    cleaned = cleanup_volume(raw)
    proposals = propose_statements(
        cleaned, StatementDrafter(), instructor=instructor
    )
    app.curate = {
        "volume_path": str(path),
        "instructor": instructor,
        "instructional": instructional,
        "video_file": cleaned.get("video_file") or "",
        "cleaned": cleaned,
        "proposals": list(proposals),
    }


def _accept(app, store: CuratedStore, fields: dict[str, list[str]]) -> None:
    proposal = _proposal_from(fields)
    if not proposal:
        return
    movement = _field(fields, "movement") or proposal.get("movement")
    bullets = _bullets(_field(fields, "step_bullets"))
    draft = store.correct(
        proposal,
        movement=movement,
        step_bullets=bullets if bullets else proposal.get("step_bullets"),
    )
    instructional = _field(fields, "instructional") or proposal.get(
        "instructional", ""
    )
    video_file = _field(fields, "video_file") or _session(app).get("video_file", "")
    if not instructional or not video_file:
        return
    store.accept(draft, instructional=instructional, video_file=video_file)
    _drop_proposal(app, proposal)


def _dismiss(app, fields: dict[str, list[str]]) -> None:
    proposal = _proposal_from(fields)
    if proposal:
        _drop_proposal(app, proposal)


def _correct_accepted(store: CuratedStore, fields: dict[str, list[str]]) -> None:
    citation = store.citation(_field(fields, "citation_id"))
    if citation is None:
        return
    movement = _field(fields, "movement") or citation.movement
    bullets = _bullets(_field(fields, "step_bullets"))
    store.correct(
        citation,
        movement=movement,
        step_bullets=bullets if bullets else citation.step_bullets,
    )


def _remove_accepted(store: CuratedStore, fields: dict[str, list[str]]) -> None:
    citation_id = _field(fields, "citation_id")
    if citation_id:
        store.remove(citation_id)


def _mark_aside(store: CuratedStore, fields: dict[str, list[str]]) -> None:
    citation = store.citation(_field(fields, "citation_id"))
    if citation is None:
        return
    try:
        timestamp = float(_field(fields, "timestamp"))
    except ValueError:
        return
    playback_link = _field(fields, "playback_link") or None
    showing = None
    for item in citation.showings:
        if item.timestamp != timestamp:
            continue
        if playback_link is not None and item.playback_link != playback_link:
            continue
        showing = item
        break
    if showing is None:
        return
    mark_other_ruleset_showing(store, citation, showing)


def _picker(session: dict) -> str:
    volume_path = escape(str(session.get("volume_path") or ""), quote=True)
    instructor = escape(str(session.get("instructor") or ""), quote=True)
    instructional = escape(str(session.get("instructional") or ""), quote=True)
    return (
        '<section class="panel" id="pick-volume">\n'
        "<h2>Pick a volume</h2>\n"
        '<form method="post" action="/curate/volume">\n'
        '<input type="hidden" name="action" value="load">\n'
        '<label for="volume_path">Volume JSON</label>\n'
        f'<input id="volume_path" name="volume_path" type="text" value="{volume_path}">\n'
        '<label for="instructor">Instructor</label>\n'
        f'<input id="instructor" name="instructor" type="text" value="{instructor}">\n'
        '<label for="instructional">Instructional</label>\n'
        f'<input id="instructional" name="instructional" type="text" value="{instructional}">\n'
        '<button type="submit">Review volume</button>\n'
        "</form>\n"
        "</section>\n"
    )


def _parts(session: dict) -> str:
    cleaned = session.get("cleaned")
    if not cleaned:
        return ""
    items = []
    for part in cleaned.get("parts") or []:
        title = str(part.get("title") or "").strip()
        if title:
            heading = escape(title)
        else:
            heading = '<span class="untitled">Untitled part</span>'
            note = (
                '<p class="empty">Stays unciteable until movements are marked.</p>'
            )
        speech = "".join(
            f"<li>{escape(span.get('text') or '')}</li>"
            for span in part.get("speech") or []
        )
        block = f"<li><div class=\"cite-head\">{heading}</div>"
        if not title:
            block += note
        if speech:
            block += f'<ul class="speech">{speech}</ul>'
        block += "</li>"
        items.append(block)
    if not items:
        return (
            '<section class="panel" id="parts">\n'
            "<h2>Parts</h2>\n"
            '<p class="empty">No parts in this volume.</p>\n'
            "</section>\n"
        )
    return (
        '<section class="panel" id="parts">\n'
        "<h2>Parts</h2>\n"
        f"<ul>{''.join(items)}</ul>\n"
        "</section>\n"
    )


def _proposals(store: CuratedStore, session: dict) -> str:
    proposals = session.get("proposals") or []
    if not session:
        return ""
    if not proposals:
        return (
            '<section class="panel" id="proposals">\n'
            "<h2>Proposed statements</h2>\n"
            '<p class="empty">No proposed statements.</p>\n'
            "</section>\n"
        )
    instructor = session.get("instructor") or ""
    instructional = session.get("instructional") or ""
    video_file = session.get("video_file") or ""
    cards = []
    for proposal in proposals:
        cards.append(
            _proposal_card(
                store,
                proposal,
                instructor=instructor,
                instructional=instructional,
                video_file=video_file,
            )
        )
    return (
        '<section class="panel" id="proposals">\n'
        "<h2>Proposed statements</h2>\n"
        f'<ul class="cite-list">{"".join(cards)}</ul>\n'
        "</section>\n"
    )


def _proposal_card(
    store: CuratedStore,
    proposal: dict,
    *,
    instructor: str,
    instructional: str,
    video_file: str,
) -> str:
    movement = str(proposal.get("movement") or "")
    chapter = str(proposal.get("chapter") or "")
    bullets = tuple(proposal.get("step_bullets") or ())
    payload = escape(json.dumps(proposal), quote=True)
    play = _playback_lines(
        store,
        volume=video_file,
        details=proposal.get("details") or (),
        movement=movement,
        chapter=chapter,
        instructor=instructor,
        instructional=instructional,
    )
    meta = " · ".join(
        part
        for part in (instructor, instructional, video_file, chapter)
        if part
    )
    return (
        "<li>\n"
        f'<div class="cite-head">{escape(movement)}</div>\n'
        f'<div class="cite-meta">{escape(meta)}</div>\n'
        f"{play}\n"
        f"{_steps(bullets)}\n"
        '<form method="post" action="/curate/volume">\n'
        f'<input type="hidden" name="proposal" value="{payload}">\n'
        f'<input type="hidden" name="instructor" value="{escape(instructor, quote=True)}">\n'
        f'<input type="hidden" name="instructional" value="{escape(instructional, quote=True)}">\n'
        f'<input type="hidden" name="video_file" value="{escape(video_file, quote=True)}">\n'
        '<label>Move name</label>\n'
        f'<input name="movement" type="text" value="{escape(movement, quote=True)}">\n'
        "<label>Step bullets</label>\n"
        f'<textarea name="step_bullets">{escape("\n".join(bullets))}</textarea>\n'
        '<div class="actions">\n'
        '<button type="submit" name="action" value="accept">Accept</button>\n'
        '<button type="submit" name="action" value="dismiss">Dismiss</button>\n'
        "</div>\n"
        "</form>\n"
        "</li>\n"
    )


def _accepted(store: CuratedStore, session: dict) -> str:
    video_file = session.get("video_file") or ""
    citations = [
        citation
        for citation in store.citations()
        if citation.volume == video_file and video_file
    ]
    if not citations:
        return ""
    cards = [_accepted_card(store, citation) for citation in citations]
    return (
        '<section class="panel" id="accepted">\n'
        "<h2>Accepted citations</h2>\n"
        f'<ul class="cite-list">{"".join(cards)}</ul>\n'
        "</section>\n"
    )


def _accepted_card(store: CuratedStore, citation: Citation) -> str:
    bullets = citation.step_bullets
    play = "\n".join(
        _showing_block(store, citation, showing) for showing in citation.showings
    )
    meta = " · ".join(
        part
        for part in (
            citation.instructor or "",
            citation.instructional or "",
            citation.volume or "",
            citation.chapter or "",
        )
        if part
    )
    return (
        "<li>\n"
        f'<div class="cite-head">{escape(citation.movement)}</div>\n'
        f'<div class="cite-meta">{escape(meta)}</div>\n'
        f"{play}\n"
        f"{_steps(bullets)}\n"
        '<form method="post" action="/curate/volume">\n'
        f'<input type="hidden" name="citation_id" value="{escape(citation.id, quote=True)}">\n'
        '<label>Move name</label>\n'
        f'<input name="movement" type="text" value="{escape(citation.movement, quote=True)}">\n'
        "<label>Step bullets</label>\n"
        f'<textarea name="step_bullets">{escape("\n".join(bullets))}</textarea>\n'
        '<div class="actions">\n'
        '<button type="submit" name="action" value="correct">Save</button>\n'
        '<button type="submit" name="action" value="remove">Remove</button>\n'
        "</div>\n"
        "</form>\n"
        "</li>\n"
    )


def _showing_block(store: CuratedStore, citation: Citation, showing: Showing) -> str:
    play = _playback_lines(
        store,
        volume=citation.volume or "",
        details=({"speech_start": showing.timestamp},),
        movement=citation.movement,
        chapter=citation.chapter or "",
        instructor=citation.instructor or "",
        instructional=citation.instructional or "",
    )
    playback_link = showing.playback_link or ""
    mark = (
        '<form method="post" action="/curate/volume">\n'
        '<input type="hidden" name="action" value="mark">\n'
        f'<input type="hidden" name="citation_id" value="{escape(citation.id, quote=True)}">\n'
        f'<input type="hidden" name="timestamp" value="{escape(str(showing.timestamp), quote=True)}">\n'
        f'<input type="hidden" name="playback_link" value="{escape(playback_link, quote=True)}">\n'
        '<button type="submit">Mark other-ruleset aside</button>\n'
        "</form>\n"
    )
    caveat = getattr(showing, "caveat", "") or ""
    caveat_box = ""
    if caveat:
        caveat_box = (
            '<div class="caveat-box">'
            '<span class="pill pill-caveat">caveat</span> '
            f"{escape(caveat or OTHER_RULESET_CAVEAT)}"
            "</div>\n"
        )
    return f"{play}\n{mark}{caveat_box}"


def _playback_lines(
    store: CuratedStore,
    *,
    volume: str,
    details,
    movement: str,
    chapter: str,
    instructor: str,
    instructional: str,
) -> str:
    lines = []
    for detail in details:
        timestamp = float(detail["speech_start"])
        playback = store.resolve_playback(
            Citation(
                movement=movement,
                instructor=instructor or None,
                instructional=instructional or None,
                volume=volume or None,
                chapter=chapter or None,
            ),
            Showing(timestamp=timestamp),
            video_root=store.video_root() or "",
            transcript_folder=store.transcript_folder() or "",
        )
        status = "available" if playback.available else "missing"
        clock = _fmt_time(playback.speech_start)
        raw = _fmt_raw(playback.speech_start)
        label = f"{clock} ({raw}s) · {volume} · {status}"
        href = playback.path.as_uri() if playback.available else ""
        href_attr = f' href="{escape(href, quote=True)}"' if href else ""
        lines.append(
            f'<div class="cite-meta"><a class="play"{href_attr}>{escape(label)}</a></div>'
        )
    return "\n".join(lines)


def _steps(bullets) -> str:
    items = "".join(f"<li>{escape(str(bullet))}</li>" for bullet in bullets if bullet)
    if not items:
        return ""
    return f'<ol class="steps">{items}</ol>'


def _proposal_from(fields: dict[str, list[str]]) -> dict:
    raw = _field(fields, "proposal")
    if not raw:
        return {}
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _drop_proposal(app, proposal: dict) -> None:
    session = _session(app)
    key = _key(proposal)
    session["proposals"] = [
        item for item in session.get("proposals") or [] if _key(item) != key
    ]


def _key(proposal: dict) -> tuple:
    return (proposal.get("chapter"), proposal.get("movement"))


def _session(app) -> dict:
    session = getattr(app, "curate", None)
    return session if isinstance(session, dict) else {}


def _field(fields: dict[str, list[str]], name: str) -> str:
    values = fields.get(name) or [""]
    return values[0]


def _bullets(text: str) -> tuple[str, ...]:
    return tuple(line.strip() for line in text.splitlines() if line.strip())


def _fmt_time(seconds: float) -> str:
    total = int(seconds)
    return f"{total // 60}:{total % 60:02d}"


def _fmt_raw(seconds: float) -> str:
    if float(seconds).is_integer():
        return str(int(seconds))
    return str(seconds)


_FILTERS = (
    "find",
    "find_mode",
    "show",
    "status",
    "volume",
    "named_move",
    "ruleset",
    "move_type",
    "start_occupancy",
    "start_position",
    "end_occupancy",
    "end_position",
    "instructor",
)
_IDENTITY = (
    "video_file",
    "chapter_title",
    "chapter_start",
    "array_index",
    "kind",
)
_PLACEMENT = (
    "named_move_id",
    "named_move_search",
    "system_id",
    "settled",
    "curated",
    "authored",
    "warn",
)
_RULESETS = ("gi", "no-gi", "both")
_OCCUPANCIES = ("top", "bottom", "neutral")
_QUERY_KEYS = _FILTERS + _IDENTITY + _PLACEMENT
_HOP_FIELDS = (
    ("named_move", "named_move", "Named move"),
    ("ruleset", "ruleset", "Ruleset"),
    ("move_type", "move_type", "Type of move"),
    ("start_occupancy", "start_occupancy", "Start occupancy"),
    ("start_position", "start_position", "Start position"),
    ("end_occupancy", "end_occupancy", "End occupancy"),
    ("end_position", "end_position", "End position"),
    ("instructor", "instructor", "Instructor"),
)
_QUEUE_FILTERS = (
    "find",
    "find_mode",
    "show",
    "status",
    "volume",
    "instructor",
)


def render_technique_queue(app, fields: dict[str, list[str]]) -> str:
    explicit = _text(fields, "editor")
    if explicit not in {"systems", "catalog"}:
        explicit = ""
    if _text(fields, "section") == "systems" and not explicit:
        return _systems_page(app, fields)
    editor = explicit or editor_of(fields)
    creating, authored = _authored_target(app.store, fields)
    partial = request.headers.get("HX-Request", "").lower() == "true"
    index = _open_index(app)
    try:
        rows = _matching_rows(index, fields) if index is not None else ()
        sitting = None
        if not creating and authored is None and index is not None:
            sitting = _find_row(index, fields)
        banner = _banner(app.store, index, _text(fields, "curated"))
        choices = _hop_choices(rows)
        if partial:
            return _queue(fields, rows)
    finally:
        if index is not None:
            index.close()
    detail = creating or authored is not None or sitting is not None or bool(editor)
    queue = _queue_section(
        app.store, fields, rows, detail=detail, banner=banner, choices=choices
    )
    if editor:
        window = render_window(
            app, fields, page_path="/curate", default_return="/curate"
        )
    else:
        window = _detail_window(app, fields, sitting, authored, creating)
    body = render_template(
        "curate_page.html",
        section_tabs=_section_tabs(editor or "techniques"),
        queue=queue,
        window=window,
    )
    return render_shell(title="Curate", current="curate", body=body)


def post_technique_queue(app, fields: dict[str, list[str]]) -> str:
    catalog = post_catalog(
        app, fields, page_path="/curate", default_return="/curate"
    )
    if catalog is not None:
        return catalog
    action = _text(fields, "action")
    if action == "save_system":
        return _save_system(app.store, fields)
    if action == "new_system":
        return _systems_location(fields)
    if action == "clear_homes":
        app.store.clear_catalog_home(_text(fields, "citation_id"))
        return _query(fields, curated=None, settled="1")
    if action == "remove":
        citation_id = _text(fields, "citation_id")
        if citation_id:
            app.store.remove(citation_id)
        return _query(fields, curated=None, **_cleared_identity())
    if action == "back":
        return _query(fields, curated=None, **_cleared_identity())
    if action == "save_technique":
        return _post_save_technique(app, fields)
    authored_key = _text(fields, "authored")
    if authored_key and authored_key != "new" and action == "save_placement":
        return _post_place_authored(app, fields)
    if authored_key and authored_key != "new" and action == "save":
        return _query(fields, authored=authored_key, settled="1", curated=None, warn=None)
    index = _open_index(app)
    try:
        row = _find_row(index, fields) if index is not None else None
        if index is None or row is None:
            return _query(fields, curated=None, **_cleared_identity())
        if action == "add_technique":
            created = index.add_unreviewed_technique(row)
            return _focus_row(fields, created, settled=False)
        if action == "add_concept":
            created = index.add_unreviewed_concept(row)
            return _focus_row(fields, created, settled=False)
        if action == "save" and row.status != "reviewed":
            index.save(row, _edits(row, fields))
            return _focus_row(fields, row, settled=True)
        if action in {"save_and_accept", "save_and_accept_yes"} and row.status != "reviewed":
            if row.kind == "concept":
                write_corpus = _text(fields, "write_back") == "yes"
            else:
                write_corpus = action == "save_and_accept_yes"
            index.save_and_accept(
                row,
                _edits(row, fields),
                write_back_corpus=write_corpus,
                corpus_root=_corpus_root() if write_corpus else None,
            )
            return _focus_row(fields, row, settled=True)
        if action == "save_placement" and row.status == "reviewed" and row.kind in {
            "technique",
            "concept",
        }:
            if not row.unique_identifier:
                return _query(fields, settled="1", curated=None)
            named_move_id = _text(fields, "named_move_id")
            system_ids: tuple[str, ...] = ()
            if row.kind == "concept":
                system_ids = tuple(_values(fields, "system_id"))
                if system_ids:
                    named_move_id = ""
            written = app.store.curate(
                row.unique_identifier,
                named_move_id=named_move_id,
                system_ids=system_ids,
                coach_notes=_raw(fields, "coach_notes"),
            )
            return _query(
                fields,
                curated=written.id,
                **_cleared_identity(),
                named_move_id=None,
                named_move_search=None,
                system_id=None,
                settled=None,
            )
        if action == "save":
            return _query(fields, settled="1", curated=None)
        return _query(fields, curated=None, **_cleared_identity())
    finally:
        if index is not None:
            index.close()


def _section_tabs(current: str) -> str:
    items = (
        ("techniques", "/curate", "Techniques/Concepts"),
        ("systems", "/curate?editor=systems&return_to=/curate", "Systems"),
        ("catalog", "/curate?editor=catalog&return_to=/curate", "Hop catalog"),
    )
    links = []
    for key, href, label in items:
        mark = ' aria-current="page"' if key == current else ""
        links.append(
            f'<a role="tab" href="{escape(href, quote=True)}"{mark}>{escape(label)}</a>'
        )
    return (
        '<div class="section-tabs" role="tablist" aria-label="Curate">\n'
        + "\n".join(links)
        + "\n</div>\n"
    )


def _queue_section(store, fields, rows, *, detail, banner, choices) -> str:
    classes = "panel sheet-behind" if detail else "panel"
    inert = " inert" if detail else ""
    banner_html = ""
    if banner:
        citation_id = _text(fields, "curated")
        banner_html = (
            '<div class="queue-banner" role="status" x-data>\n'
            f"<p>{escape(banner)}</p>\n"
            '<button type="button" @click="$refs.removeConfirm.showModal()">Remove</button>\n'
            '<dialog x-ref="removeConfirm">\n'
            "<p>Remove this citation?</p>\n"
            '<form method="post" action="/curate">\n'
            f"{_hiddens(fields, _FILTERS)}\n"
            f'<input type="hidden" name="citation_id" value="{escape(citation_id, quote=True)}">\n'
            '<button type="submit" name="action" value="remove">Remove</button>\n'
            "</form>\n"
            '<button type="button" @click="$refs.removeConfirm.close()">Cancel</button>\n'
            "</dialog>\n"
            "</div>\n"
        )
    return (
        f'<section class="{classes}" id="curate-queue"{inert}>\n'
        f"{_find_form(fields)}\n"
        f"{_filter_row(fields, choices)}\n"
        f"{banner_html}"
        f"{_queue(fields, rows)}\n"
        f"{_authored_block(store, fields)}\n"
        "</section>\n"
    )


def _find_form(fields) -> str:
    find = _text(fields, "find")
    mode = _text(fields, "find_mode") or "words"
    placeholder = (
        "A sentence, such as Marcelo butterfly sweep"
        if mode == "sentence"
        else "Words in the name, steps, concept, instructor…"
    )
    words_on = ' class="active" aria-pressed="true"' if mode != "sentence" else ' aria-pressed="false"'
    sentence_on = ' class="active" aria-pressed="true"' if mode == "sentence" else ' aria-pressed="false"'
    return (
        '<form class="find-well" method="get" action="/curate" '
        'hx-get="/curate" hx-target="#find-list" hx-swap="outerHTML" hx-push-url="true">\n'
        '<h2 class="find-title">Find</h2>\n'
        '<div class="look">\n'
        f'<input id="find" name="find" type="search" aria-label="Find" '
        f'placeholder="{escape(placeholder, quote=True)}" value="{escape(find, quote=True)}">\n'
        '<div class="modes" role="group" aria-label="Find">\n'
        f'<button type="submit" name="find_mode" value="words"{words_on}>Words</button>\n'
        f'<button type="submit" name="find_mode" value="sentence"{sentence_on}>Sentence</button>\n'
        "</div>\n"
        f'<button class="find" type="submit" name="find_mode" value="{escape(mode, quote=True)}">Find</button>\n'
        "</div>\n"
        f"{_hiddens(fields, ('show', 'status') + tuple(key for key, _attr, _label in _HOP_FIELDS) + ('volume',))}\n"
        "</form>\n"
    )


def _filter_row(fields, choices) -> str:
    show = _text(fields, "show") or "all"
    status = _text(fields, "status") or "all"
    return (
        '<div class="filter-bar">\n'
        '<div class="filter-group"><p class="filter-label">Show</p>'
        '<div class="seg">'
        + _filter_link(fields, "All", show="all", on=show == "all")
        + _filter_link(fields, "Techniques", show="techniques", on=show == "techniques")
        + _filter_link(fields, "Concepts", show="concepts", on=show == "concepts")
        + "</div></div>\n"
        '<div class="filter-group"><p class="filter-label">Status</p>'
        '<div class="seg">'
        + _filter_link(fields, "All", status="all", on=status == "all")
        + _filter_link(fields, "Unreviewed", status="unreviewed", on=status == "unreviewed")
        + "</div></div>\n"
        f"{_chips(fields)}\n"
        f"{_advanced(fields, choices)}\n"
        "</div>\n"
    )


def _filter_link(fields, label, *, on, show=None, status=None) -> str:
    over = {}
    if show is not None:
        over["show"] = show
    if status is not None:
        over["status"] = status
    over.update(_cleared_identity())
    over["named_move_id"] = None
    over["named_move_search"] = None
    over["system_id"] = None
    over["settled"] = None
    over["curated"] = None
    over["authored"] = None
    over["warn"] = None
    mark = ' class="active"' if on else ""
    href = _query(fields, **over)
    return f'<a{mark} href="{escape(href, quote=True)}">{escape(label)}</a>'


def _chips(fields) -> str:
    chips = []
    for key, label in (("volume", "Volume"),) + tuple(
        (key, hop_label) for key, _attr, hop_label in _HOP_FIELDS
    ):
        for value in _values(fields, key):
            remaining = [item for item in _values(fields, key) if item != value]
            href = _query(
                fields,
                **{
                    key: remaining,
                    **_cleared_identity(),
                    "named_move_id": None,
                    "named_move_search": None,
                    "system_id": None,
                    "settled": None,
                    "curated": None,
                    "authored": None,
                    "warn": None,
                },
            )
            chips.append(
                f'<a class="chip-x" href="{escape(href, quote=True)}">'
                f"{escape(label)}: {escape(value)} ×</a>"
            )
    return '<div class="hop-chips">' + "".join(chips) + "</div>"


def _advanced(fields, choices) -> str:
    blocks = [
        _select_field("volume", "Volume", choices.get("volume", ()), _values(fields, "volume"))
    ]
    for key, _attr, label in _HOP_FIELDS:
        blocks.append(
            _select_field(key, label, choices.get(key, ()), _values(fields, key))
        )
    hidden = _hiddens(fields, ("find", "find_mode", "show", "status"))
    return (
        '<details id="advanced-search" class="hop-drawer">\n'
        "<summary>Advanced Search</summary>\n"
        '<form method="get" action="/curate">\n'
        f"{hidden}\n"
        + "\n".join(blocks)
        + '\n<button type="submit">Apply</button>\n'
        "</form>\n"
        "</details>\n"
    )


def _select_field(name, label, options, selected) -> str:
    chosen = set(selected)
    items = []
    for value in options:
        mark = " selected" if value in chosen else ""
        items.append(
            f'<option value="{escape(value, quote=True)}"{mark}>{escape(value)}</option>'
        )
    return (
        f'<label>{escape(label)}'
        f'<select multiple name="{escape(name, quote=True)}">'
        + "".join(items)
        + "</select></label>"
    )


def _queue(fields, rows) -> str:
    payload = []
    for row in rows:
        if row.kind == "concept":
            label = row.concept or "Concept"
        else:
            label = row.named_move or row.chapter_title or "Technique"
        instructor = getattr(row, "instructor", "") or ""
        chapter = getattr(row, "chapter_title", "") or ""
        meta = " · ".join(part for part in (instructor, chapter) if part)
        payload.append(
            {
                "opener": opener_id(row),
                "href": _row_href(fields, row),
                "label": label,
                "kind": row.kind,
                "status": row.status or "unreviewed",
                "ruleset": getattr(row, "ruleset", "") or "",
                "meta": meta,
            }
        )
    empty = "" if rows else "No matching techniques or concepts. Clear hops or look for something else."
    return render_template(
        "curate_queue.html",
        rows=payload[:40],
        empty_message=empty,
        queue_count=len(payload),
        queue_capped=len(payload) > 40,
    )


def _window(app, fields, row) -> str:
    if row is None:
        return ""
    store = app.store
    back = escape(_queue_back(fields, row), quote=True)
    settled = _text(fields, "settled") == "1"
    state = "is-settled" if settled else "is-open"
    if row.kind == "technique" and row.status == "reviewed":
        body = _placement(store, fields, row)
    elif row.kind == "concept" and row.status == "reviewed":
        body = _concept_placement(store, fields, row)
    elif row.status != "reviewed":
        body = _accept_form(app, fields, row)
    else:
        text = row.concept or row.named_move
        body = (
            f'<form class="sitting" method="post" action="/curate" data-return="{back}">\n'
            '<button type="submit" name="action" value="back" data-leave>Back</button>\n'
            f"<p>{escape(text)}</p>\n"
            f"{_hiddens(fields, _FILTERS + _IDENTITY)}\n"
            "</form>\n"
        )
    return render_template("catalog_window.html", state=state, body=body)


def _accept_form(app, fields, row) -> str:
    back = escape(_queue_back(fields, row), quote=True)
    hidden = _hiddens(fields, _QUEUE_FILTERS + _IDENTITY)
    return_to = _query(fields, curated=None, **_cleared_identity())
    hidden += (
        f'\n<input type="hidden" name="return_to" value="{escape(return_to, quote=True)}">'
    )
    index = _open_index(app)
    try:
        siblings = index.siblings(row) if index is not None else ()
        href_for = lambda item: _row_href(fields, item)
        if row.kind == "concept":
            field = _concept_field(row.concept) + _siblings(siblings, href_for)
            yes = ""
            title = row.concept or "Concept"
        else:
            editor = _editor_fields(fields)
            options = _hop_options(index, editor) if index is not None else ()
            shown = _shown_steps(row)
            note = ""
            if shown != row.technique_steps:
                note = (
                    '<p class="step-note">Line breaks added for this sitting. '
                    "Accept writes this correction to the index. "
                    "Yes also writes it to the corpus.</p>\n"
                )
            playback = None
            if index is not None:
                playback = _playback_view(index, row)
            field = (
                _curate_grid(row, editor, options)
                + note
                + _siblings(siblings, href_for)
                + "\n"
                + _playback_markup(playback)
            )
            yes = (
                '<button type="submit" name="action" value="save_and_accept_yes">'
                "Yes</button>\n"
            )
            title = row.named_move or "Technique"
    finally:
        if index is not None:
            index.close()
    return (
        f'<form class="sitting" method="post" action="/curate" data-return="{back}">\n'
        '<button type="submit" name="action" value="back" data-leave>Back</button>\n'
        f'<h2 id="sitting-title">{escape(title)}</h2>\n'
        '<p class="next-step">Accept this row here, then Curate.</p>\n'
        f"{field}\n"
        f"{hidden}\n"
        '<button type="submit" name="action" value="save">Save</button>\n'
        '<button type="submit" name="action" value="save_and_accept">Save and Accept</button>\n'
        f"{yes}"
        "</form>\n"
    )


def _editor_fields(fields) -> dict[str, list[str]]:
    if "hop" not in fields and "hop_q" not in fields:
        return {}
    kept: dict[str, list[str]] = {}
    names = {name for name, _label, _long in _HOP_FIELDS}
    names.update({"hop", "hop_q", "main_ideas", "technique_steps"})
    for key in names:
        if key in fields:
            kept[key] = fields[key]
    return kept


def _curate_grid(row, fields, options) -> str:
    from coach_app.ui_accept import _technique_grid

    return _technique_grid(row, fields, options)


def _placement(store, fields, row) -> str:
    back = escape(_queue_back(fields, row), quote=True)
    named_moves = tuple(
        node for node in store.enrichment_nodes() if node.kind == "named move"
    )
    suggestions = suggest_named_moves(
        row.named_move,
        named_moves,
        start_occupancy=row.start_occupancy,
        start_position=row.start_position,
        move_type=row.move_type,
    )
    chosen_id = _text(fields, "named_move_id")
    chosen = store.enrichment_node(chosen_id) if chosen_id else None
    suggestion_html = "".join(
        _suggestion_link(fields, node, score) for score, node in suggestions
    )
    search = _text(fields, "named_move_search")
    hits = _search_named_moves(store, search) if search else ()
    if search:
        hit_html = "".join(_hit_link(fields, node) for node in hits) or (
            '<p class="hint">No named move with that name.</p>'
        )
        search_block = f'<div class="named-move-search">{hit_html}</div>'
    else:
        search_block = '<p class="hint">The catalog stays closed until you search.</p>'
    chosen_html = ""
    if chosen is not None and chosen.kind == "named move":
        chosen_html = f'<p class="chosen-line">{escape(chosen.name)}</p>\n'
    hidden = _hiddens(fields, _FILTERS + _IDENTITY + ("settled", "authored"))
    kicker = (
        "Coach-authored"
        if not getattr(row, "unique_identifier", None)
        else "Technique · Accepted"
    )
    return (
        f'<form class="sitting" method="post" action="/curate" data-return="{back}">\n'
        '<button type="submit" name="action" value="back" data-leave>Back</button>\n'
        f'<p class="kicker">{kicker}</p>\n'
        f'<h2 id="sitting-title">{escape(row.named_move or "Technique")}</h2>\n'
        f'<p class="statement">{escape(row.technique_steps)}</p>\n'
        '<section class="place">\n'
        "<h3>Where this goes</h3>\n"
        '<p class="hint">Link one named move, or leave empty to keep it off lessons.</p>\n'
        '<p class="field-name">Named move</p>\n'
        f"{chosen_html}"
        f'<div class="suggest-row">{suggestion_html}</div>\n'
        f'<input type="hidden" name="named_move_id" value="{escape(chosen_id, quote=True)}">\n'
        "</section>\n"
        '<label for="coach_notes">Notes</label>\n'
        f'<textarea id="coach_notes" name="coach_notes">{escape(_raw(fields, "coach_notes"))}</textarea>\n'
        f"{hidden}"
        '<button type="submit" name="action" value="save">Save</button>\n'
        '<button type="submit" name="action" value="save_placement" data-leave>Save placement</button>\n'
        "</form>\n"
        f"{_search_form(fields, search, search_block)}\n"
    )


def _search_form(fields, search: str, search_block: str) -> str:
    hidden = _hiddens(
        fields,
        _FILTERS + _IDENTITY + ("named_move_id", "system_id", "settled", "authored"),
    )
    return (
        '<form method="get" action="/curate">\n'
        f"{hidden}\n"
        '<input type="search" name="named_move_search" aria-label="Search named moves" '
        f'placeholder="Search named moves" value="{escape(search, quote=True)}">\n'
        '<button type="submit">Search</button>\n'
        f"{search_block}\n"
        "</form>\n"
    )


def _suggestion_link(fields, node, score) -> str:
    percent = int(score * 100 + 0.5)
    href = _query(
        fields,
        named_move_id=node.id,
        system_id=None,
        named_move_search=None,
        settled="1",
        curated=None,
    )
    return (
        f'<a class="named-move-match" href="{escape(href, quote=True)}">'
        f"{escape(node.name)} <span class=\"pct\">{percent}%</span></a>"
    )


def _hit_link(fields, node) -> str:
    href = _query(
        fields,
        named_move_id=node.id,
        system_id=None,
        named_move_search=None,
        settled="1",
        curated=None,
    )
    return f'<a href="{escape(href, quote=True)}">{escape(node.name)}</a>'


def _concept_placement(store, fields, row) -> str:
    back = escape(
        _queue_back(
            fields,
            row,
            named_move_id=None,
            named_move_search=None,
            system_id=None,
            settled=None,
        ),
        quote=True,
    )
    named_moves = tuple(
        node for node in store.enrichment_nodes() if node.kind == "named move"
    )
    suggestions = suggest_named_moves(row.concept, named_moves)
    chosen_id = _text(fields, "named_move_id")
    chosen = store.enrichment_node(chosen_id) if chosen_id else None
    if chosen is not None and chosen.kind != "named move":
        chosen = None
        chosen_id = ""
    suggestion_html = "".join(
        _suggestion_link(fields, node, score) for score, node in suggestions
    )
    search = _text(fields, "named_move_search")
    hits = _search_named_moves(store, search) if search else ()
    if search:
        hit_html = "".join(_hit_link(fields, node) for node in hits) or (
            '<p class="hint">No named move with that name.</p>'
        )
        search_block = f'<div class="named-move-search">{hit_html}</div>'
    else:
        search_block = '<p class="hint">The catalog stays closed until you search.</p>'
    chosen_html = ""
    if chosen is not None:
        chosen_html = f'<p class="chosen-line">{escape(chosen.name)}</p>\n'
    hidden = _hiddens(fields, _FILTERS + _IDENTITY + ("settled", "system_id"))
    return (
        f'<form class="sitting" method="post" action="/curate" data-return="{back}">\n'
        '<button type="submit" name="action" value="back" data-leave>Back</button>\n'
        '<p class="kicker">Concept · Accepted</p>\n'
        f'<h2 id="sitting-title">{escape(row.concept or "Concept")}</h2>\n'
        f'<p class="statement">{escape(row.concept)}</p>\n'
        '<section class="place">\n'
        "<h3>Where this goes</h3>\n"
        '<p class="hint">Link one named move, or add a system. '
        "Leave both empty to keep it off lessons.</p>\n"
        '<div class="place-grid">\n'
        "<div>\n"
        '<p class="field-name">Named move</p>\n'
        f"{chosen_html}"
        f'<div class="suggest-row">{suggestion_html}</div>\n'
        f'<input type="hidden" name="named_move_id" value="{escape(chosen_id, quote=True)}">\n'
        "</div>\n"
        "<div>\n"
        '<p class="field-name">System</p>\n'
        f"{_system_rows(store, fields)}\n"
        '<button type="submit" name="action" value="new_system" data-leave>New system</button>\n'
        "</div>\n"
        "</div>\n"
        "</section>\n"
        '<label for="coach_notes">Notes</label>\n'
        f'<textarea id="coach_notes" name="coach_notes">{escape(_raw(fields, "coach_notes"))}</textarea>\n'
        f"{hidden}\n"
        '<button type="submit" name="action" value="save">Save</button>\n'
        '<button type="submit" name="action" value="save_placement" data-leave>Save placement</button>\n'
        "</form>\n"
        f"{_search_form(fields, search, search_block)}\n"
        f"{_clear_forms(store, fields, row)}"
    )


def _system_rows(store, fields) -> str:
    chosen = set(_values(fields, "system_id"))
    nodes = [node for node in store.enrichment_nodes() if node.kind == "system"]
    nodes.sort(key=lambda node: node.name.casefold())
    if not nodes:
        return '<p class="hint">No system with that name.</p>'
    rows = []
    for node in nodes:
        mark = " selected" if node.id in chosen else ""
        href = _system_toggle_href(fields, node.id)
        rows.append(
            f'<a class="system-row" href="{escape(href, quote=True)}">'
            f"{escape(node.name)}{mark}</a>"
        )
    return '<div class="choice-list">' + "".join(rows) + "</div>"


def _system_toggle_href(fields, system_id: str) -> str:
    current = _values(fields, "system_id")
    if system_id in current:
        nxt = [item for item in current if item != system_id]
    else:
        nxt = current + [system_id]
    return _query(
        fields,
        system_id=nxt,
        named_move_id=None,
        named_move_search=None,
        settled="1",
        curated=None,
    )


def _clear_forms(store, fields, row) -> str:
    if not row.unique_identifier:
        return ""
    hidden = _hiddens(fields, _FILTERS + _IDENTITY)
    blocks = []
    for citation in store.citations():
        if citation.unique_identifier != row.unique_identifier:
            continue
        if not citation.named_move_id and not tuple(citation.system_ids or ()):
            continue
        blocks.append(
            '<form method="post" action="/curate">\n'
            f"{hidden}\n"
            f'<input type="hidden" name="citation_id" value="{escape(citation.id, quote=True)}">\n'
            f"<p>{escape(_home_phrase(store, citation, kind='concept'))}</p>\n"
            '<button type="submit" name="action" value="clear_homes">Clear catalog home</button>\n'
            "</form>\n"
        )
    return "".join(blocks)


def _systems_page(app, fields) -> str:
    index = _open_index(app)
    try:
        row = _find_row(index, fields) if index is not None else None
    finally:
        if index is not None:
            index.close()
    body = _section_tabs("systems") + '<section class="panel"><h2>Systems</h2></section>\n'
    if row is not None and row.kind == "concept":
        body += _new_system_form(app.store, fields, row)
    return render_shell(title="Curate", current="curate", body=body)


def _new_system_form(store, fields, row) -> str:
    hidden = _hiddens(
        fields, _FILTERS + _IDENTITY + ("named_move_id", "system_id", "settled")
    )
    return (
        '<section class="panel" id="new-system">\n'
        "<h2>New system</h2>\n"
        f"<p>{escape(row.concept)}</p>\n"
        '<form method="post" action="/curate">\n'
        f"{hidden}\n"
        '<label for="system_name">Name</label>\n'
        '<input id="system_name" name="system_name" type="text">\n'
        f"{_member_selects(store)}"
        '<button type="submit" name="action" value="save_system">Save</button>\n'
        "</form>\n"
        "</section>\n"
    )


def _member_selects(store) -> str:
    options = ['<option value=""></option>']
    nodes = [node for node in store.enrichment_nodes() if node.kind == "named move"]
    nodes.sort(key=lambda node: node.name.casefold())
    for node in nodes:
        options.append(
            f'<option value="{escape(node.id, quote=True)}">{escape(node.name)}</option>'
        )
    body = "".join(options)
    return (
        f'<label>Named move<select name="member">{body}</select></label>\n'
        f'<label>Named move<select name="member">{body}</select></label>\n'
    )


def _systems_location(fields) -> str:
    base = _query(fields, curated=None, named_move_search=None)
    joiner = "&" if "?" in base else "?"
    return base + joiner + "section=systems"


def _save_system(store, fields) -> str:
    name = _text(fields, "system_name")
    members = []
    for item in _values(fields, "member"):
        node = store.enrichment_node(item)
        if node is None or node.kind != "named move" or node.id in members:
            continue
        members.append(node.id)
    if not name or len(members) < 2:
        return _systems_location(fields)
    written = put_catalog_system(store, name, tuple(members))
    current = [item for item in _values(fields, "system_id") if item != written.id]
    current.append(written.id)
    return _query(
        fields,
        system_id=current,
        named_move_id=None,
        named_move_search=None,
        settled="1",
        curated=None,
    )


def _home_phrase(store, citation, *, kind: str = "") -> str:
    node = store.enrichment_node(citation.named_move_id) if citation.named_move_id else None
    linked = node is not None and node.kind == "named move"
    names = []
    for system_id in tuple(getattr(citation, "system_ids", ()) or ()):
        system = store.enrichment_node(system_id)
        if system is not None and system.kind == "system":
            names.append(system.name)
    if linked and not names:
        return f"Linked to {node.name}."
    if names and not linked:
        return "On " + ", ".join(names) + ", with no named move."
    if kind == "concept":
        return "Off lessons. No named move and no system."
    return "Off lessons. No named move."


def _search_named_moves(store, query: str):
    hits = [
        node
        for node in store.search_enrichment(query)
        if node.kind == "named move"
    ]
    hits.sort(key=lambda node: node.name.casefold())
    return tuple(hits)


def _banner(store, index, citation_id: str) -> str:
    if not citation_id:
        return ""
    citation = store.citation(citation_id)
    if citation is None:
        return ""
    title = ""
    kind = ""
    if index is not None and citation.unique_identifier:
        for row in index.rows():
            if row.unique_identifier == citation.unique_identifier:
                title = row.concept if row.kind == "concept" else row.named_move
                kind = row.kind
                break
    if not title:
        title = citation.movement or "this technique"
    message = f"Curated {title}. {_home_phrase(store, citation, kind=kind)}"
    if not citation.unique_identifier:
        message += " No unique identifier."
    return message


def _matching_rows(index, fields):
    if index is None:
        return ()
    show = _text(fields, "show") or "all"
    kind = {"techniques": "techniques", "concepts": "concepts"}.get(show, "both")
    find = _text(fields, "find")
    mode = _text(fields, "find_mode") or "words"
    if find and mode == "sentence":
        rows = index.sentence_find(find, kind=kind)
    elif find:
        rows = index.keyword_search(find, kind=kind)
    else:
        rows = index.rows()
        if kind == "techniques":
            rows = tuple(row for row in rows if row.kind == "technique")
        elif kind == "concepts":
            rows = tuple(row for row in rows if row.kind == "concept")
    if _text(fields, "status") == "unreviewed":
        rows = tuple(row for row in rows if row.status != "reviewed")
    return tuple(row for row in rows if _hop_ok(row, fields))


def _hop_ok(row, fields) -> bool:
    volumes = _values(fields, "volume")
    if volumes and row.video_file not in volumes:
        return False
    for key, attr, _label in _HOP_FIELDS:
        wanted = _values(fields, key)
        if not wanted:
            continue
        if row.kind != "technique":
            return False
        raw = getattr(row, attr) or ""
        stripped = raw.rstrip("*")
        if not any(item.rstrip("*") == stripped or item == raw for item in wanted):
            return False
    return True


def _hop_choices(rows) -> dict[str, tuple[str, ...]]:
    choices = {"volume": tuple(dict.fromkeys(row.video_file for row in rows if row.video_file))}
    for key, attr, _label in _HOP_FIELDS:
        values = []
        for row in rows:
            if row.kind != "technique":
                continue
            raw = getattr(row, attr) or ""
            if raw and raw not in values:
                values.append(raw)
        choices[key] = tuple(values)
    return choices


def _find_row(index, fields):
    if index is None:
        return None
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
        if row.kind != kind or row.video_file != video or row.array_index != array_index:
            continue
        if float(row.chapter_start) != start:
            continue
        if title and row.chapter_title != title:
            continue
        return row
    return None


def _row_href(fields, row) -> str:
    return _query(
        fields,
        video_file=row.video_file,
        chapter_title=row.chapter_title,
        chapter_start=_start_text(row.chapter_start),
        array_index=str(row.array_index),
        kind=row.kind,
        named_move_id=None,
        named_move_search=None,
        system_id=None,
        settled=None,
        curated=None,
        authored=None,
        warn=None,
    )


def _authored_target(store, fields):
    key = _text(fields, "authored")
    if key == "new":
        return True, None
    if not key:
        return False, None
    candidate = store.citation(key)
    if coach_authored(candidate):
        return False, candidate
    return False, None


def _post_save_technique(app, fields) -> str:
    try:
        written = app.store.curate_authored(
            name=_text(fields, "name"),
            ruleset=_text(fields, "ruleset"),
            start_occupancy=_text(fields, "start_occupancy"),
            start_position=_text(fields, "start_position"),
            end_occupancy=_text(fields, "end_occupancy"),
            end_position=_text(fields, "end_position"),
            move_type=_text(fields, "move_type"),
            main_ideas=_text(fields, "main_ideas"),
            steps=_text(fields, "steps"),
        )
    except ValueError:
        return _query(
            fields,
            authored="new",
            warn="name",
            curated=None,
            named_move_id=None,
            named_move_search=None,
            settled=None,
            **_cleared_row(),
        )
    return _query(
        fields,
        curated=written.id,
        named_move_id=None,
        named_move_search=None,
        settled=None,
        **_cleared_identity(),
    )


def _post_place_authored(app, fields) -> str:
    try:
        written = app.store.place_authored(
            _text(fields, "authored"),
            named_move_id=_text(fields, "named_move_id"),
            coach_notes=_raw(fields, "coach_notes"),
        )
    except ValueError:
        return _query(fields, curated=None, **_cleared_identity())
    return _query(
        fields,
        curated=written.id,
        named_move_id=None,
        named_move_search=None,
        settled=None,
        **_cleared_identity(),
    )


def _cleared_row() -> dict:
    return {
        "video_file": None,
        "chapter_title": None,
        "chapter_start": None,
        "array_index": None,
        "kind": None,
    }


def _authored_block(store, fields) -> str:
    records = [item for item in store.citations() if coach_authored(item)]
    items = []
    for citation in records:
        href = _query(
            fields,
            authored=citation.id,
            curated=None,
            named_move_id=None,
            named_move_search=None,
            settled=None,
            warn=None,
            **_cleared_row(),
        )
        items.append(
            '<li class="queue-row">'
            f'<a href="{escape(href, quote=True)}">{escape(citation.movement)}</a>'
            f' <span class="meta">{escape(_authored_home(store, citation))}</span>'
            "</li>"
        )
    listing = (
        '<ul class="authored">\n' + "\n".join(items) + "\n</ul>\n"
        if items
        else '<p class="empty">None yet.</p>\n'
    )
    return (
        '<div class="authored-block">\n'
        '<div class="authored-head"><h3>Coach-authored</h3>\n'
        f"{_new_technique_control(fields)}"
        "</div>\n"
        '<p class="hint">Created in Curate. The teaching body stays on this record. '
        "No Accept, and no unique identifier.</p>\n"
        f"{listing}"
        "</div>\n"
    )


def _new_technique_control(fields) -> str:
    return (
        '<form method="get" action="/curate">\n'
        f"{_hiddens(fields, _FILTERS)}\n"
        '<button type="submit" name="authored" value="new">New technique</button>\n'
        "</form>\n"
    )


def _authored_home(store, citation: Citation) -> str:
    node = store.enrichment_node(citation.named_move_id) if citation.named_move_id else None
    if node is not None and node.kind == "named move":
        home = node.name
    else:
        home = "Off lessons"
    return f"Coach-authored · {home}"


def _detail_window(app, fields, row, authored, creating: bool) -> str:
    store = app.store
    if creating:
        body = _new_technique_form(store, fields)
    elif authored is not None:
        body = _placement(store, fields, _authored_row(authored))
    else:
        return _window(app, fields, row)
    settled = _text(fields, "settled") == "1"
    state = "is-settled" if settled else "is-open"
    return render_template("catalog_window.html", state=state, body=body)


def _authored_row(citation: Citation):
    steps = citation.steps or "\n".join(citation.step_bullets)
    return SimpleNamespace(
        named_move=citation.movement,
        technique_steps=steps,
        start_occupancy=citation.start_occupancy,
        start_position=citation.start_position,
        move_type=citation.move_type,
        unique_identifier=citation.unique_identifier,
        kind="technique",
    )


def _new_technique_form(store, fields) -> str:
    back = escape(_queue_back(fields), quote=True)
    warn = _text(fields, "warn") == "name"
    error = (
        '<p class="field-error" id="curate-flash" role="status">Enter a name before Curate.</p>\n'
        if warn
        else ""
    )
    chosen = {
        key: [_text(fields, key)]
        for key, _attr, _label in _HOP_FIELDS
        if key != "named_move"
    }
    grid = render_technique_grid(
        mode="catalog",
        open_name="named_move",
        chosen=chosen,
        options=[],
        filter_query="",
        steps_name="steps",
        steps_value=_raw(fields, "steps"),
        ideas_value=_raw(fields, "main_ideas"),
        catalog_options={
            "ruleset": _RULESETS,
            "start_occupancy": _OCCUPANCIES,
            "end_occupancy": _OCCUPANCIES,
            "start_position": _catalog_names(store, "position"),
            "end_position": _catalog_names(store, "position")
            + _catalog_names(store, "submission"),
            "move_type": _catalog_names(store, "type of move"),
        },
        focus_name=warn,
        name_value=_text(fields, "name"),
    )
    return (
        f'<form class="sitting" method="post" action="/curate" data-return="{back}">\n'
        '<button type="submit" name="action" value="back" data-leave>Back</button>\n'
        '<h2 id="sitting-title">New technique</h2>\n'
        f"{error}"
        f"{grid}"
        f"{_hiddens(fields, _FILTERS)}\n"
        '<input type="hidden" name="authored" value="new">\n'
        '<button type="submit" name="action" value="save_technique">Save technique</button>\n'
        "</form>\n"
    )


def _catalog_names(store, kind: str) -> tuple[str, ...]:
    names = []
    for node in store.enrichment_nodes():
        if node.kind == kind and node.name and node.name not in names:
            names.append(node.name)
    names.sort(key=str.casefold)
    return tuple(names)


def _queue_back(fields, row=None, **extra) -> str:
    href = _query(fields, curated=None, **_cleared_identity(), **extra)
    if row is not None and getattr(row, "chapter_start", None) is not None:
        href += "#" + opener_id(row)
    return href


def _focus_row(fields, row, *, settled: bool) -> str:
    return _query(
        _filter_source(fields),
        video_file=row.video_file,
        chapter_title=row.chapter_title,
        chapter_start=_start_text(row.chapter_start),
        array_index=str(row.array_index),
        kind=row.kind,
        settled="1" if settled else None,
        curated=None,
        named_move_id=None,
        named_move_search=None,
        system_id=None,
        authored=None,
        warn=None,
    )


def _filter_source(fields) -> dict:
    current = _text(fields, "return_to")
    if current.startswith("/curate"):
        return {
            key: values
            for key, values in parse_qs(urlparse(current).query).items()
        }
    return {key: list(fields.get(key) or []) for key in _QUERY_KEYS if fields.get(key)}


def _cleared_identity() -> dict:
    return {
        "video_file": None,
        "chapter_title": None,
        "chapter_start": None,
        "array_index": None,
        "kind": None,
        "authored": None,
        "warn": None,
    }


def _query(fields, **over) -> str:
    data = {}
    for key in _QUERY_KEYS:
        values = [item for item in (fields.get(key) or []) if item != ""]
        if values:
            data[key] = values
    for key, value in over.items():
        if value is None or value == "":
            data.pop(key, None)
        elif isinstance(value, (list, tuple)):
            cleaned = [item for item in value if item != ""]
            if cleaned:
                data[key] = list(cleaned)
            else:
                data.pop(key, None)
        else:
            data[key] = [str(value)]
    pairs = [(key, item) for key in _QUERY_KEYS for item in data.get(key, ())]
    encoded = urlencode(pairs)
    return "/curate" + (("?" + encoded) if encoded else "")


def _hiddens(fields, keys) -> str:
    parts = []
    for key in keys:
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
    return "\n".join(parts)


def _values(fields, name: str) -> list[str]:
    return [item for item in (fields.get(name) or []) if item != ""]


def _open_index(app):
    path = extracted_index_path()
    if path is None or not Path(path).is_file():
        return None
    return ExtractedIndex.open(path, embedder=getattr(app, "embedder", None))


def _start_text(start: float) -> str:
    return format(float(start), ".10g")


def _text(fields, name: str) -> str:
    return _raw(fields, name).strip()


def _raw(fields, name: str) -> str:
    values = fields.get(name) or [""]
    raw = values[0] if values else ""
    return raw if isinstance(raw, str) else ""


add_screen(Screen("curate", "/curate", "", get=render_technique_queue, post=post_technique_queue))

