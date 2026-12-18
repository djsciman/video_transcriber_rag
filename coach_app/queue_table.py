"""Shared technique/concept queue table: columns, sort, and cells."""

from __future__ import annotations

from html import escape
from urllib.parse import urlencode

DEFAULT_COLUMNS = (
    "ruleset",
    "type",
    "instructor",
    "volume",
    "named_move",
    "name",
)

OPTIONAL_COLUMNS = (
    "kind",
    "status",
    "start_occupancy",
    "end_occupancy",
    "start_position",
    "end_position",
    "instructional",
)

COLUMN_LABELS = {
    "ruleset": "Ruleset",
    "type": "Type",
    "instructor": "Instructor",
    "volume": "Volume",
    "named_move": "Named move",
    "name": "Name",
    "kind": "Kind",
    "status": "Status",
    "start_occupancy": "Start occupancy",
    "end_occupancy": "End occupancy",
    "start_position": "Start position",
    "end_position": "End position",
    "instructional": "Instructional",
}

ALL_COLUMNS = DEFAULT_COLUMNS + OPTIONAL_COLUMNS

CHIP_COLUMNS = {
    "ruleset",
    "type",
    "kind",
    "status",
    "instructor",
    "start_occupancy",
    "end_occupancy",
}

_SORT_SQL = {
    "ruleset": "ruleset COLLATE NOCASE",
    "type": "move_type COLLATE NOCASE",
    "instructor": "instructor COLLATE NOCASE",
    "volume": "video_file COLLATE NOCASE",
    "named_move": "named_move COLLATE NOCASE",
    "name": "CASE WHEN kind = 'concept' THEN concept ELSE chapter_title END COLLATE NOCASE",
    "kind": "kind COLLATE NOCASE",
    "status": "status COLLATE NOCASE",
    "start_occupancy": "start_occupancy COLLATE NOCASE",
    "end_occupancy": "end_occupancy COLLATE NOCASE",
    "start_position": "start_position COLLATE NOCASE",
    "end_position": "end_position COLLATE NOCASE",
    "instructional": "instructional COLLATE NOCASE",
}


def parse_columns(raw) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        items = [raw]
    else:
        items = list(raw)
    found: list[str] = []
    for item in items:
        if not isinstance(item, str):
            continue
        key = item.strip()
        if key in ALL_COLUMNS and key not in found:
            found.append(key)
    return tuple(found)


def visible_columns(raw=None) -> tuple[str, ...]:
    parsed = parse_columns(raw)
    return parsed or DEFAULT_COLUMNS


def sort_key(name: str) -> str:
    if name in _SORT_SQL:
        return name
    return "name"


def sort_sql(name: str) -> str:
    return _SORT_SQL[sort_key(name)]


def descending_from(value: str) -> bool:
    return str(value or "").strip().lower() in {"desc", "descending", "1"}


def _row_kind(row) -> str:
    kind = getattr(row, "kind", "") or ""
    if kind in {"technique", "concept"}:
        return kind
    return ""


def cell_value(row, key: str) -> str:
    kind = getattr(row, "kind", "") or "technique"
    if key == "type":
        return getattr(row, "move_type", "") or ""
    if key == "volume":
        return (
            getattr(row, "video_file", "")
            or getattr(row, "volume", "")
            or ""
        )
    if key == "named_move":
        return getattr(row, "named_move", "") or getattr(row, "movement", "") or ""
    if key == "name":
        if kind == "concept":
            return getattr(row, "concept", "") or "Concept"
        return (
            getattr(row, "named_move", "")
            or getattr(row, "movement", "")
            or getattr(row, "chapter_title", "")
            or "Technique"
        )
    if key == "status":
        return getattr(row, "status", "") or ""
    if key == "instructional":
        return getattr(row, "instructional", "") or ""
    return getattr(row, key, "") or ""


def apply_sort(rows, fields: dict[str, list[str]]):
    key = ""
    values = fields.get("sort") or []
    if values:
        key = values[0]
    if not key:
        return rows
    return sort_records(
        rows, key, descending=descending_from((fields.get("dir") or [""])[0])
    )


def sort_records(rows, key: str, *, descending: bool = False):
    field = sort_key(key)
    return tuple(
        sorted(
            rows,
            key=lambda row: cell_value(row, field).casefold(),
            reverse=descending,
        )
    )


def cell_html(row, key: str) -> str:
    value = cell_value(row, key)
    if not value:
        return ""
    if key not in CHIP_COLUMNS:
        return escape(value)
    slug = "".join(ch if ch.isalnum() else "-" for ch in value.casefold()).strip("-")
    return (
        f'<span class="chip chip-{escape(key, quote=True)} chip-{escape(slug, quote=True)}" '
        f'data-chip="{escape(key, quote=True)}">{escape(value)}</span>'
    )


def row_cells(row, columns) -> list[dict[str, str]]:
    cells = []
    for key in columns:
        value = cell_value(row, key)
        cells.append(
            {
                "key": key,
                "label": COLUMN_LABELS[key],
                "value": value,
                "html": cell_html(row, key),
            }
        )
    return cells


def headers_for(base: str, fields: dict[str, list[str]], columns) -> list[dict[str, object]]:
    current = ""
    values = fields.get("sort") or []
    if values:
        current = sort_key(values[0])
    desc = descending_from((fields.get("dir") or [""])[0])
    headers = []
    for key in columns:
        headers.append(
            {
                "key": key,
                "label": COLUMN_LABELS[key],
                "href": sort_href(base, fields, key),
                "sorted": current == key,
                "desc": bool(desc and current == key),
            }
        )
    return headers


def sort_href(base: str, fields: dict[str, list[str]], column: str) -> str:
    current = (fields.get("sort") or [""])[0]
    current_dir = (fields.get("dir") or [""])[0]
    descending = False
    if current == column and not descending_from(current_dir):
        descending = True
    pairs = []
    for key, values in fields.items():
        if key in {"sort", "dir"}:
            continue
        for value in values:
            if value:
                pairs.append((key, value))
    pairs.append(("sort", column))
    if descending:
        pairs.append(("dir", "desc"))
    encoded = urlencode(pairs)
    glue = "&" if "?" in base else "?"
    if encoded:
        return base + glue + encoded
    return base


def render_queue_table(
    base: str,
    fields: dict[str, list[str]],
    records,
    *,
    empty_message: str = "",
    extra_help: str = "",
    return_to: str = "",
    picker: bool = True,
) -> str:
    from flask import render_template

    from coach_app.settings import queue_columns

    columns = queue_columns()
    views = []
    for item in records:
        row = item["row"]
        views.append(
            {
                "opener": item.get("opener", ""),
                "pick": item["pick"],
                "kind": _row_kind(row),
                "status": getattr(row, "status", "") or "",
                "cells": row_cells(row, columns),
            }
        )
    path = return_to or base
    return render_template(
        "queue_table.html",
        headers=headers_for(base, fields, columns),
        rows=views,
        empty_message=empty_message,
        extra_help=extra_help,
        column_picker=column_picker_html(
            action="/settings", return_to=path, columns=columns
        )
        if picker
        else "",
    )


def column_picker_html(*, action: str, return_to: str, columns) -> str:
    shown = set(columns)
    boxes = []
    for key in ALL_COLUMNS:
        mark = " checked" if key in shown else ""
        boxes.append(
            "<label>"
            f'<input type="checkbox" name="queue_column" value="{escape(key, quote=True)}"{mark}>'
            f" {escape(COLUMN_LABELS[key])}</label>"
        )
    bound = []
    for box in boxes:
        bound.append(box.replace('<input type="checkbox"', '<input form="queue-columns" type="checkbox"', 1))
    return (
        '<details class="column-picker">\n'
        "<summary>Columns</summary>\n"
        f'<input form="queue-columns" type="hidden" name="return_to" value="{escape(return_to, quote=True)}">\n'
        + "\n".join(bound)
        + '\n<button form="queue-columns" type="submit">Save columns</button>\n'
        "</details>\n"
    )
