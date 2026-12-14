"""Place citations on named moves. Catalog organize stays on the finder."""

from __future__ import annotations

from dataclasses import dataclass, replace

from coach_app.citations import is_concept_pick
from coach_app.store import (
    Citation,
    EnrichmentNode,
    system_members,
    validate_lesson_connection,
)


@dataclass(frozen=True)
class PlacementProposal:
    citation_id: str
    named_move_id: str = ""


@dataclass(frozen=True)
class PlacementDecision:
    citation_id: str
    action: str
    named_move_id: str = ""


class PlacementAdvisor:
    """Stand-in that matches a citation movement to a named move. Does not name a vendor."""

    def propose(self, citation, named_moves) -> str:
        needle = (citation.movement or "").strip().casefold()
        if not needle:
            return ""
        for node in named_moves:
            names = (node.name, *node.aliases, *node.cross_refs)
            if needle in {name.casefold() for name in names if name}:
                return node.id
        return ""


def citations_for_lesson(store, lesson_target):
    target = str(lesson_target or "").strip()
    if not target:
        validate_lesson_connection()
    node = store.enrichment_node(target)
    if node is not None and node.kind == "system":
        members = set(system_members(node))
        found = []
        for citation in store.citations():
            named = citation.named_move_id or ""
            if named and named in members:
                found.append(citation)
            elif not named and target in tuple(citation.system_ids or ()):
                found.append(citation)
        return tuple(found)
    return tuple(
        citation
        for citation in store.citations()
        if citation.named_move_id == target
    )


def citations_for_design_mark(store, named_move_id):
    target = str(named_move_id or "").strip()
    if not target:
        return ()
    return tuple(
        citation
        for citation in store.citations()
        if citation.named_move_id == target
    )


def citations_for_system_mark(store, system_id):
    """System membership with no named move. Named-move links stay on their mark."""
    target = str(system_id or "").strip()
    if not target:
        return ()
    return tuple(
        citation
        for citation in store.citations()
        if not (citation.named_move_id or "")
        and target in tuple(citation.system_ids or ())
    )


def without_concept_picks(store, citation_ids) -> tuple[str, ...]:
    """Drop concept picks so a glued drill keeps the partner job only."""
    kept = []
    for citation_id in citation_ids:
        citation = store.citation(citation_id)
        if citation is not None and is_concept_pick(citation):
            continue
        kept.append(citation_id)
    return tuple(kept)


def carried_concept_ids(store, lesson_target, already) -> tuple[str, ...]:
    """Named-move membership puts a concept on the system lesson with no system stamp."""
    have = set(already)
    carried = []
    for citation in citations_for_lesson(store, lesson_target):
        if citation.id in have or not citation.named_move_id:
            continue
        if not is_concept_pick(citation):
            continue
        carried.append(citation.id)
        have.add(citation.id)
    return tuple(carried)


SYSTEM_REQUIRES_TWO = "A system needs a name and at least two named moves."


def put_catalog_system(store, name, named_move_ids):
    title = str(name or "").strip()
    members: list[str] = []
    for raw in named_move_ids:
        token = str(raw or "").strip()
        node = store.enrichment_node(token)
        if node is None or node.kind != "named move" or not str(node.name or "").strip():
            continue
        if node.id not in members:
            members.append(node.id)
    if not title or len(members) < 2:
        raise ValueError(SYSTEM_REQUIRES_TWO)
    return store.put_enrichment_node(
        EnrichmentNode(kind="system", name=title, members=tuple(members))
    )


def write_coach_authored_citation(
    store,
    *,
    movement: str,
    step_bullets,
    named_move_id: str = "",
):
    return store.put_citation(
        Citation(
            movement=movement,
            step_bullets=tuple(step_bullets),
            named_move_id=named_move_id,
        )
    )


def enter_citations(store, citations, advisor):
    stored = tuple(store.put_citation(citation) for citation in citations)
    return stored, propose_placement_pass(store, advisor, citations=stored)


def propose_placement_pass(store, advisor, citations=None):
    named_moves = tuple(
        node for node in store.enrichment_nodes() if node.kind == "named move"
    )
    if citations is None:
        pool = [citation for citation in store.citations() if not citation.named_move_id]
    else:
        pool = [citation for citation in citations if not citation.named_move_id]
    return tuple(
        PlacementProposal(
            citation_id=citation.id,
            named_move_id=advisor.propose(citation, named_moves) or "",
        )
        for citation in pool
    )


def apply_placement_decisions(store, decisions):
    updated = []
    for decision in decisions:
        citation = store.citation(decision.citation_id)
        if citation is None:
            continue
        if decision.action == "skip":
            updated.append(citation)
            continue
        if decision.action not in {"accept", "correct"}:
            raise ValueError("Unknown placement action.")
        named_move_id = decision.named_move_id or ""
        if decision.action == "accept" and not named_move_id:
            updated.append(citation)
            continue
        written = store.put_citation(replace(citation, named_move_id=named_move_id))
        updated.append(written)
    return tuple(updated)


