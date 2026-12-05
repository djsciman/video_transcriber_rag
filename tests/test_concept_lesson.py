"""Place a concept on an existing lesson. Assert that lesson through the curated store."""

from coach_app.build import BuildAdvisor, convert
from coach_app.design import (
    add_named_move,
    add_system,
    choose_citation,
    citations_on_mark,
    open_design,
)
from coach_app.edit import class_cards, open_sheet
from coach_app.extracted_index import ExtractedIndex
from coach_app.library import place_lesson
from coach_app.settings import set_extracted_index_path
from coach_app.store import Citation, CuratedStore, EnrichmentNode, Lesson
from tests.test_extracted_index import _stub_embedder

ELBOW = "Keep the far elbow glued."
FRAME = "Frame before you bump."
POSTURE = "Keep both hooks in while the posture stays high."
KIMURA = "When they post the far arm, take the kimura."
SYSTEM_CONCEPT = "The trilemma is the closed-guard answer."
BARE = "Leave this off lessons."
ELBOW_ID = "a1b2c3d4-e5f6-4789-a012-3456789abcde"
FRAME_ID = "b2c3d4e5-f6a7-4890-b123-456789abcdef"
POSTURE_ID = "c3d4e5f6-a7b8-4901-c234-56789abcdef0"
KIMURA_ID = "d4e5f6a7-b8c9-4012-d345-6789abcdef01"
SYSTEM_ID = "e5f6a7b8-c9d0-4123-e456-789abcdef012"
BARE_ID = "f6a7b8c9-d0e1-4234-f567-89abcdef0123"
INSTRUCTOR = "John Danaher"
VIDEO = "Hip Bump by Danaher - Volume 1.mp4"
CHAPTER = "Far elbow"
CHAPTER_START = 12.5
STEPS = ("Sit up.", "Post the hand.")
PARTNER = "Keep the frames."
SCENARIO = "Half guard bottom."
CONDITION = "Elbow stays glued."


def _chrome(concept: str) -> tuple[str, ...]:
    return (concept, INSTRUCTOR, VIDEO, CHAPTER, f"{VIDEO}@{CHAPTER_START}")


def _index(tmp_path):
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(
        {
            "video_file": VIDEO,
            "instructor": INSTRUCTOR,
            "instructional": "Hip Bump",
        },
        {
            "title": CHAPTER,
            "start": CHAPTER_START,
            "concepts": [
                {"concept": ELBOW, "unique_identifier": ELBOW_ID},
                {"concept": FRAME, "unique_identifier": FRAME_ID},
                {"concept": POSTURE, "unique_identifier": POSTURE_ID},
                {"concept": KIMURA, "unique_identifier": KIMURA_ID},
                {"concept": SYSTEM_CONCEPT, "unique_identifier": SYSTEM_ID},
                {"concept": BARE, "unique_identifier": BARE_ID},
            ],
        },
    )
    index.close()
    set_extracted_index_path(location)
    return location


def _catalog(tmp_path):
    store = CuratedStore.open(tmp_path)
    posture = store.put_enrichment_node(
        EnrichmentNode(kind="named move", name="Posture", id="posture")
    )
    hip = store.put_enrichment_node(
        EnrichmentNode(kind="named move", name="Hip bump sweep", id="hip-bump")
    )
    kimura = store.put_enrichment_node(
        EnrichmentNode(kind="named move", name="Kimura", id="kimura")
    )
    triangle = store.put_enrichment_node(
        EnrichmentNode(kind="named move", name="Triangle", id="triangle")
    )
    system = store.put_enrichment_node(
        EnrichmentNode(
            kind="system",
            name="Closed guard trilemma",
            id="closed-guard",
            members=(kimura.id, triangle.id),
        )
    )
    return store, posture, hip, kimura, triangle, system


def _mark(session, target: str):
    return next(mark for mark in session.marks if mark.target == target)


def _lesson(store, kind: str, target: str):
    return next(
        lesson
        for lesson in store.lessons()
        if lesson.kind == kind and lesson.target == target
    )


def _card(cards, lesson_id: str):
    return next(card for row in cards for card in row if card.lesson.id == lesson_id)


def test_concept_sits_on_a_technique_lesson_and_a_drill(tmp_path):
    """One concept on a technique lesson and one on a drill, read back from the store."""
    _index(tmp_path)
    store, posture, hip, kimura, _triangle, system = _catalog(tmp_path)
    elbow = store.curate(ELBOW_ID, named_move_id=hip.id)
    frame = store.curate(FRAME_ID, named_move_id=hip.id)
    posture_cite = store.curate(POSTURE_ID, named_move_id=posture.id)
    kimura_cite = store.curate(KIMURA_ID, named_move_id=kimura.id)
    system_cite = store.curate(SYSTEM_ID, system_ids=(system.id,))
    bare = store.curate(BARE_ID)
    steps = store.put_citation(
        Citation(
            movement="Hip bump sweep",
            step_bullets=STEPS,
            named_move_id=hip.id,
        )
    )

    session = open_design(topic_name="Hip bump", topic_ruleset="gi")
    session = add_named_move(store, session, posture.id)
    session = add_named_move(store, session, hip.id)
    session = add_system(store, session, system.id)
    posture_mark = _mark(session, posture.id)
    hip_mark = _mark(session, hip.id)
    system_mark = _mark(session, system.id)

    posture_offered = {item.id for item in citations_on_mark(store, session, posture_mark.id)}
    system_offered = {item.id for item in citations_on_mark(store, session, system_mark.id)}
    assert posture_cite.id in posture_offered
    assert bare.id not in posture_offered
    assert system_cite.id in system_offered
    assert bare.id not in system_offered
    assert elbow.id not in system_offered
    assert kimura_cite.id not in system_offered
    refused = choose_citation(store, session, posture_mark.id, bare.id)
    assert (posture.id, bare.id) not in refused.chosen_citations

    session = choose_citation(store, session, posture_mark.id, posture_cite.id)
    session = choose_citation(store, session, hip_mark.id, steps.id)
    session = choose_citation(store, session, hip_mark.id, elbow.id)
    session = choose_citation(store, session, system_mark.id, system_cite.id)
    result = convert(store, session, BuildAdvisor())

    posture_tech = _lesson(store, "technique", posture.id)
    posture_drill = _lesson(store, "drill", posture.id)
    hip_tech = _lesson(store, "technique", hip.id)
    hip_drill = _lesson(store, "drill", hip.id)
    system_tech = _lesson(store, "technique", system.id)

    assert posture_tech.citations == (posture_cite.id,)
    assert posture_cite.id not in posture_drill.citations
    assert posture_drill.partner_job
    assert hip_tech.citations == (steps.id, elbow.id)
    assert elbow.id not in hip_drill.citations
    assert steps.id in hip_drill.citations
    assert system_tech.citations[0] == system_cite.id
    assert kimura_cite.id in system_tech.citations
    assert store.citation(kimura_cite.id).named_move_id == kimura.id
    assert store.citation(kimura_cite.id).system_ids == ()
    assert bare.id not in {cite for lesson in store.lessons() for cite in lesson.citations}
    assert {lesson.kind for lesson in store.lessons()} <= {
        "technique",
        "drill",
        "sparring",
        "game",
    }

    sheet = open_sheet(store, result.draft, "read")
    cards = class_cards(store, sheet)
    assert _card(cards, posture_tech.id).what_to_run == _chrome(POSTURE)
    assert _card(cards, posture_tech.id).glued is True
    assert _card(cards, posture_drill.id).what_to_run == (posture_drill.partner_job,)
    assert POSTURE not in _card(cards, posture_drill.id).what_to_run
    assert _card(cards, hip_tech.id).what_to_run == STEPS + _chrome(ELBOW)
    assert ELBOW not in _card(cards, hip_drill.id).what_to_run

    editing = open_sheet(store, result.draft, "edit")
    placed = place_lesson(
        store,
        editing,
        Lesson(
            kind="drill",
            target=hip.id,
            citations=(frame.id,),
            partner_job=PARTNER,
        ),
        class_index=0,
    )
    placed = place_lesson(
        store,
        placed,
        Lesson(
            kind="sparring",
            target=hip.id,
            citations=(frame.id,),
            scenario=SCENARIO,
        ),
        class_index=0,
    )
    placed = place_lesson(
        store,
        placed,
        Lesson(
            kind="game",
            target=hip.id,
            citations=(frame.id,),
            condition=CONDITION,
        ),
        class_index=0,
    )
    try:
        place_lesson(
            store,
            placed,
            Lesson(kind="concept", target=hip.id, citations=(frame.id,)),
        )
    except ValueError as error:
        assert "technique" in str(error)
        assert "drill" in str(error)
    else:
        raise AssertionError("expected a fifth lesson kind to be refused")

    drill = next(
        lesson
        for lesson in store.lessons()
        if lesson.kind == "drill" and lesson.citations == (frame.id,)
    )
    sparring = next(
        lesson for lesson in store.lessons() if lesson.kind == "sparring"
    )
    game = next(lesson for lesson in store.lessons() if lesson.kind == "game")
    assert drill.partner_job == PARTNER
    assert sparring.citations == (frame.id,)
    assert sparring.scenario == SCENARIO
    assert game.citations == (frame.id,)
    assert game.condition == CONDITION
    assert not any(lesson.kind == "concept" for lesson in store.lessons())

    packed = class_cards(store, placed)
    assert _card(packed, drill.id).what_to_run == (PARTNER,) + _chrome(FRAME)
    assert _card(packed, sparring.id).what_to_run == (SCENARIO,) + _chrome(FRAME)
    assert _card(packed, game.id).what_to_run == (CONDITION,) + _chrome(FRAME)
    assert _card(packed, drill.id).glued is False

    reopened = CuratedStore.open(tmp_path)
    assert reopened.lesson(posture_tech.id).citations == (posture_cite.id,)
    assert reopened.lesson(posture_tech.id).kind == "technique"
    assert reopened.lesson(drill.id).kind == "drill"
    assert reopened.lesson(drill.id).citations == (frame.id,)
    assert frame.id not in reopened.lesson(posture_drill.id).citations
