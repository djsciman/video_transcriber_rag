"""Consensus-seed load and occupancy rules for the live enrichment catalog."""

from __future__ import annotations

import re
from typing import Any

FIXED_OCCUPANCY = ("top", "bottom", "neutral")
FIXED_RULESET = ("gi", "no-gi", "both")
FIXED_LISTS = "Occupancy and ruleset stay fixed lists."
CATALOG_HOP_FIELDS = {
    "position": ("start_position", "end_position"),
    "type of move": ("move_type",),
    "submission": ("end_position",),
    "named move": ("named_move",),
}

FAMILY_SIDES = {
    "guard": "bottom",
    "leg-entanglement": "bottom",
    "turtle": "bottom",
    "pin": "top",
    "passing": "top",
    "back": "top",
    "standing": "neutral",
}
START_OCCUPANCY_BY_TYPE = {
    "pass": "top",
    "sweep": "bottom",
    "takedown": "neutral",
    "escape": "bottom",
}


def unify_seed(raw: dict[str, Any]) -> dict[str, Any]:
    """One position identity per shared id; submissions stay end-only."""
    positions: list[dict[str, Any]] = []
    index: dict[str, dict[str, Any]] = {}
    for item in raw.get("starting_positions") or []:
        position = dict(item)
        positions.append(position)
        index[position["id"]] = position
    submissions: list[dict[str, Any]] = []
    for item in raw.get("ending_positions_or_submissions") or []:
        if item.get("kind") == "submission":
            submissions.append(dict(item))
            continue
        if item["id"] in index:
            continue
        position = dict(item)
        position.setdefault("family", "other")
        positions.append(position)
        index[position["id"]] = position
    return {
        "move_types": [dict(item) for item in raw.get("move_types") or []],
        "positions": positions,
        "submissions": submissions,
        "paths": [dict(path) for path in raw.get("paths") or []],
    }


def names_from_cross_refs(item: dict[str, Any]) -> tuple[str, ...]:
    names = []
    for ref in item.get("cross_refs") or ():
        name = ref.get("name") if isinstance(ref, dict) else ref
        if name:
            names.append(str(name))
    return tuple(names)


def aliases_of(item: dict[str, Any]) -> tuple[str, ...]:
    return tuple(item.get("aliases") or ())


def family_of(positions: dict[str, dict[str, Any]], node_id: str) -> str:
    position = positions.get(node_id) or {}
    return str(position.get("family") or "other")


def start_occupancy(move_type: str, start_family: str) -> str:
    locked = START_OCCUPANCY_BY_TYPE.get(move_type)
    if locked:
        return locked
    return FAMILY_SIDES.get(start_family, "")


def end_occupancy(
    move_type: str,
    start_side: str,
    end_kind: str,
    end_family: str,
) -> str:
    if end_kind == "submission" or move_type == "submission":
        return ""
    if move_type in {"sweep", "pass", "back-take"}:
        return "top"
    if move_type == "takedown":
        if end_family == "guard":
            return "bottom"
        if end_family == "standing":
            return "neutral"
        return "top"
    if move_type == "escape":
        if end_family == "standing":
            return "neutral"
        return "bottom"
    if move_type == "transition":
        return start_side
    return start_side


_NAME_STOP = {"the", "a", "an", "of", "to", "from", "and", "on", "in"}
NAMED_MOVE_SCORE_FLOOR = 0.28


def _norm_name(value) -> str:
    text = str(value or "").rstrip("*").casefold()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _name_tokens(value) -> tuple[str, ...]:
    return tuple(
        token
        for token in _norm_name(value).split(" ")
        if len(token) > 1 and token not in _NAME_STOP
    )


def _levenshtein(left: str, right: str) -> int:
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)
    previous = list(range(len(right) + 1))
    for index, left_char in enumerate(left, start=1):
        current = [index]
        for right_index, right_char in enumerate(right, start=1):
            cost = 0 if left_char == right_char else 1
            current.append(
                min(
                    previous[right_index] + 1,
                    current[-1] + 1,
                    previous[right_index - 1] + cost,
                )
            )
        previous = current
    return previous[-1]


def named_move_score(query: str, name: str) -> float:
    """Score a catalog name against the technique's own name. 1 is the same name."""
    normalized_query = _norm_name(query)
    normalized_name = _norm_name(name)
    if not normalized_query or not normalized_name:
        return 0.0
    if normalized_query == normalized_name:
        return 1.0
    contains = (
        normalized_name in normalized_query or normalized_query in normalized_name
    )
    query_tokens = _name_tokens(query)
    name_tokens = _name_tokens(name)
    overlap = sum(1 for token in query_tokens if token in name_tokens)
    union = len(set(query_tokens) | set(name_tokens))
    jaccard = overlap / union if union else 0.0
    cover = overlap / len(query_tokens) if query_tokens else 0.0
    distance = _levenshtein(normalized_query, normalized_name)
    longest = max(len(normalized_query), len(normalized_name))
    similarity = 1 - distance / longest
    best = max(similarity, jaccard, cover * 0.92, 0.84 if contains else 0.0)
    if len(query_tokens) == 1 and query_tokens[0] in name_tokens:
        best = max(best, 0.8)
    for token in name_tokens:
        if token in query_tokens and len(token) >= 4:
            best = max(best, 0.62)
    if name_tokens and name_tokens[0] in query_tokens:
        best = max(best, 0.74)
    return best


def suggest_named_moves(
    query: str,
    named_moves,
    *,
    start_occupancy: str = "",
    start_position: str = "",
    move_type: str = "",
    limit: int = 3,
    floor: float = NAMED_MOVE_SCORE_FLOOR,
):
    """Top catalog matches at the score floor. The rest of the catalog stays closed."""
    scored = []
    for node in named_moves:
        score = named_move_score(query, getattr(node, "name", ""))
        if start_occupancy and getattr(node, "start_occupancy", "") == start_occupancy:
            score = min(1.0, score + 0.04)
        if start_position and getattr(node, "start_id", "") == start_position:
            score = min(1.0, score + 0.06)
        if move_type and getattr(node, "type_of_move", "") == move_type:
            score = min(1.0, score + 0.06)
        if score >= floor:
            scored.append((score, node))
    scored.sort(key=lambda item: (-item[0], str(getattr(item[1], "name", "")).casefold()))
    return tuple(scored[:limit])


def rename_catalog_hop(store, index, node_id: str, new_name: str) -> str:
    """Rename a hop-catalog value and the reviewed hops that still use it.

    Occupancy and ruleset are not catalog values. Returns a refusal, or ""
    when the rename is stored.
    """
    node = store.enrichment_node(str(node_id or ""))
    if node is None or node.kind not in CATALOG_HOP_FIELDS:
        return FIXED_LISTS
    title = str(new_name or "").strip()
    if not title:
        return "A hop catalog value needs a name."
    old = node.name
    if title != old:
        store.rename_enrichment_node(node.id, title)
        if index is not None and old:
            index.rename_reviewed_hops(CATALOG_HOP_FIELDS[node.kind], old, title)
    return ""


def occupancy_for(
    move_type: str,
    start_family: str,
    end_kind: str,
    end_family: str,
) -> tuple[str, str]:
    start_side = start_occupancy(move_type, start_family)
    return start_side, end_occupancy(move_type, start_side, end_kind, end_family)
