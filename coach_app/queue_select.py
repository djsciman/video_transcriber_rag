"""Select queue rows, then Edit one sitting or many at once."""

from __future__ import annotations

import json
from html import escape


def pick_token(row) -> str:
    start = format(float(row.chapter_start), ".10g")
    return json.dumps(
        [
            row.kind,
            row.video_file,
            row.chapter_title or "",
            start,
            str(row.array_index),
        ],
        separators=(",", ":"),
    )


def authored_token(citation_id: str) -> str:
    return json.dumps(["authored", citation_id], separators=(",", ":"))


def parse_index_pick(token: str) -> dict[str, list[str]] | None:
    try:
        data = json.loads(token)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, list) or len(data) != 5:
        return None
    kind, video, title, start, index = data
    if kind == "authored":
        return None
    return {
        "kind": [str(kind)],
        "video_file": [str(video)],
        "chapter_title": [str(title)],
        "chapter_start": [str(start)],
        "array_index": [str(index)],
    }


def parse_authored_pick(token: str) -> str | None:
    try:
        data = json.loads(token)
    except json.JSONDecodeError:
        return None
    if isinstance(data, list) and len(data) == 2 and data[0] == "authored":
        return str(data[1])
    return None


def queue_edit_form(action: str, hiddens: list[tuple[str, str]]) -> str:
    inputs = []
    for name, value in hiddens:
        if not value:
            continue
        inputs.append(
            '<input type="hidden" name="'
            + escape(name, quote=True)
            + '" value="'
            + escape(value, quote=True)
            + '">'
        )
    return (
        f'<form id="queue-edit" method="get" action="{escape(action, quote=True)}">'
        + "".join(inputs)
        + "</form>\n"
        '<form id="queue-columns" method="post" action="/settings"></form>\n'
    )


def edit_button() -> str:
    return '<button form="queue-edit" class="edit-selected" type="submit">Edit</button>\n'


def batch_title(count: int, single: str) -> str:
    if count > 1:
        return f"Edit {count} items"
    return single


def queue_row_html(opener: str, pick: str, label: str, *, kind: str = "", extra: str = "") -> str:
    token = escape(pick, quote=True)
    return (
        f'<li class="queue-row" data-pick="{token}">\n'
        f"{extra}"
        f'<span class="queue-kind">{escape(kind)}</span>\n'
        f'<button type="button" class="queue-pick" id="{escape(opener, quote=True)}">'
        f"{escape(label)}</button>\n"
        '<input form="queue-edit" class="queue-check" type="checkbox" name="pick" '
        f'value="{token}" tabindex="-1">\n'
        "</li>\n"
    )
