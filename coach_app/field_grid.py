"""One field grid for Accept and a new technique."""

from __future__ import annotations

import html

from coach_app.marks import menu_html

# name, ruleset, occupancies, positions, type of move, then main ideas and steps.
TECHNIQUE_GRID = (
    ("named_move", "Name", True),
    ("ruleset", "Ruleset", False),
    ("start_occupancy", "Start occupancy", False),
    ("end_occupancy", "End occupancy", False),
    ("start_position", "Start position", True),
    ("end_position", "End position", True),
    ("move_type", "Type of move", False),
)

ADVANCED_SEARCH_HOPS = TECHNIQUE_GRID + (
    ("instructor", "Instructor", True),
    ("volume", "Volume", True),
)

HOP_OR = " OR "


def drop_repeated(values: list[str]) -> list[str]:
    """A value sent twice is a click on a value that was already selected."""
    counts: dict[str, int] = {}
    order: list[str] = []
    for item in values:
        if not isinstance(item, str) or item not in counts:
            if isinstance(item, str):
                order.append(item)
                counts[item] = 0
            else:
                continue
        counts[item] += 1
    return [item for item in order if counts[item] % 2 == 1]


def join_hop_values(values: list[str]) -> str:
    cleaned: list[str] = []
    for item in values:
        if item and item not in cleaned:
            cleaned.append(item)
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    return HOP_OR.join(cleaned)


def split_hop_values(value: str) -> list[str]:
    if not value:
        return []
    if HOP_OR in value:
        return [part for part in value.split(HOP_OR) if part]
    return [value]


def render_technique_grid(
    *,
    mode: str,
    open_name: str,
    chosen: dict[str, list[str]],
    options: list[str],
    filter_query: str,
    steps_name: str,
    steps_value: str,
    ideas_value: str,
    catalog_options: dict[str, tuple[str, ...]] | None = None,
    focus_name: bool = False,
    name_value: str = "",
) -> str:
    if mode == "catalog":
        return _catalog_grid(
            catalog_options or {},
            chosen,
            steps_name=steps_name,
            steps_value=steps_value,
            ideas_value=ideas_value,
            focus_name=focus_name,
            name_value=name_value,
        )
    return _index_grid(
        open_name=open_name,
        chosen=chosen,
        options=options,
        filter_query=filter_query,
        steps_name=steps_name,
        steps_value=steps_value,
        ideas_value=ideas_value,
    )


def _catalog_grid(
    catalog_options: dict[str, tuple[str, ...]],
    chosen: dict[str, list[str]],
    *,
    steps_name: str,
    steps_value: str,
    ideas_value: str,
    focus_name: bool,
    name_value: str,
) -> str:
    focus = " autofocus" if focus_name else ""
    parts = [
        '<div class="form-grid">\n',
        '<label for="technique-name">Name</label>\n',
        f'<input id="technique-name" name="name" value="{html.escape(name_value, quote=True)}"{focus}>\n',
    ]
    for key, label, _long in TECHNIQUE_GRID:
        if key == "named_move":
            continue
        selected = (chosen.get(key) or [""])[0]
        parts.append(
            _choice(key, label, catalog_options.get(key, ()), selected)
        )
    parts.append('<label for="main_ideas">Main ideas</label>\n')
    parts.append(
        f'<textarea id="main_ideas" name="main_ideas">{html.escape(ideas_value)}</textarea>\n'
    )
    parts.append(f'<label for="{html.escape(steps_name, quote=True)}">Steps</label>\n')
    parts.append(
        f'<textarea id="{html.escape(steps_name, quote=True)}" '
        f'name="{html.escape(steps_name, quote=True)}">{html.escape(steps_value)}</textarea>\n'
    )
    parts.append("</div>\n")
    return "".join(parts)


def _choice(name: str, label: str, options: tuple[str, ...], selected: str) -> str:
    return menu_html(name, label, options, selected)


def _index_grid(
    *,
    open_name: str,
    chosen: dict[str, list[str]],
    options: list[str],
    filter_query: str,
    steps_name: str,
    steps_value: str,
    ideas_value: str,
) -> str:
    names = {key for key, _label, _long in TECHNIQUE_GRID}
    if open_name not in names:
        open_name = "named_move"
    labels = {key: label for key, label, _long in TECHNIQUE_GRID}
    long = any(key == open_name and is_long for key, _label, is_long in TECHNIQUE_GRID)
    hiddens = [
        f'<input type="hidden" name="hop" value="{html.escape(open_name, quote=True)}">'
    ]
    buttons = []
    for key, label, _is_long in TECHNIQUE_GRID:
        current = ' aria-current="true"' if key == open_name else ""
        buttons.append(
            "<button type=\"submit\" "
            f'name="hop" value="{html.escape(key, quote=True)}" '
            f'formmethod="get"{current}>{html.escape(label)}</button>'
        )
        if key == open_name:
            continue
        for value in chosen.get(key) or []:
            hiddens.append(
                f'<input type="hidden" name="{html.escape(key, quote=True)}" '
                f'value="{html.escape(value, quote=True)}">'
            )
    filter_box = ""
    select_id = "hop-field"
    if long:
        select_id = "hop-values"
        filter_box = (
            f'<label for="hop-field">Filter {html.escape(labels[open_name])}</label>\n'
            f'<input id="hop-field" name="hop_q" type="text" '
            f'value="{html.escape(filter_query, quote=True)}">\n'
        )
    selected = {value.rstrip("*") for value in (chosen.get(open_name) or [])}
    option_html = []
    for value in options:
        mark = " selected" if value.rstrip("*") in selected else ""
        option_html.append(
            f'<option value="{html.escape(value, quote=True)}"{mark}>'
            f"{html.escape(value)}</option>"
        )
    return (
        '<div class="hop-fields form-grid">\n'
        + "\n".join(hiddens)
        + "\n"
        + "\n".join(buttons)
        + "\n</div>\n"
        + filter_box
        + f'<select id="{select_id}" name="{html.escape(open_name, quote=True)}" '
        + 'multiple size="8">\n'
        + "\n".join(option_html)
        + "\n</select>\n"
        + '<button type="submit" formmethod="get">Apply</button>\n'
        + '<label for="main_ideas">Main ideas</label>\n'
        + f'<textarea id="main_ideas" name="main_ideas">{html.escape(ideas_value)}</textarea>\n'
        + f'<label for="{html.escape(steps_name, quote=True)}">Steps</label>\n'
        + f'<textarea id="{html.escape(steps_name, quote=True)}" '
        + f'name="{html.escape(steps_name, quote=True)}">{html.escape(steps_value)}</textarea>\n'
    )
