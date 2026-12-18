"""Coach-only curated store. The only source of truth for advising records."""

from __future__ import annotations

import json
import pickle
import re
from dataclasses import MISSING, dataclass, fields, replace
from pathlib import Path

from coach_app.citations import (
    apply_statement_edits,
    instructional_ruleset,
    playback_handle,
    resolve_video_playback,
)
from coach_app.enrichment import (
    aliases_of,
    family_of,
    names_from_cross_refs,
    occupancy_for,
    unify_seed,
)

UNIQUE_IDENTIFIER_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
)


def canonical_unique_identifier(value) -> str:
    if not isinstance(value, str):
        return ""
    text = value.strip()
    return text if UNIQUE_IDENTIFIER_RE.fullmatch(text) else ""


def _plain(value) -> str:
    return value.strip() if isinstance(value, str) else ""


@dataclass(frozen=True)
class Instructional:
    instructor: str
    name: str
    ruleset: str


@dataclass(frozen=True)
class Volume:
    instructional: str
    video_file_name: str


@dataclass(frozen=True)
class Showing:
    timestamp: float
    playback_link: str | None = None


@dataclass(frozen=True)
class Playback:
    path: Path
    speech_start: float
    available: bool


@dataclass(frozen=True)
class Citation:
    movement: str = ""
    instructor: str | None = None
    instructional: str | None = None
    volume: str | None = None
    chapter: str | None = None
    cleaned_statement: str | None = None
    step_bullets: tuple[str, ...] = ()
    showings: tuple[Showing, ...] = ()
    unique_identifier: str = ""
    named_move_id: str = ""
    system_ids: tuple[str, ...] = ()
    coach_notes: str = ""
    ruleset: str = ""
    start_occupancy: str = ""
    start_position: str = ""
    end_occupancy: str = ""
    end_position: str = ""
    move_type: str = ""
    main_ideas: str = ""
    steps: str = ""
    id: str = ""


def coach_authored(citation: Citation | None) -> bool:
    """A coach-authored curated technique holds its teaching body and no citation."""
    if not isinstance(citation, Citation):
        return False
    return (
        not citation.unique_identifier
        and not citation.instructor
        and not citation.instructional
        and not citation.volume
        and not citation.chapter
        and not citation.showings
        and bool(citation.movement)
    )


def _citation_from_record(record: Citation) -> Citation:
    present = getattr(record, "__dict__", {})
    kwargs = {}
    for field in fields(Citation):
        if field.name in present:
            kwargs[field.name] = present[field.name]
        else:
            kwargs[field.name] = field.default
    return Citation(**kwargs)


@dataclass(frozen=True)
class Topic:
    name: str
    ruleset: str
    system: str = ""


@dataclass(frozen=True)
class OtherRulesetChoice:
    topic_name: str
    topic_ruleset: str
    instructional: str
    yes: bool


@dataclass(frozen=True)
class SetAside:
    topic_name: str
    topic_ruleset: str
    earlier_topic_name: str
    earlier_topic_ruleset: str


@dataclass(frozen=True)
class EnrichmentNode:
    kind: str
    name: str
    id: str = ""
    family: str = ""
    ruleset: str = ""
    start_id: str = ""
    type_of_move: str = ""
    end_id: str = ""
    start_occupancy: str = ""
    end_occupancy: str = ""
    aliases: tuple[str, ...] = ()
    cross_refs: tuple[str, ...] = ()
    members: tuple[str, ...] = ()
    mark_icon: str = ""
    mark_color: str = ""


@dataclass(frozen=True)
class Unit:
    topic_name: str
    topic_ruleset: str
    paragraph: str = ""
    id: str = ""


@dataclass(frozen=True)
class Class:
    purpose: str = ""
    unit_id: str = ""
    id: str = ""


@dataclass(frozen=True)
class Lesson:
    kind: str
    target: str = ""
    citations: tuple[str, ...] = ()
    partner_job: str = ""
    scenario: str = ""
    condition: str = ""
    class_id: str = ""
    id: str = ""


@dataclass(frozen=True)
class PackedClass:
    class_record: Class
    lessons: tuple[Lesson, ...]


@dataclass(frozen=True)
class CustomLesson:
    lesson: Lesson
    id: str = ""


@dataclass(frozen=True)
class UnitHistory:
    unit: Unit
    classes: tuple[PackedClass, ...] = ()
    id: str = ""


def validate_lesson_connection(*, named_move_id: str = "", system_id: str = "") -> None:
    has_named_move = bool(str(named_move_id or "").strip())
    has_system = bool(str(system_id or "").strip())
    if has_named_move == has_system:
        raise ValueError(
            "A lesson connects to exactly one named move or exactly one catalog system."
        )


def system_members(node: EnrichmentNode | None) -> tuple[str, ...]:
    if node is None:
        return ()
    return tuple(member for member in node.members if member)


class CuratedStore:
    """Local records the coach writes and the advisor later reads."""

    def __init__(self) -> None:
        self._instructionals: dict[str, Instructional] = {}
        self._volumes: dict[tuple[str, str], Volume] = {}
        self._citations: dict[str, Citation] = {}
        self._topics: dict[tuple[str, str], Topic] = {}
        self._other_ruleset: dict[tuple[str, str, str], OtherRulesetChoice] = {}
        self._set_asides: dict[tuple[str, str, str, str], SetAside] = {}
        self._enrichment_nodes: dict[str, EnrichmentNode] = {}
        self._units: dict[str, Unit] = {}
        self._classes: dict[str, Class] = {}
        self._lessons: dict[str, Lesson] = {}
        self._custom_lessons: dict[str, CustomLesson] = {}
        self._unit_histories: dict[str, UnitHistory] = {}
        self._next_id = 1
        self._seed_imported = False
        self._location = None
        self._hold_persist = False
        self._design_sessions = {}
        self._sheets = {}
        self._current_topic = None

    @classmethod
    def open(cls, location) -> CuratedStore:
        """Load a persisted store; the first runtime imports the consensus seed."""
        store = cls()
        store._location = Path(location)
        store._location.mkdir(parents=True, exist_ok=True)
        store._restore()
        if not store._seed_imported:
            store._import_committed_seed()
        return store

    def put_instructional(self, instructional: Instructional) -> Instructional:
        self._instructionals[instructional.name] = instructional
        self._persist()
        return instructional

    def instructional(self, name: str) -> Instructional | None:
        return self._instructionals.get(name)

    def instructionals(self) -> tuple[Instructional, ...]:
        return tuple(self._instructionals.values())

    def put_volume(self, volume: Volume) -> Volume:
        self._volumes[(volume.instructional, volume.video_file_name)] = volume
        self._persist()
        return volume

    def volume(self, instructional: str, video_file_name: str) -> Volume | None:
        return self._volumes.get((instructional, video_file_name))

    def volumes(self) -> tuple[Volume, ...]:
        return tuple(self._volumes.values())

    def put_citation(self, citation: Citation) -> Citation:
        ident = canonical_unique_identifier(citation.unique_identifier)
        if citation.unique_identifier.strip() and not ident:
            raise ValueError("Curated techniques point at a canonical unique identifier")
        system_ids = tuple(
            str(item).strip()
            for item in (citation.system_ids or ())
            if str(item).strip()
        )
        if ident:
            citation = replace(
                citation,
                unique_identifier=ident,
                movement="",
                instructor=None,
                instructional=None,
                volume=None,
                chapter=None,
                cleaned_statement=None,
                step_bullets=(),
                showings=(),
                system_ids=system_ids,
                ruleset="",
                start_occupancy="",
                start_position="",
                end_occupancy="",
                end_position="",
                move_type="",
                main_ideas="",
                steps="",
            )
        else:
            citation = replace(citation, unique_identifier="", system_ids=system_ids)
        return self._put_identified(self._citations, citation)

    def curate(
        self,
        unique_identifier: str,
        *,
        named_move_id: str = "",
        system_ids: tuple[str, ...] = (),
        coach_notes: str = "",
    ) -> Citation:
        ident = canonical_unique_identifier(unique_identifier)
        if not ident:
            raise ValueError("Curate needs a canonical unique identifier")
        named = str(named_move_id or "").strip()
        systems = tuple(
            dict.fromkeys(str(item).strip() for item in system_ids if str(item).strip())
        )
        if named and systems:
            raise ValueError(
                "A curated record has one named-move link or catalog systems, not both."
            )
        for system_id in systems:
            node = self.enrichment_node(system_id)
            if node is None or node.kind != "system":
                raise ValueError("Catalog systems are system records.")
        return self.put_citation(
            Citation(
                unique_identifier=ident,
                named_move_id=named,
                system_ids=systems,
                coach_notes=coach_notes,
            )
        )

    def clear_catalog_home(self, citation_id: str) -> Citation | None:
        """Drop every catalog home on this record. Lesson pointers stay."""
        citation = self._citations.get(citation_id)
        if citation is None:
            return None
        updated = replace(citation, named_move_id="", system_ids=())
        self._citations[updated.id] = updated
        self._persist()
        return updated

    def curate_authored(
        self,
        *,
        name: str,
        ruleset: str = "",
        start_occupancy: str = "",
        start_position: str = "",
        end_occupancy: str = "",
        end_position: str = "",
        move_type: str = "",
        main_ideas: str = "",
        steps: str = "",
    ) -> Citation:
        """Store a coach-authored teaching body. It has no unique identifier and no citation."""
        title = name.strip() if isinstance(name, str) else ""
        if not title:
            raise ValueError("Enter a name before Curate.")
        body = steps if isinstance(steps, str) else ""
        kept = body.strip()
        lines = tuple(line.strip() for line in kept.splitlines() if line.strip())
        return self.put_citation(
            Citation(
                movement=title,
                ruleset=_plain(ruleset),
                start_occupancy=_plain(start_occupancy),
                start_position=_plain(start_position),
                end_occupancy=_plain(end_occupancy),
                end_position=_plain(end_position),
                move_type=_plain(move_type),
                main_ideas=_plain(main_ideas),
                steps=kept,
                step_bullets=lines,
            )
        )

    def place_authored(
        self,
        citation_id: str,
        *,
        named_move_id: str = "",
        coach_notes: str = "",
    ) -> Citation:
        """Store decorators on a coach-authored technique. Does not copy an index row."""
        existing = self.citation(citation_id)
        if not coach_authored(existing):
            raise ValueError("Place a coach-authored technique")
        notes = coach_notes if isinstance(coach_notes, str) else ""
        link = named_move_id.strip() if isinstance(named_move_id, str) else ""
        return self.put_citation(
            replace(
                existing,
                named_move_id=link,
                coach_notes=notes,
                unique_identifier="",
            )
        )

    def citation(self, citation_id: str) -> Citation | None:
        return self._citations.get(citation_id)

    def citations(self) -> tuple[Citation, ...]:
        return tuple(self._citations.values())

    def accept(
        self,
        proposal: dict,
        *,
        instructional: str,
        video_file: str,
        ruleset: str | None = None,
    ) -> Citation:
        instructor = proposal.get("instructor") or ""
        self.put_instructional(
            Instructional(
                instructor=instructor,
                name=instructional,
                ruleset=instructional_ruleset(instructional, ruleset),
            )
        )
        self.put_volume(
            Volume(instructional=instructional, video_file_name=video_file)
        )
        showings = tuple(
            Showing(
                timestamp=float(detail["speech_start"]),
                playback_link=playback_handle(video_file, detail["speech_start"]),
            )
            for detail in proposal.get("details") or ()
        )
        return self.put_citation(
            Citation(
                movement=proposal["movement"],
                instructor=instructor,
                instructional=instructional,
                volume=video_file,
                chapter=proposal.get("chapter"),
                cleaned_statement=proposal.get("cleaned_statement"),
                step_bullets=tuple(proposal.get("step_bullets") or ()),
                showings=showings,
            )
        )

    def correct(self, statement, *, movement=None, step_bullets=None):
        if not isinstance(statement, Citation):
            return apply_statement_edits(
                statement, movement=movement, step_bullets=step_bullets
            )
        bullets = (
            tuple(step_bullets)
            if step_bullets is not None
            else statement.step_bullets
        )
        cleaned = (
            " ".join(bullets)
            if step_bullets is not None
            else statement.cleaned_statement
        )
        updated = replace(
            statement,
            movement=statement.movement if movement is None else movement,
            step_bullets=bullets,
            cleaned_statement=cleaned,
        )
        self._citations[updated.id] = updated
        self._persist()
        return updated

    def remove(self, citation) -> None:
        citation_id = citation.id if isinstance(citation, Citation) else citation
        self._citations.pop(citation_id, None)
        self._persist()

    def set_video_root(self, video_root) -> None:
        from coach_app.settings import set_video_root as save_video_root

        save_video_root(video_root)

    def video_root(self) -> str | None:
        from coach_app.settings import video_root as saved_video_root

        return saved_video_root()

    def set_transcript_folder(self, transcript_folder) -> None:
        from coach_app.settings import set_transcript_folder as save_transcript_folder

        save_transcript_folder(transcript_folder)

    def transcript_folder(self) -> str | None:
        from coach_app.settings import transcript_folder as saved_transcript_folder

        return saved_transcript_folder()

    def resolve_playback(
        self,
        citation: Citation,
        showing: Showing,
        *,
        video_root,
        transcript_folder: str,
    ) -> Playback:
        path, speech_start, available = resolve_video_playback(
            video_root=video_root,
            transcript_folder=transcript_folder,
            video_file=citation.volume or "",
            speech_start=showing.timestamp,
        )
        return Playback(path=path, speech_start=speech_start, available=available)

    def put_topic(self, topic: Topic) -> Topic:
        self._topics[(topic.name, topic.ruleset)] = topic
        self._persist()
        return topic

    def topic(self, name: str, ruleset: str) -> Topic | None:
        return self._topics.get((name, ruleset))

    def topics(self) -> tuple[Topic, ...]:
        return tuple(self._topics.values())

    def remove_topic(self, name: str, ruleset: str) -> None:
        self._topics.pop((name, ruleset), None)
        for key in list(self._other_ruleset):
            if key[0] == name and key[1] == ruleset:
                self._other_ruleset.pop(key, None)
        for key in list(self._set_asides):
            topic_name, topic_ruleset, earlier_name, earlier_ruleset = key
            if (topic_name, topic_ruleset) == (name, ruleset) or (
                earlier_name,
                earlier_ruleset,
            ) == (name, ruleset):
                self._set_asides.pop(key, None)
        for unit in list(self._units.values()):
            if unit.topic_name == name and unit.topic_ruleset == ruleset:
                self._drop_unit(unit.id)
        for history in list(self._unit_histories.values()):
            if (
                history.unit.topic_name == name
                and history.unit.topic_ruleset == ruleset
            ):
                self._unit_histories.pop(history.id, None)
        self._persist()

    def put_other_ruleset_choice(
        self, choice: OtherRulesetChoice
    ) -> OtherRulesetChoice:
        key = (choice.topic_name, choice.topic_ruleset, choice.instructional)
        self._other_ruleset[key] = choice
        self._persist()
        return choice

    def other_ruleset_choice(
        self, topic_name: str, topic_ruleset: str, instructional: str
    ) -> OtherRulesetChoice | None:
        return self._other_ruleset.get((topic_name, topic_ruleset, instructional))

    def put_set_aside(self, set_aside: SetAside) -> SetAside:
        key = (
            set_aside.topic_name,
            set_aside.topic_ruleset,
            set_aside.earlier_topic_name,
            set_aside.earlier_topic_ruleset,
        )
        self._set_asides[key] = set_aside
        self._persist()
        return set_aside

    def set_asides(self, topic_name: str, topic_ruleset: str) -> tuple[SetAside, ...]:
        return tuple(
            record
            for (name, ruleset, *_rest), record in self._set_asides.items()
            if name == topic_name and ruleset == topic_ruleset
        )

    def end_set_aside(
        self,
        topic_name: str,
        topic_ruleset: str,
        earlier_topic_name: str,
        earlier_topic_ruleset: str,
    ) -> None:
        self._set_asides.pop(
            (topic_name, topic_ruleset, earlier_topic_name, earlier_topic_ruleset),
            None,
        )
        self._persist()

    def put_enrichment_node(self, node: EnrichmentNode) -> EnrichmentNode:
        return self._put_identified(self._enrichment_nodes, self._with_occupancy(node))

    def enrichment_node(self, node_id: str) -> EnrichmentNode | None:
        return self._enrichment_nodes.get(node_id)

    def enrichment_nodes(self) -> tuple[EnrichmentNode, ...]:
        return tuple(self._enrichment_nodes.values())

    def import_enrichment_seed(self, seed: dict) -> None:
        if self._seed_imported:
            return
        self._hold_persist = True
        try:
            catalog = unify_seed(seed)
            positions = {item["id"]: item for item in catalog["positions"]}
            submissions = {item["id"]: item for item in catalog["submissions"]}
            for item in catalog["positions"]:
                self.put_enrichment_node(
                    EnrichmentNode(
                        kind="position",
                        name=item["label"],
                        id=item["id"],
                        family=item.get("family") or "other",
                        aliases=aliases_of(item),
                        cross_refs=names_from_cross_refs(item),
                    )
                )
            for item in catalog["submissions"]:
                self.put_enrichment_node(
                    EnrichmentNode(
                        kind="submission",
                        name=item["label"],
                        id=item["id"],
                        aliases=aliases_of(item),
                        cross_refs=names_from_cross_refs(item),
                    )
                )
            for item in catalog["move_types"]:
                self.put_enrichment_node(
                    EnrichmentNode(
                        kind="type of move",
                        name=item["label"],
                        id=item["id"],
                    )
                )
            for path in catalog["paths"]:
                start_family = family_of(positions, path["start"])
                end_id = path["end"]
                end_kind = "submission" if end_id in submissions else "position"
                end_family = family_of(positions, end_id)
                start_side, end_side = occupancy_for(
                    path["move_type"], start_family, end_kind, end_family
                )
                for leaf in path.get("leaves") or ():
                    self.put_enrichment_node(
                        EnrichmentNode(
                            kind="named move",
                            name=leaf["name"],
                            id=self._named_move_id(
                                path["start"], path["move_type"], end_id, leaf["name"]
                            ),
                            ruleset=leaf.get("ruleset") or "both",
                            start_id=path["start"],
                            type_of_move=path["move_type"],
                            end_id=end_id,
                            start_occupancy=start_side,
                            end_occupancy=end_side,
                            aliases=aliases_of(leaf),
                            cross_refs=names_from_cross_refs(leaf),
                        )
                    )
            self._seed_imported = True
        finally:
            self._hold_persist = False
            self._persist()

    def search_enrichment(self, query: str) -> tuple[EnrichmentNode, ...]:
        needle = query.strip().casefold()
        if not needle:
            return ()
        hits = []
        for node in self._enrichment_nodes.values():
            haystack = " ".join((node.name, *node.aliases, *node.cross_refs)).casefold()
            if needle in haystack:
                hits.append(node)
        return tuple(hits)

    def browse_hierarchy(
        self,
        start: str | None = None,
        type_of_move: str | None = None,
    ) -> tuple[EnrichmentNode, ...]:
        if start is None:
            return tuple(
                node for node in self._enrichment_nodes.values() if node.kind == "position"
            )
        start_id = self._resolve_catalog_id(start, "position")
        named = [
            node
            for node in self._enrichment_nodes.values()
            if node.kind == "named move" and node.start_id == start_id
        ]
        if type_of_move is None:
            type_ids = {node.type_of_move for node in named}
            return tuple(
                node
                for node in self._enrichment_nodes.values()
                if node.kind == "type of move" and node.id in type_ids
            )
        type_id = self._resolve_catalog_id(type_of_move, "type of move")
        end_ids = {
            node.end_id
            for node in named
            if node.type_of_move == type_id
        }
        return tuple(
            node
            for node in self._enrichment_nodes.values()
            if node.id in end_ids and node.kind in {"position", "submission"}
        )

    def rename_enrichment_node(self, node_id: str, name: str) -> EnrichmentNode:
        node = self._enrichment_nodes[node_id]
        renamed = replace(node, name=name)
        self._enrichment_nodes[node_id] = renamed
        self._persist()
        return renamed

    def set_enrichment_mark(
        self, node_id: str, icon: str, color: str
    ) -> EnrichmentNode:
        node = self._enrichment_nodes[node_id]
        marked = replace(node, mark_icon=icon, mark_color=color)
        self._enrichment_nodes[node_id] = marked
        self._persist()
        return marked

    def move_enrichment_node(
        self,
        node_id: str,
        start_id: str,
        type_of_move: str,
        end_id: str,
    ) -> EnrichmentNode:
        node = self._enrichment_nodes[node_id]
        type_id = self._resolve_catalog_id(type_of_move, "type of move")
        moved = replace(
            node,
            start_id=self._resolve_catalog_id(start_id, "position"),
            type_of_move=type_id,
            end_id=end_id,
            start_occupancy="",
            end_occupancy="",
        )
        moved = self._with_occupancy(moved)
        self._enrichment_nodes[node_id] = moved
        self._persist()
        return moved

    def delete_enrichment_node(self, node_id: str) -> None:
        node = self._enrichment_nodes.pop(node_id, None)
        if node is None:
            return
        dropped = {node_id}
        if node.kind != "named move":
            for other in list(self._enrichment_nodes.values()):
                if other.kind != "named move":
                    continue
                depends = (
                    (node.kind == "position" and node_id in {other.start_id, other.end_id})
                    or (node.kind == "type of move" and other.type_of_move == node_id)
                    or (node.kind == "submission" and other.end_id == node_id)
                )
                if depends:
                    dropped.add(other.id)
                    self._enrichment_nodes.pop(other.id, None)
        for citation in list(self._citations.values()):
            if citation.named_move_id in dropped:
                self._citations[citation.id] = replace(citation, named_move_id="")
        self._persist()

    def put_unit(self, unit: Unit) -> Unit:
        stored = self._put_identified(self._units, unit)
        for other in list(self._units.values()):
            if (
                other.id != stored.id
                and other.topic_name == stored.topic_name
                and other.topic_ruleset == stored.topic_ruleset
            ):
                self._drop_unit(other.id)
        self._persist()
        return stored

    def unit(self, unit_id: str) -> Unit | None:
        return self._units.get(unit_id)

    def units(self) -> tuple[Unit, ...]:
        return tuple(self._units.values())

    def put_class(self, class_record: Class) -> Class:
        return self._put_identified(self._classes, class_record)

    def class_record(self, class_id: str) -> Class | None:
        return self._classes.get(class_id)

    def classes(self) -> tuple[Class, ...]:
        return tuple(self._classes.values())

    def put_lesson(self, lesson: Lesson) -> Lesson:
        if lesson.kind not in {"technique", "drill", "sparring", "game"}:
            raise ValueError(
                "A lesson is a technique, a drill, sparring, or a game."
            )
        self._require_lesson_connection(lesson)
        return self._put_identified(self._lessons, lesson)

    def lesson(self, lesson_id: str) -> Lesson | None:
        return self._lessons.get(lesson_id)

    def lessons(self) -> tuple[Lesson, ...]:
        return tuple(self._lessons.values())

    def put_custom_lesson(self, custom_lesson: CustomLesson) -> CustomLesson:
        return self._put_identified(self._custom_lessons, custom_lesson)

    def custom_lesson(self, custom_id: str) -> CustomLesson | None:
        return self._custom_lessons.get(custom_id)

    def custom_lessons(self) -> tuple[CustomLesson, ...]:
        return tuple(self._custom_lessons.values())

    def delete_custom_lesson(self, custom_id: str) -> None:
        self._custom_lessons.pop(custom_id, None)
        self._persist()

    def put_design_session(self, session):
        key = (session.topic_name, session.topic_ruleset)
        self._design_sessions[key] = session
        self._persist()
        return session

    def design_session(self, topic_name: str, topic_ruleset: str):
        return self._design_sessions.get((topic_name, topic_ruleset))

    def put_sheet(self, sheet):
        unit = sheet.unit
        key = (unit.topic_name, unit.topic_ruleset)
        self._sheets[key] = sheet
        self._persist()
        return sheet

    def sheet(self, topic_name: str, topic_ruleset: str):
        return self._sheets.get((topic_name, topic_ruleset))

    def set_current_topic(self, name: str, ruleset: str) -> None:
        self._current_topic = (name, ruleset) if name and ruleset else None
        self._persist()

    def current_topic(self):
        return self._current_topic

    def put_unit_history(self, history: UnitHistory) -> UnitHistory:
        return self._put_identified(self._unit_histories, history)

    def unit_history(self, history_id: str) -> UnitHistory | None:
        return self._unit_histories.get(history_id)

    def unit_histories(self) -> tuple[UnitHistory, ...]:
        return tuple(self._unit_histories.values())

    def _require_lesson_connection(self, lesson: Lesson) -> None:
        node = self._enrichment_nodes.get(lesson.target) if lesson.target else None
        if node is not None and node.kind == "system":
            validate_lesson_connection(system_id=node.id)
        else:
            validate_lesson_connection(named_move_id=lesson.target or "")

    def _drop_unit(self, unit_id: str) -> None:
        self._units.pop(unit_id, None)
        for class_record in list(self._classes.values()):
            if class_record.unit_id == unit_id:
                self._drop_class(class_record.id)

    def _drop_class(self, class_id: str) -> None:
        self._classes.pop(class_id, None)
        for lesson in list(self._lessons.values()):
            if lesson.class_id == class_id:
                self._lessons.pop(lesson.id, None)

    def _put_identified(self, bag: dict[str, object], record):
        stored = record if record.id else replace(record, id=self._allocate_id())
        bag[stored.id] = stored
        self._persist()
        return stored

    def _persist(self) -> None:
        if self._location is None or self._hold_persist:
            return
        payload = {
            "instructionals": self._instructionals,
            "volumes": self._volumes,
            "citations": self._citations,
            "topics": self._topics,
            "other_ruleset": self._other_ruleset,
            "set_asides": self._set_asides,
            "enrichment_nodes": self._enrichment_nodes,
            "units": self._units,
            "classes": self._classes,
            "lessons": self._lessons,
            "custom_lessons": self._custom_lessons,
            "unit_histories": self._unit_histories,
            "next_id": self._next_id,
            "seed_imported": self._seed_imported,
            "design_sessions": self._design_sessions,
            "sheets": self._sheets,
            "current_topic": self._current_topic,
        }
        target = self._location / "state"
        scratch = self._location / "state.tmp"
        scratch.write_bytes(pickle.dumps(payload))
        scratch.replace(target)

    def _import_committed_seed(self) -> None:
        seed_path = (
            Path(__file__).resolve().parents[1]
            / "docs"
            / "enrichment-seed"
            / "seed.json"
        )
        self.import_enrichment_seed(json.loads(seed_path.read_text(encoding="utf-8")))

    def _migrate_playback_folders(self, payload: dict) -> None:
        """Move playback folders saved on the curated store into settings."""
        from coach_app.settings import (
            set_transcript_folder as save_transcript_folder,
            set_video_root as save_video_root,
            transcript_folder as saved_transcript_folder,
            video_root as saved_video_root,
        )

        if saved_video_root() is None and payload.get("video_root"):
            save_video_root(payload.get("video_root"))
        if saved_transcript_folder() is None and payload.get("transcript_folder"):
            save_transcript_folder(payload.get("transcript_folder"))

    def _restore(self) -> None:
        target = self._location / "state"
        if not target.is_file():
            return
        payload = pickle.loads(target.read_bytes())
        self._instructionals = payload.get("instructionals", {})
        self._volumes = payload.get("volumes", {})
        self._citations = {
            key: _citation_from_record(value)
            for key, value in payload.get("citations", {}).items()
        }
        self._topics = payload.get("topics", {})
        self._other_ruleset = payload.get("other_ruleset", {})
        self._set_asides = payload.get("set_asides", {})
        self._enrichment_nodes = {
            key: _stored_node(value)
            for key, value in payload.get("enrichment_nodes", {}).items()
        }
        self._units = payload.get("units", {})
        self._classes = payload.get("classes", {})
        self._lessons = payload.get("lessons", {})
        self._custom_lessons = payload.get("custom_lessons", {})
        self._unit_histories = payload.get("unit_histories", {})
        self._next_id = payload.get("next_id", 1)
        self._seed_imported = payload.get("seed_imported", False)
        self._design_sessions = payload.get("design_sessions", {})
        self._migrate_playback_folders(payload)
        self._sheets = payload.get("sheets", {})
        self._current_topic = payload.get("current_topic")

    def _allocate_id(self) -> str:
        allocated = str(self._next_id)
        self._next_id += 1
        return allocated

    def _named_move_id(self, start_id: str, type_of_move: str, end_id: str, name: str) -> str:
        slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in name).strip("-")
        return f"{start_id}/{type_of_move}/{end_id}/{slug}"

    def _resolve_catalog_id(self, value: str, kind: str) -> str:
        node = self._enrichment_nodes.get(value)
        if node and node.kind == kind:
            return node.id
        for node in self._enrichment_nodes.values():
            if node.kind == kind and node.name.casefold() == value.casefold():
                return node.id
        return value

    def _with_occupancy(self, node: EnrichmentNode) -> EnrichmentNode:
        if node.kind != "named move":
            return node
        end_kind = self._end_kind(node.end_id)
        if node.start_occupancy and (node.end_occupancy or end_kind == "submission"):
            return node
        start = self._enrichment_nodes.get(node.start_id)
        start_family = start.family if start else "other"
        end = self._enrichment_nodes.get(node.end_id)
        end_family = end.family if end and end_kind == "position" else "other"
        start_side, end_side = occupancy_for(
            node.type_of_move, start_family, end_kind, end_family
        )
        return replace(
            node,
            start_occupancy=node.start_occupancy or start_side,
            end_occupancy=node.end_occupancy or end_side,
        )

    def _end_kind(self, end_id: str) -> str:
        end = self._enrichment_nodes.get(end_id)
        if end:
            return end.kind
        return "position"


def _stored_node(node: EnrichmentNode) -> EnrichmentNode:
    """Fill mark fields on a catalog node saved before those fields existed."""
    payload = {}
    for item in fields(EnrichmentNode):
        if hasattr(node, item.name):
            payload[item.name] = getattr(node, item.name)
        elif item.default is not MISSING:
            payload[item.name] = item.default
    return EnrichmentNode(**payload)
