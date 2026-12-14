"""Finder writes, Accept, rewrite, and optional corpus write-back on ExtractedIndex."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from uuid import UUID

from coach_app.extracted_index import ExtractedIndex
from tests.test_extracted_index import (
    INTRODUCTION_CONCEPT,
    PROCESS_TECHNIQUE,
    RESHOOT_TECHNIQUE,
    VIDEO_FILE,
    _introduction_chapter,
    _process_chapter,
    _stub_embedder,
    _volume,
)

CORRECTED_STEP = "1. Close the distance and reshoot from the middle."


class CountingEmbedder:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(self, text: str) -> list[float]:
        self.calls.append(text)
        return [0.0] * 8


def _reshoot_chapter(**overrides) -> dict:
    chapter = {
        "title": "SHOOT & RESHOOT",
        "start": 1627.0,
        "end": 1897.0,
        "techniques": [RESHOOT_TECHNIQUE],
    }
    chapter.update(overrides)
    return chapter


def test_save_keeps_unreviewed_and_trailing_star():
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _reshoot_chapter())
    row = index.rows()[0]
    index.save(row, {"technique_steps": CORRECTED_STEP})
    saved = index.rows()[0]
    assert saved.status == "unreviewed"
    assert saved.technique_steps == CORRECTED_STEP
    assert saved.end_position == "mount*"
    assert saved.extract["end_position"] == "mount*"
    assert saved.named_move == "Butterfly sweep"


UNIQUE_IDENTIFIER_SHAPE = (
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)


def test_save_and_accept_strips_star_and_stamps_reviewed():
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _reshoot_chapter())
    row = index.rows()[0]
    index.save_and_accept(row, {"technique_steps": CORRECTED_STEP})
    accepted = index.rows()[0]
    assert accepted.status == "reviewed"
    assert accepted.technique_steps == CORRECTED_STEP
    assert accepted.end_position == "mount"
    assert accepted.extract["end_position"] == "mount"
    assert accepted.unique_identifier
    assert re.fullmatch(UNIQUE_IDENTIFIER_SHAPE, accepted.unique_identifier)


def test_accept_in_place_stamps_reviewed_and_strips_stars():
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _reshoot_chapter())
    row = index.rows()[0]
    index.accept(row)
    accepted = index.rows()[0]
    assert accepted.status == "reviewed"
    assert accepted.end_position == "mount"
    assert accepted.extract["end_position"] == "mount"
    assert accepted.named_move == "Butterfly sweep"
    assert accepted.technique_steps == RESHOOT_TECHNIQUE["technique_steps"]


def test_multi_select_writes_dirty_occupancy_and_leaves_mixed_named_move():
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(
        _volume(),
        _process_chapter(
            techniques=[
                PROCESS_TECHNIQUE,
                {**RESHOOT_TECHNIQUE, "named_move": "X-guard sweep"},
            ]
        ),
    )
    rows = [row for row in index.rows() if row.kind == "technique"]
    assert rows[0].named_move == "Butterfly sweep"
    assert rows[1].named_move == "X-guard sweep"
    index.save_many(rows, {"start_occupancy": "top"})
    saved = [row for row in index.rows() if row.kind == "technique"]
    assert saved[0].start_occupancy == "top"
    assert saved[1].start_occupancy == "top"
    assert saved[0].named_move == "Butterfly sweep"
    assert saved[1].named_move == "X-guard sweep"
    assert saved[0].status == "unreviewed"
    assert saved[1].status == "unreviewed"


def test_save_and_accept_many_stamps_and_strips_each_row():
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(
        _volume(),
        _process_chapter(
            techniques=[
                PROCESS_TECHNIQUE,
                {**RESHOOT_TECHNIQUE, "named_move": "X-guard sweep"},
            ]
        ),
    )
    rows = [row for row in index.rows() if row.kind == "technique"]
    index.save_and_accept_many(rows, {"start_occupancy": "top"})
    saved = [row for row in index.rows() if row.kind == "technique"]
    assert {row.status for row in saved} == {"reviewed"}
    assert saved[0].start_occupancy == "top"
    assert saved[1].start_occupancy == "top"
    assert saved[0].end_position == "half-guard"
    assert saved[1].end_position == "mount"
    assert saved[0].named_move == "Butterfly sweep"
    assert saved[1].named_move == "X-guard sweep"


def test_accept_mints_canonical_unique_identifier():
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _reshoot_chapter())
    row = index.rows()[0]
    assert row.unique_identifier == ""
    index.accept(row)
    accepted = index.rows()[0]
    assert accepted.status == "reviewed"
    assert re.fullmatch(UNIQUE_IDENTIFIER_SHAPE, accepted.unique_identifier)
    UUID(accepted.unique_identifier)


def test_open_keeps_minted_unique_identifier(tmp_path):
    location = tmp_path / "extracted.sqlite"
    index = ExtractedIndex.open(location, embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _reshoot_chapter())
    index.accept(index.rows()[0])
    ident = index.rows()[0].unique_identifier
    index.close()
    reopened = ExtractedIndex.open(location, embedder=_stub_embedder)
    assert reopened.rows()[0].unique_identifier == ident
    assert reopened.rows()[0].status == "reviewed"
    reopened.close()


def test_reaccept_keeps_the_same_unique_identifier():
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _reshoot_chapter())
    index.accept(index.rows()[0])
    first = index.rows()[0].unique_identifier
    index.accept(index.rows()[0])
    assert index.rows()[0].unique_identifier == first


def test_technique_and_concept_accept_share_one_namespace():
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _reshoot_chapter())
    index.ingest_chapter(_volume(), _introduction_chapter())
    technique = next(row for row in index.rows() if row.kind == "technique")
    concept = next(row for row in index.rows() if row.kind == "concept")
    index.accept(technique)
    index.accept(concept)
    ids = [row.unique_identifier for row in index.rows()]
    assert len(ids) == 2
    assert ids[0] != ids[1]
    assert all(re.fullmatch(UNIQUE_IDENTIFIER_SHAPE, item) for item in ids)


def test_concept_accept_stamps_reviewed_and_mints_identifier():
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _introduction_chapter())
    concept = index.rows()[0]
    assert concept.status == "unreviewed"
    assert concept.unique_identifier == ""
    index.accept(concept)
    accepted = index.rows()[0]
    assert accepted.kind == "concept"
    assert accepted.status == "reviewed"
    assert accepted.concept == INTRODUCTION_CONCEPT
    assert accepted.named_move == ""
    assert accepted.start_position == ""
    assert re.fullmatch(UNIQUE_IDENTIFIER_SHAPE, accepted.unique_identifier)


def test_concept_save_writes_only_the_concept_string():
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _introduction_chapter())
    index.accept(index.rows()[0])
    identifier = index.rows()[0].unique_identifier
    index.save(index.rows()[0], {"concept": "Keep both hooks in.", "named_move": "ignored"})
    saved = index.rows()[0]
    assert saved.concept == "Keep both hooks in."
    assert saved.named_move == ""
    assert saved.unique_identifier == identifier
    assert saved.status == "reviewed"


def test_concept_accept_with_write_back_replaces_that_slot(tmp_path):
    payload = {
        "video_file": VIDEO_FILE,
        "chapters": [
            {
                "title": "INTRODUCTION",
                "start": 0.0,
                "end": 191.0,
                "concepts": [
                    "Keep both hooks in.",
                    "Hands stay in front of the feet.",
                ],
            }
        ],
    }
    corpus = tmp_path / "volume.json"
    corpus.write_text(json.dumps(payload), encoding="utf-8")
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(_volume(), payload["chapters"][0], corpus_json_path=corpus)
    first = [row for row in index.rows() if row.kind == "concept"][0]
    index.accept(first, write_back_corpus=True, corpus_root=tmp_path)
    written = json.loads(corpus.read_text(encoding="utf-8"))
    accepted = [row for row in index.rows() if row.array_index == 0][0]
    assert written["chapters"][0]["concepts"][0] == {
        "concept": "Keep both hooks in.",
        "unique_identifier": accepted.unique_identifier,
    }
    assert written["chapters"][0]["concepts"][1] == "Hands stay in front of the feet."
    index.save(
        accepted,
        {"concept": "Keep both hooks in, always."},
        write_back_corpus=True,
        corpus_root=tmp_path,
    )
    rewritten = json.loads(corpus.read_text(encoding="utf-8"))
    assert rewritten["chapters"][0]["concepts"][0] == {
        "concept": "Keep both hooks in, always.",
        "unique_identifier": accepted.unique_identifier,
    }
    assert rewritten["chapters"][0]["concepts"][1] == "Hands stay in front of the feet."


def test_concept_accept_without_write_back_leaves_corpus(tmp_path):
    payload = {
        "video_file": VIDEO_FILE,
        "chapters": [
            {
                "title": "INTRODUCTION",
                "start": 0.0,
                "concepts": ["Keep both hooks in."],
            }
        ],
    }
    corpus = tmp_path / "volume.json"
    corpus.write_text(json.dumps(payload), encoding="utf-8")
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(_volume(), payload["chapters"][0], corpus_json_path=corpus)
    index.accept(index.rows()[0], write_back_corpus=False, corpus_root=tmp_path)
    written = json.loads(corpus.read_text(encoding="utf-8"))
    assert written["chapters"][0]["concepts"] == ["Keep both hooks in."]
    assert index.rows()[0].unique_identifier


def test_later_ingest_leaves_reviewed_concept_rows():
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(
        _volume(),
        _introduction_chapter(concepts=["Keep both hooks in.", "Hands stay in front."]),
    )
    first = [row for row in index.rows() if row.array_index == 0][0]
    index.accept(first)
    identifier = index.rows()[0].unique_identifier
    index.ingest_chapter(
        _volume(),
        _introduction_chapter(concepts=["Overwrite both.", "New leftover."]),
    )
    rows = [row for row in index.rows() if row.kind == "concept"]
    assert len(rows) == 2
    assert rows[0].status == "reviewed"
    assert rows[0].concept == "Keep both hooks in."
    assert rows[0].unique_identifier == identifier
    assert rows[1].status == "unreviewed"
    assert rows[1].concept == "New leftover."
    assert rows[1].unique_identifier == ""


def test_mixed_concept_list_ingests_strings_and_objects():
    index = ExtractedIndex(embedder=_stub_embedder)
    free_id = "a1b2c3d4-e5f6-4789-abcd-0123456789ab"
    index.ingest_chapter(_volume(), _reshoot_chapter())
    index.accept(index.rows()[0])
    # Force the technique row onto taken_id by ingesting a concept that collides.
    index.ingest_chapter(
        _volume(),
        _introduction_chapter(
            concepts=[
                "Keep both hooks in.",
                {
                    "concept": "Hands stay in front of the feet.",
                    "unique_identifier": free_id,
                },
                {
                    "concept": "Do not collide.",
                    "unique_identifier": index.rows()[0].unique_identifier,
                },
                {"concept": "Uppercase id.", "unique_identifier": free_id.upper()},
                {"concept": "   "},
                "",
                12,
                {"unique_identifier": free_id},
            ]
        ),
    )
    concepts = [row for row in index.rows() if row.kind == "concept"]
    assert [row.concept for row in concepts] == [
        "Keep both hooks in.",
        "Hands stay in front of the feet.",
        "Do not collide.",
        "Uppercase id.",
    ]
    assert concepts[0].status == "unreviewed"
    assert concepts[0].unique_identifier == ""
    assert concepts[1].status == "reviewed"
    assert concepts[1].unique_identifier == free_id
    assert concepts[2].status == "unreviewed"
    assert concepts[2].unique_identifier == ""
    assert concepts[3].status == "unreviewed"
    assert concepts[3].unique_identifier == ""


def test_keyword_search_does_not_match_unique_identifier():
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(_volume(), _introduction_chapter())
    index.accept(index.rows()[0])
    identifier = index.rows()[0].unique_identifier
    assert index.keyword_search(identifier) == ()
    hits = index.keyword_search("engage")
    assert [row.concept for row in hits] == [INTRODUCTION_CONCEPT]


def test_later_ingest_replaces_unreviewed_and_concepts_leaves_reviewed():
    index = ExtractedIndex(embedder=_stub_embedder)
    chapter = _process_chapter(
        techniques=[PROCESS_TECHNIQUE, RESHOOT_TECHNIQUE],
        concepts=["Keep the hooks in."],
    )
    index.ingest_chapter(_volume(), chapter)
    techniques = [row for row in index.rows() if row.kind == "technique"]
    index.accept(techniques[0])
    rewritten_process = dict(PROCESS_TECHNIQUE)
    rewritten_process["main_ideas"] = "This rewrite must not land on a reviewed row."
    rewritten_reshoot = dict(RESHOOT_TECHNIQUE)
    rewritten_reshoot["main_ideas"] = "Reshoot from the middle."
    index.ingest_chapter(
        _volume(),
        _process_chapter(
            techniques=[rewritten_process, rewritten_reshoot],
            concepts=["Hooks stay heavy."],
        ),
    )
    rows = index.rows()
    techniques = [row for row in rows if row.kind == "technique"]
    concepts = [row for row in rows if row.kind == "concept"]
    assert len(techniques) == 2
    assert techniques[0].status == "reviewed"
    assert techniques[0].main_ideas == PROCESS_TECHNIQUE["main_ideas"]
    assert techniques[0].named_move == "Butterfly sweep"
    assert techniques[1].status == "unreviewed"
    assert techniques[1].main_ideas == "Reshoot from the middle."
    assert techniques[1].end_position == "mount*"
    assert len(concepts) == 1
    assert concepts[0].concept == "Hooks stay heavy."


def test_optional_write_back_updates_only_matching_technique(tmp_path):
    other = dict(PROCESS_TECHNIQUE)
    other["named_move"] = "X-guard sweep"
    payload = {
        "video_file": VIDEO_FILE,
        "instructor": "Marcelo Garcia",
        "instructional": "Butterfly by Marcelo Garcia",
        "chapters": [
            {
                "title": "SHOOT & RESHOOT",
                "start": 1627.0,
                "end": 1897.0,
                "techniques": [deepcopy(RESHOOT_TECHNIQUE), deepcopy(other)],
                "concepts": ["Keep the hooks in."],
            }
        ],
    }
    corpus = tmp_path / "volume.json"
    corpus.write_text(json.dumps(payload), encoding="utf-8")
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(_volume(), payload["chapters"][0], corpus_json_path=corpus)
    row = [item for item in index.rows() if item.kind == "technique"][0]
    index.save(
        row,
        {"technique_steps": CORRECTED_STEP},
        write_back_corpus=True,
        corpus_root=tmp_path,
    )
    written = json.loads(corpus.read_text(encoding="utf-8"))
    techniques = written["chapters"][0]["techniques"]
    assert techniques[0]["technique_steps"] == CORRECTED_STEP
    assert techniques[0]["end_position"] == "mount*"
    assert techniques[1] == other
    assert written["chapters"][0]["concepts"] == ["Keep the hooks in."]


def test_write_back_after_save_and_accept_strips_star_in_corpus(tmp_path):
    payload = {
        "video_file": VIDEO_FILE,
        "chapters": [
            {
                "title": "SHOOT & RESHOOT",
                "start": 1627.0,
                "end": 1897.0,
                "techniques": [deepcopy(RESHOOT_TECHNIQUE)],
            }
        ],
    }
    corpus = tmp_path / "volume.json"
    corpus.write_text(json.dumps(payload), encoding="utf-8")
    index = ExtractedIndex(embedder=_stub_embedder)
    index.ingest_chapter(_volume(), payload["chapters"][0], corpus_json_path=corpus)
    index.save_and_accept(
        index.rows()[0], {}, write_back_corpus=True, corpus_root=tmp_path
    )
    written = json.loads(corpus.read_text(encoding="utf-8"))
    accepted = index.rows()[0]
    assert written["chapters"][0]["techniques"][0]["end_position"] == "mount"
    assert written["chapters"][0]["techniques"][0]["unique_identifier"] == (
        accepted.unique_identifier
    )


def test_text_change_reembeds_including_accept_stripping_named_move_star():
    embedder = CountingEmbedder()
    starred = dict(RESHOOT_TECHNIQUE)
    starred["named_move"] = "Butterfly sweep*"
    index = ExtractedIndex(embedder=embedder)
    index.ingest_chapter(_volume(), _reshoot_chapter(techniques=[starred]))
    ingest_calls = len(embedder.calls)
    assert ingest_calls == 1
    index.save(index.rows()[0], {"technique_steps": CORRECTED_STEP})
    assert len(embedder.calls) == ingest_calls + 1
    index.accept(index.rows()[0])
    assert len(embedder.calls) == ingest_calls + 2
    accepted = index.rows()[0]
    assert accepted.named_move == "Butterfly sweep"
    assert accepted.status == "reviewed"


def test_concept_accept_with_identical_text_skips_vector():
    embedder = CountingEmbedder()
    index = ExtractedIndex(embedder=embedder)
    index.ingest_chapter(_volume(), _introduction_chapter())
    ingest_calls = len(embedder.calls)
    index.accept(index.rows()[0])
    assert len(embedder.calls) == ingest_calls
    index.save(index.rows()[0], {"concept": "Hooks stay heavy."})
    assert len(embedder.calls) == ingest_calls + 1


def test_status_only_accept_with_identical_embedded_text_skips_vector():
    embedder = CountingEmbedder()
    index = ExtractedIndex(embedder=embedder)
    index.ingest_chapter(_volume(), _reshoot_chapter())
    ingest_calls = len(embedder.calls)
    assert ingest_calls == 1
    index.accept(index.rows()[0])
    assert len(embedder.calls) == ingest_calls
    accepted = index.rows()[0]
    assert accepted.status == "reviewed"
    assert accepted.end_position == "mount"


def test_occupancy_only_save_does_not_reembed():
    embedder = CountingEmbedder()
    index = ExtractedIndex(embedder=embedder)
    index.ingest_chapter(_volume(), _process_chapter())
    ingest_calls = len(embedder.calls)
    index.save(index.rows()[0], {"start_occupancy": "top"})
    assert len(embedder.calls) == ingest_calls
    assert index.rows()[0].start_occupancy == "top"
    assert index.rows()[0].status == "unreviewed"
