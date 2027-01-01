# video_transcriber_rag

Two pieces of work for the same coach: a **corpus-prep pipeline** that organizes local BJJ instructionals and transcribes their speech, and a **coach-only advising package** (`coach_app`) that curates those transcripts into a local store and helps the coach teach one topic through to performance under resistance.

The coach is the only person who uses the application. Students never query it. Domain language lives in [`GLOSSARY.md`](GLOSSARY.md). Architecture decisions live in [`docs/adr/`](docs/adr/). The written spec is [issue #52](https://github.com/djsciman/video_transcriber_rag/issues/52).

## What this repo does

### Corpus-prep pipeline (`bjj_pipeline`)

Organizes local instructionals against [BJJ Fanatics](https://bjjfanatics.com/) product pages, detects and embeds chapter markers on volumes, and batch-transcribes speech with [panoscribe](https://pypi.org/project/panoscribe/). A volume is in the **corpus** as soon as it is transcribed. It reaches the **curated store** only after the coach accepts citations.

| Command | Purpose |
|--------|---------|
| `py -3 -m bjj_pipeline run` | One command: match, organize, chapters, transcribe, prepare, then the extracted index when `--llm` is on (the default). Skip finished work; `--apply` to write. `detect` is an alias of chapters. |
| `py -3 -m bjj_pipeline organize` | Scrape a BJJ Fanatics product page (or a BrainLearns course page) and reorganize a local folder as a Jellyfin/TMM TV show (NFO, artwork, volumes, named chapters) |
| `py -3 -m bjj_pipeline match` | Match local folder names to BJJ Fanatics product URLs and write `bjjfanatics_matches.csv` |
| `py -3 -m bjj_pipeline chapters` | Detect title-card chapter starts, OCR titles, write sidecar CSVs, optionally embed chapters into the video |
| `py -3 -m bjj_pipeline transcribe` | Walk a video tree and complete each transcript: speech only when missing, container chapters, and `video_file` |
| `py -3 -m bjj_pipeline prepare` | Walk transcribed volumes, nest chapter speech; skip finished `transcript_raw`; `--llm` pares with Grok 4.3 (default staged cleanup then extract; `--method one-call` is the combined spec); `--video` limits to one file or folder; `--force` re-runs |
| `py -3 -m bjj_pipeline compare-llm` | Copy a user-specified sample of corpus volumes and compare vendors, or one-call vs staged on one lightweight SKU, without writing the live corpus |
| `py -3 -m bjj_pipeline scan` | Report library completeness (combined volumes, named chapters, NFO, playback, transcripts) and write a markdown drill-down |

### Coach-only advising (`coach_app`)

Python package imported from the repository root. Open the coach-only screens with `py -3 -m coach_app` in a browser on this machine. One [`CuratedStore`](coach_app/store.py) is the seam: the coach writes records, the **advisor** reads them. Tests inject a stand-in advisor; they do not name a vendor.

| Module | Purpose |
|--------|---------|
| `coach_app.store` | Local curated-store facade (instructionals, volumes, citations, topics, enrichment, units) |
| `coach_app.cleanup` | Nest speech under real chapters on a raw volume. Writes nothing to the store |
| `coach_app.statements` | Propose cleaned statements from a cleaned volume. Writes nothing to the store |
| `coach_app.citations` | Instructional ruleset, statement edits, playback path |
| `coach_app.enrichment` | Unify the enrichment seed; occupancy for named-move paths |
| `coach_app.topics` | Open or remove a topic; mark and welcome other-ruleset showings |
| `coach_app.placement` | Place citations on named moves; coach-authored citations |
| `coach_app.briefing` | Briefing memo for a topic (same-ruleset citations, caveats, disagreement) |
| `coach_app.system` | Choose how the topic is taught; set-asides; live-read system conflicts |
| `coach_app.design` | Design the unit on the mental map (named moves, systems, occupancy) |
| `coach_app.build` | Pack the map into a first Draft of classes and lessons |
| `coach_app.edit` | Edit the unit sheet (add, remove, drag, purpose lines) |
| `coach_app.library` | Custom lessons and unit history (copy to re-teach) |
| `coach_app.print_packet` | Duplex packet as page records (no PDF renderer in this package) |

Supporting material:

- `GLOSSARY.md` — coaching and instructional vocabulary
- `docs/adr/` — architecture decision records
- `docs/enrichment-seed/` — consensus seed imported into the live catalog
- `docs/volumes-awaiting-parse.md` — raw corpus volumes not yet curated
- `docs/agents/` — how agents use the issue tracker, labels, and domain docs
- `tests/` — pipeline tests (no ffmpeg, GPU, or real panoscribe) and `coach_app` tests at the store facade
- `metadata_scraper/tests/` — pytest suite for scrape, match, NFO, layout, and organize

Video files and transcript JSON typically live **outside** this repo. `CuratedStore()` is in-memory. `CuratedStore.open(location)` is a persisted store: a later runtime loads the same records, video root, and transcript folder without an import step. The first runtime imports the consensus enrichment seed; later runtimes keep catalog edits.

## Prerequisites

### System tools

- **Python 3.12+** (on Windows use the launcher: `py -3`)
- **ffmpeg** and **ffprobe** on `PATH` (required for chapter detection, embedding, reading container chapters, and `metadata_scraper` concat/remux)
- **panoscribe** installed for the same Python interpreter (required only for batch transcription)

### Python packages

Install the pipeline package with extras. `organize` is scrape/NFO/concat; `transcribe` is speech and title-card OCR; `all` is both:

```powershell
py -3 -m pip install -e ".[all]"
```

`transcribe` pulls in `numpy`, `opencv-python-headless`, `rapidocr`, and `panoscribe`. `panoscribe` also pulls in faster-whisper (and typically needs a CUDA-capable GPU for comfortable speed; CPU works but is slow). Chapter title OCR uses RapidOCR; speech OCR in panoscribe is off by default in the batch command.

`organize` pulls in `beautifulsoup4` and `lxml`. The scraper talks to BJJ Fanatics over HTTPS; ffmpeg is used when concatenating chapter files into volumes or remuxing chapter markers.

`coach_app` screens are served by Flask 3.1.3 and Jinja2 3.1.6 or newer (`flask` and `jinja2` in `requirements.txt`). Tests use `pytest` (`py -3 -m pip install pytest`, also listed in `metadata_scraper/requirements.txt`).

## Getting started

1. Clone the repository and open a shell in the repo root.
2. Confirm Python and ffmpeg:

   ```powershell
   py -3 --version
   ffmpeg -version
   ffprobe -version
   ```

3. Install the Python packages:

   ```powershell
   py -3 -m pip install -e ".[all]"
   ```
4. Confirm panoscribe (for transcription):

   ```powershell
   panoscribe --help
   ```

5. Run the unit tests:

   ```powershell
   py -3 -m pytest tests -q
   py -3 -m pytest metadata_scraper -c metadata_scraper\pytest.ini -v
   ```

`coach_app` has no install extra. Import it from the repository root, or open the local screens with `py -3 -m coach_app`. Install Flask and Jinja2 from `requirements.txt` before opening the screens, and install `pytest` if it is missing: `py -3 -m pip install pytest`.

## Coach-only advising

The pipeline leaves completed volume JSON on disk. `coach_app` reads that JSON, proposes cleaned statements, and admits citations the coach accepts into `CuratedStore`. Later steps (topic, briefing, Design, Build, Edit, print) all go through that store.

Open the screens from the repository root. The default store location is a `curated-store` directory next to the process; pass `--location` to choose another. Video root and transcript folder are set on the home screen and survive closing the application.

```powershell
py -3 -m coach_app
```

### Curation from a raw volume

`cleanup_volume` turns completed corpus JSON into a part list. `propose_statements` asks the advisor to draft cleaned statements and returns them without writing the store. `store.accept` is the write.

```python
import json
from pathlib import Path

from coach_app.cleanup import cleanup_volume
from coach_app.statements import StatementDrafter, propose_statements
from coach_app.store import CuratedStore

store = CuratedStore()
seed = json.loads(
    Path("docs/enrichment-seed/seed.json").read_text(encoding="utf-8")
)
store.import_enrichment_seed(seed)

# A later runtime is a new store pointed at the same local location:
# store = CuratedStore.open(r"path\to\curated-store")
# That first runtime imports the consensus seed; later runtimes keep catalog edits.
# store.set_video_root(r"path\to\video-library")
# store.set_transcript_folder("Half Guard Passing and Dynamic Pins")

raw = json.loads(Path(r"path\to\transcript.json").read_text(encoding="utf-8"))
cleaned = cleanup_volume(raw)
proposals = propose_statements(
    cleaned, StatementDrafter(), instructor="Instructor Name"
)
if proposals:
    citation = store.accept(
        proposals[0],
        instructional="Instructional Name",
        video_file=raw["video_file"],
        ruleset="gi",
    )
    store.correct(citation, movement="Closed guard")
```

`StatementDrafter` is the in-repo stand-in that drafts from the cleaned part. Tests inject their own advisor. Replace that collaborator when you wire a real advisor; keep the `draft(...)` shape the tests use.

Correct and remove after accept:

```python
store.correct(citation, step_bullets=("Frame the far hip.", "Cut the knee."))
store.remove(citation)
```

Playback uses the volume file name on the citation plus a video root and the transcript folder:

```python
playback = store.resolve_playback(
    citation,
    citation.showings[0],
    video_root=r"path\to\video-library",
    transcript_folder=r"path\to\transcript-corpus\that-show",
)
# playback.path, playback.speech_start, playback.available
```

### Topic, placement, briefing, Design, Build

```python
from coach_app.briefing import BriefingAdvisor, brief_topic
from coach_app.build import BuildAdvisor, convert
from coach_app.design import add_named_move, open_design
from coach_app.edit import class_cards, open_sheet
from coach_app.placement import PlacementAdvisor, enter_citations
from coach_app.print_packet import packet
from coach_app.system import choose_system
from coach_app.topics import open_topic

topic = open_topic(store, "Closed guard", "gi")
stored, placement = enter_citations(
    store, store.citations(), PlacementAdvisor()
)
memo = brief_topic(store, topic.name, topic.ruleset, BriefingAdvisor())
choose_system(store, topic, "tight waist")

named = next(
    node
    for node in store.search_enrichment("hip bump")
    if node.kind == "named move"
)
session = open_design(topic_name=topic.name, topic_ruleset=topic.ruleset)
session = add_named_move(store, session, named.id)
result = convert(store, session, BuildAdvisor())
if result.draft is not None:
    sheet = open_sheet(store, result.draft, mode="edit")
    cards = class_cards(store, sheet)
    pages = packet(session, sheet, store)
```

`enter_citations`, `brief_topic`, and `convert` take an advisor collaborator. The classes above are the in-repo stand-ins the tests use. `class_cards` is the class-card layout. `packet` returns page records (canvas landscape, then one portrait class card per class); rendering a PDF is out of this package. `convert` writes a Draft when the map is packable.

Search and browse the live enrichment catalog (the seed is copied once; later coach edits stay on the store):

```python
store.search_enrichment("hip bump")
store.browse_hierarchy()  # starting positions
store.rename_enrichment_node(node_id, "Hip bump sweep")
```

Custom lessons save when placed on a unit. Unit history is a snapshot the coach can copy to re-teach (`coach_app.library`).

### Coach-app tests

Tests assert through the public facade. They use fixtures and a stand-in advisor. They do not open video or run speech. Shell tests drive the local HTTP screens the way the coach would, then assert through `CuratedStore`.

```powershell
py -3 -m pytest tests/test_curated_store.py tests/test_persist_store.py tests/test_cleanup.py tests/test_propose_statements.py tests/test_enrichment.py tests/test_citations.py tests/test_topics.py tests/test_placement.py tests/test_briefing.py tests/test_system.py tests/test_design.py tests/test_build.py tests/test_edit.py tests/test_library.py tests/test_print_packet.py tests/test_coach_app_shell.py -q
```

## Typical pipeline workflow

Order is **match → organize (concat into volumes) → chapters if needed → transcribe → prepare → index**.

One command walks top-level instructional folders. Default stages are **match, organize, chapters, transcribe, prepare**. `detect` is an alias of the chapters stage. Chapters skips a volume that already has container chapters or a sidecar chapter file. A season that still looks like uncombined chapter files warns and skips chapters unless `--force-stage chapters`. Visual embed stays opt-in (`--embed`); `--apply` writes chapter sidecars only. `--llm` defaults on for `run` and upserts the extracted index after prepare. `--no-llm` is the nest-only pass and does not call the model or the index.

### One pipeline command

Dry-run a library (prints SKIP / RUN / FAIL; writes nothing; does not decode, Whisper, or call the xAI API):

```powershell
py -3 -m bjj_pipeline run --library "path\to\instructionals" --corpus "path\to\transcript-corpus"
```

Apply match, organize, chapters, transcribe, and prepare (and the index, because `--llm` defaults on). `--embed` is a separate flag for visual sidecar remux; `--apply` does not embed. `--no-llm` nests `transcript_raw` and skips the model and the index. When that applied run finishes, it rebuilds the transcript catalog with `py -3 tools/build_index.py` in the transcript repo (`--corpus` when that folder contains `tools/build_index.py`, otherwise the parent of a `library` corpus). A dry run leaves the catalog alone.

```powershell
py -3 -m bjj_pipeline run --library "path\to\instructionals" --corpus "path\to\transcript-corpus" --apply
```

Every command accepts the same flags. A flag the command does not use prints `note: <command> ignores --flag` when it was passed. `--dry-run` wins over `--apply`.

| Flag | Meaning |
|------|---------|
| `--library` | Video root. For organize, a show folder is a library of one show. `--folder` is an alias on organize. |
| `--corpus` | Transcript tree. Transcribe's output root and scan's transcript root. |
| `--video` | One file or folder. chapters and embed require a video. |
| `--url` | Product URL. Repeat for several products on one show. A library of more than one show rejects it. |
| `--matches` | Match CSV. On match, `--output` is an alias. Both with different paths is an error. |
| `--output` | Scan markdown, chapters CSV, or compare-llm directory. Other commands accept it and note that they ignore it. |
| `--apply` | Write. Default for run, organize, chapters, and embed is preview. transcribe, prepare, match, scan, and compare-llm write unless `--dry-run`. |
| `--dry-run` | Preview. Wins over `--apply`. |
| `--force` | Redo a selected stage whose own artifact already exists. Does not override a missing dependency. |
| `--force-stage match\|organize\|chapters\|transcribe\|prepare\|embed` | Run this stage even if it is already done, or the artifact it needs is missing. Other selected stages still run. `detect` is an alias of chapters. |
| `--stages` | Comma-separated stages for `run` (default match, organize, chapters, transcribe, prepare). |
| `--embed` | Visual remux of an existing sidecar. Does not scan. Not implied by `--apply`. |
| `--llm` / `--no-llm` | Staged extract. Default on for `run`, off for `prepare`. `--no-llm` nests only and does not call the model or the index. |
| `--method` | `staged` (default) or `one-call`. |
| `--provider` / `--model` | Chat vendor and model. Env: `BJJ_LLM_PROVIDER`, `BJJ_LLM_MODEL`. |
| `--extracted-index` | SQLite extracted index. Honored by `run` and `prepare`. |

| Stage | Needs | Skip when |
|-------|-------|-----------|
| match | — | That folder already has a product URL in the match CSV |
| organize | a product URL | The show folder already has `tvshow.nfo` and at least one `Season ##` folder |
| chapters | the volume file | Container chapters or a sidecar exist. Uncombined chapter files warn and skip unless `--force-stage chapters` |
| transcribe | container chapters or a sidecar | Every titled chapter already has `transcript_raw`. Inside `run`, a missing chapter artifact prints `SKIP (no chapters)` unless chapters succeeded in this run or `--force-stage transcribe` |
| prepare | Every real chapter already has `transcript_raw` | Nest is done. With `--llm` (staged), every chapter with speech already has a `transcript_cleaned` string and a `concepts` list. With `--method one-call`, those chapters also have `suggested_tags` |
| index | a `concepts` list, and the volume is not upserted yet | Printed as part of prepare when `--llm` is on. Not a command and not a `--stages` choice |
| embed | a sidecar CSV | Opt-in. A missing sidecar is FAIL, not a scan |

A CSV product URL is the organize URL with no yes/no prompt. One product URL per instructional folder. Missing URL outside a terminal fails that instructional's organize. Leftover multi-instructional bundle folders are out of this pipeline; flatten them by hand.

Organize concatenates per-chapter downloads into volumes (Fanatics titles; starts from each source file's duration). There is no operator path that splits a volume into chapter files or splits a bundle show.

Transcribe walks the **post-organize** tree (combined volumes under `Season ##`). Corpus JSON mirrors that tree under `--corpus`. A corpus written from pre-concat chapter files is not skip-stable after concat.

Prepare updates that existing corpus JSON in place after transcribe. It nests chapter speech, then drops Whisper `segments`. Default is nest-only (credits, neighbors, `transcript_raw`); it does not call the xAI API. Skip when every real chapter already has `transcript_raw`. `--video` limits the walk to one file or folder under `--library` (absolute path, or relative to `--library`).

`--llm` default method is **staged**: two Completer calls on the same `--provider` / `--model` (default still xAI `grok-4.3`). Cleanup uses [`docs/prepare-llm-cleanup.md`](docs/prepare-llm-cleanup.md) at low reasoning and writes only `transcript_cleaned`. Extract uses [`docs/prepare-llm-extract.md`](docs/prepare-llm-extract.md) at medium reasoning (posted when that provider already sends `reasoning_effort`; omitted on OpenAI and Anthropic) and writes `concepts` and `techniques`. Staged `suggested_tags` are derived in prepare from `concepts` and `main_ideas`. Cleanup skip when `transcript_cleaned` is a string; extract skip when `concepts` is a list; empty raw skips both; failed cleanup does not extract; failed extract keeps cleaned speech.

`--method one-call` keeps one Completer per chapter plus [`docs/prepare-llm-prompt.md`](docs/prepare-llm-prompt.md) at `reasoning_effort` low (when the adapter posts that field), writing `transcript_cleaned`, `concepts`, chapter `suggested_tags`, and `techniques`. Skip a chapter that already has `transcript_cleaned` as a string plus `concepts` and `suggested_tags` as lists; empty `transcript_raw` is not sent.

`--provider` and `--model` (and `BJJ_LLM_PROVIDER` / `BJJ_LLM_MODEL`) apply to one-call, cleanup, and extract. Dry-run does not call the API; `--force` or `--force-stage prepare` re-runs the selected method. Prepaid credits for the selected provider are required (`XAI_API_KEY`, `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY`); SuperGrok weekly quota is not used.

| Variable | Default | Meaning |
|----------|---------|---------|
| `XAI_API_KEY` | (unset) | Bearer token for `api.x.ai`. Buy prepaid credits in the xAI console. |
| `OPENAI_API_KEY` | (unset) | Bearer token for `api.openai.com`. |
| `ANTHROPIC_API_KEY` | (unset) | `x-api-key` for `api.anthropic.com`. |
| `BJJ_LLM_PROVIDER` | `xai` | Chat vendor: `xai`, `openai`, or `anthropic` (aliases `grok`, `gpt`, `claude`). |
| `BJJ_LLM_BASE_URL` | `https://api.x.ai/v1` | OpenAI-compatible chat base URL (xAI/OpenAI). Anthropic uses `https://api.anthropic.com`. |
| `BJJ_LLM_MODEL` | `grok-4.3` | Chat model id override. Defaults: xAI `grok-4.3`, OpenAI `gpt-5.4-mini`, Anthropic `claude-haiku-5-5`. |

Repair of an already-organized show stays `py -3 -m bjj_pipeline organize --repair`; it is not a pipeline stage.

### Detect if needed

The pipeline detect stage is the default walk: one start-and-title sample per volume, sidecar only. Review the CSVs, then optionally embed. For a single volume outside the pipeline:

```powershell
py -3 -m bjj_pipeline chapters "path\to\Season 01\S01E01 - Volume 1.webm" 000000
py -3 -m bjj_pipeline chapters --apply "path\to\Season 01\S01E01 - Volume 1.webm"
```

Pipeline `--embed` is the same visual remux, still opt-in after `--apply`.

## Pipeline usage

All commands below are run from the repository root. On Windows prefer `py -3`; bare `python` may be the Windows Store stub.

### Organize instructionals

`py -3 -m bjj_pipeline organize` scrapes a BJJ Fanatics product page and reorganizes a local show folder for Jellyfin / TinyMediaManager: `tvshow.nfo`, posters, `Season ##` folders, episode NFO, and (when timestamps exist) named chapter markers. Default is a dry-run.

Show folders on disk are short (`Danaher - ETS Arm Bars`). `tvshow.nfo` `<title>` and episode filenames stay the full instructional name. Organize will rename a long show folder to the short dest and will not restore the long folder name. Keep `Season 01`.

Dry-run one show (searches Fanatics and asks you to confirm the URL in a terminal):

```powershell
py -3 -m bjj_pipeline organize --folder "path\to\Show Title by Instructor"
```

Pass the product URL when you already know it:

```powershell
py -3 -m bjj_pipeline organize --folder "path\to\Show Title by Instructor" --url "https://bjjfanatics.com/products/the-handle"
```

Write files:

```powershell
py -3 -m bjj_pipeline organize --folder "path\to\Show Title by Instructor" --url "https://bjjfanatics.com/products/the-handle" --apply
```

One product URL per instructional folder (not keyed per-season URLs). Chapter downloads are always concatenated into volumes with Fanatics chapter titles when names exist (starts from each source file's duration). Leftover bundle folders with several instructionals inside are not organized as one show.

Useful flags:

| Flag | Default | Meaning |
|------|---------|---------|
| `--apply` | off | Write files. Without it, print the plan and exit |
| `--url` | search + confirm | Product URL for this instructional folder |
| `--container` | `keep` | Keep the original container, or remux/concat to `mkv` |
| `--extras-policy` | `extras` | Move unmatched leftover videos into `extras/`, or `skip` to leave them |
| `--skip-chapters` | off | Do not inject chapter markers. Segmented files still concatenate into volumes |
| `--season-order` | publish date | Comma-separated child folder names overriding season numbers |
| `--repair` | off | Scan the show, print a checklist, and apply only the fixes you confirm |
| `--repair-steps` | prompt | With `--repair`, apply `all` or letters such as `"B, C"` without a prompt |
| `--json` | off | Print the plan as JSON |
| `--ffmpeg` / `--ffprobe` | `PATH` | Override binaries |

Repair an already-organized show (checklist on stderr; confirm letters, or pass `--repair-steps`):

```powershell
py -3 -m bjj_pipeline organize --folder "path\to\Show Title by Instructor" --repair
py -3 -m bjj_pipeline organize --folder "path\to\Show Title by Instructor" --repair --repair-steps all
```

Repair letters: **B** show NFO and artwork, **C** season folders, **D** combine chapter clips, **E** write chapter markers, **F** rename episodes and write episode NFO, **G** move leftovers into `extras/`.

### Match folders to Fanatics URLs

`py -3 -m bjj_pipeline match` searches BJJ Fanatics for each top-level folder under `--library` and writes `folder_path,product_url` CSV to `--output`. Folders that already have a product URL in that CSV are skipped unless `--force`. The pipeline command uses the same CSV as organize's product URL (no confirm prompt). Matching prefers the specific instructional product over a store listing titled as a bundle.

```powershell
py -3 -m bjj_pipeline match --library "path\to\instructionals" --output "path\to\bjjfanatics_matches.csv"
py -3 -m bjj_pipeline match --library "path\to\instructionals" --output "path\to\bjjfanatics_matches.csv" --force
```

### Detect and embed chapters

Scan a video for title cards and write sidecar CSVs (no remux yet):

```powershell
py -3 -m bjj_pipeline chapters "path\to\Volume 1.webm" 000000
```

Useful detection options:

| Flag | Default | Meaning |
|------|---------|---------|
| `--fraction` | `0.75` | Frame matches when more than this share of pixels hit the plate color |
| `--gap` | `30` | Minimum seconds between chapter starts |
| `--min-seconds` | `10` | Merge chapters shorter than this |
| `--title-seconds` | `6` | How long after a card starts to OCR title slides |
| `--samples` | — | Known title-card timestamps; pick plate color from those frames |
| `--force` | off | Re-run the start-and-title scan even when a times sidecar exists |
| (omit hex and `--samples`) | — | Auto: histogram of color concentration and dark saturation |

An existing `<stem>_chapters.csv` skips the scan unless `--force`. Container-chapter skip is not part of this command.

Embed existing sidecars (skips rescan when the chapter CSV is present):

```powershell
py -3 -m bjj_pipeline chapters --apply "path\to\Volume 1.webm"
```

Detect and embed in one step when the chapter CSV is missing:

```powershell
py -3 -m bjj_pipeline chapters "path\to\Volume 1.webm" 000000 --apply
```

Outputs next to the video:

- `<stem>_chapters.csv` — `Chapter,StartTimestamp,EndTimestamp`
- `<stem>_chapternames.csv` — volume stem and OCR titles

Embedding copies streams (no re-encode) and replaces the original only after ffprobe confirms the new chapters.

### Probe title-card color frames

Standalone corner-pixel HSV scan (debugging / picking a hex):

```powershell
py -3 -m bjj_pipeline.find_color_frames "path\to\Volume 1.webm" 000000
```

### Batch-transcribe a video tree

```powershell
py -3 -m bjj_pipeline transcribe --library "path\to\videos" --corpus "path\to\transcript-corpus"
```

The positional form is still accepted:

```powershell
py -3 -m bjj_pipeline transcribe "path\to\videos" "path\to\transcript-corpus"
```

Behavior:

- Recursively finds `.mp4`, `.mkv`, `.avi`, `.mov`, `.webm`, `.m4v`, `.flv`, `.wmv`
- Mirrors the folder tree under `output_dir` as `.json`
- Requests speech only when a titled chapter is missing `transcript_raw`, unless `--force`
- `--force` re-runs speech only; chapters and `video_file` still stamp in the same transcript write
- Passes hard words from that volume’s container chapter titles as faster-whisper hotwords when speech runs
- Copies container chapters when the stored list is missing or differs; keeps existing chapters when the container is empty
- Writes `video_file` (basename including extension) when missing, empty, or different
- Leaves finished volumes untouched unless `--force`; delete a transcript to get new speech
- Prints created/updated/failed lines and a final Created / Updated / Unchanged / Failed summary
- Exit status 0 when every volume succeeds or is unchanged; 1 when any volume fails

Options:

| Flag | Meaning |
|------|---------|
| `--ocr` / `--no-ocr` | On-screen OCR for speech requests only (default: off) |
| `--force` | Re-run speech even when nested `transcript_raw` already exists |
| `--video` | Limit to this video file or folder under `input_dir` |

On Windows, paths of 260+ characters are opened with the `\\?\` extended-length prefix so long mirrored corpus paths still work when Long Paths are disabled. Speech scratch JSON is written under the system temp directory so a long volume name cannot push that scratch path over the limit.

### Compare LLM vendors on a sample

`py -3 -m bjj_pipeline compare-llm` copies **user-specified** corpus JSON volumes into `--out/<provider>/`, strips prior `transcript_cleaned` / `concepts` / `suggested_tags` / `techniques`, and runs the same `--llm` prepare against each vendor. The live corpus is not written. `--max-chapters` caps chapters per volume, per provider (or per method). Staged spends two Completer calls per chapter. A $5 prepaid key can cover a diverse sample.

A **method bake-off** is a separate path: `--methods one-call,staged` with one `--provider` and one `--model` (one lightweight SKU) writes `--out/one-call/` and `--out/staged/`. Both methods use that same pair. The live corpus is not written. The report places cleaned length, `concepts`, named moves, and `techniques` counts from each method next to each other, plus the usual bake-off metrics. Do not mix vendors or mix model IDs inside this bake-off. Vendor-vs-vendor compare stays `--providers`.

Set the keys in the process environment (PowerShell session, not the repo):

```powershell
$env:XAI_API_KEY = "xai-..."
$env:OPENAI_API_KEY = "sk-..."
$env:ANTHROPIC_API_KEY = "sk-ant-..."
```

Dry-run prints the sample, chapter counts, and which keys are set:

```powershell
py -3 -m bjj_pipeline compare-llm --corpus "path\to\transcript-corpus" --out "path\to\llm-bakeoff" --volume "Arm Bars Enter The System by John Danaher\Season 01\S01E01 - Volume 1.json" --dry-run
```

Run the sample (repeat `--volume`, or pass `--volumes-file` with one corpus-relative JSON path per line):

```powershell
py -3 -m bjj_pipeline compare-llm --corpus "path\to\transcript-corpus" --out "path\to\llm-bakeoff" --library "path\to\instructionals" --volume "Arm Bars Enter The System by John Danaher\Season 01\S01E01 - Volume 1.json" --max-chapters 6
```

Writes `--out/report.json` and `--out/report.md` with per-chapter concepts, tags, named moves, and cleaned length by provider. Also writes `--out/metrics.json` and `--out/metrics.md`: raw-token coverage, novel-token rate, cleaned/raw length, leftover timestamps, out-of-bounds time ranges, duplicate `named_move`, starred guesses, empty extract on move-like titles, and the ten chapters with the lowest pairwise cleaned-text F1. Rebuild those files without API calls with `--from-existing`. Default `--providers` is `xai,openai,anthropic`. Defaults: Grok 4.3 (low reasoning), `gpt-5.4-mini`, `claude-haiku-5-5`.

One vendor on the live corpus stays `py -3 -m bjj_pipeline prepare --llm --provider openai`.

Compare one-call vs staged on copies of the same volumes (one provider, one model):

```powershell
py -3 -m bjj_pipeline compare-llm --corpus "path\to\transcript-corpus" --out "path\to\method-bakeoff" --methods one-call,staged --provider xai --model grok-4.3 --volume "Arm Bars Enter The System by John Danaher\Season 01\S01E01 - Volume 1.json"
```

### Scan library completeness

Walk a video library and a mirrored transcript tree, print aggregate percents, and write a markdown drill-down of every video or instructional that does not meet the rubric:

```powershell
py -3 -m bjj_pipeline scan --library "path\to\video-library" --corpus "path\to\transcript-corpus"
```

The positional form is still accepted:

```powershell
py -3 -m bjj_pipeline scan "path\to\video-library" "path\to\transcript-corpus"
```

Checks:

| Check | Meeting means |
| --- | --- |
| Combined into volumes | One file per volume, not a per-chapter clip (`id-vol-ch-` names, `NN.NN - title` names, volume part files, or a Jellyfin SxxEyy file whose title is not Volume/DVD and that has no container chapters). One named chapter is a complete volume |
| Named chapters | One or more container chapters with at least one title other than generic `Chapter N` |
| Video NFO | Sidecar `.nfo` next to the video |
| Instructional NFO | `tvshow.nfo` in that show folder under the library root |
| Play without errors | ffprobe opens the file, and an ffmpeg sample decode at the start and midpoint reports no error |
| Corresponding transcript | Mirrored `.json` exists under the transcript root |
| Prepare complete | Nest (`transcript_raw` on real chapters) **and** staged `--llm` (`transcript_cleaned` string and `concepts` list on chapters with speech). Missing either half fails the volume; the drill-down names the missing half |

The drill-down is written to `completeness_scan_results_<date-time>.md` in the repository root. Pass `--output` to choose another path. Pass `--skip-decode` to open each file with ffprobe only.

## Project layout

```text
.
├── AGENTS.md                 # Pointers for coding agents
├── GLOSSARY.md               # Domain vocabulary
├── README.md
├── pyproject.toml            # extras: organize, transcribe, all (installs bjj_pipeline)
├── bjj_pipeline/             # py -m bjj_pipeline match|organize|chapters|scan|transcribe|prepare|run
│   ├── organizer/            # Scrape, match, NFO, concat
│   ├── run_pipeline.py
│   ├── generate_chapters.py
│   ├── batch_panoscribe.py
│   └── completeness_scan.py
├── coach_app/                # Coach-only advising; py -3 -m coach_app
│   ├── __main__.py           # Local screens on this machine
│   ├── app.py                # Shell, home, and settings
│   ├── store.py              # CuratedStore facade
│   ├── cleanup.py
│   ├── statements.py
│   └── ...                   # topics, placement, briefing, design, build, edit, library, print
├── metadata_scraper/         # Organizer tests (pytest.ini pythonpath)
│   └── tests/
├── docs/
│   ├── adr/                  # Accepted decisions
│   ├── agents/               # Issue tracker, triage labels, domain docs
│   ├── enrichment-seed/      # seed.json imported into the live catalog
│   └── volumes-awaiting-parse.md
└── tests/                    # Pipeline tests and coach_app facade tests
```

`pyproject.toml` installs `bjj_pipeline`. `coach_app` is a sibling package used from the repository root; it is not an install extra yet.

## Tests

Pipeline tests use temporary trees and stand-in probes (no ffmpeg, GPU, or real panoscribe). Coach-app tests use fixtures and a stand-in advisor (no video or speech). Shell tests drive HTTP, then assert through the store:

```powershell
py -3 -m pytest tests -q
py -3 -m pytest metadata_scraper -c metadata_scraper\pytest.ini -v
```

## Domain and design docs

- **[`GLOSSARY.md`](GLOSSARY.md)** — use these terms (instructor, volume, chapter, citation, curated store, topic, system, …) in issues and code talk.
- **[`docs/adr/`](docs/adr/)** — [ADR 0001](docs/adr/0001-sample-a-volume-once-for-chapter-starts.md): sample each volume once when detecting chapter starts. [ADR 0002](docs/adr/0002-skip-pipeline-stage-when-artifact-exists.md): skip a finished stage unless forced.
- **[`docs/enrichment-seed/`](docs/enrichment-seed/)** — consensus seed for hierarchy browse and dimensional search. Import once into `CuratedStore`; later edits stay on the live catalog.
- **[`docs/agents/`](docs/agents/)** — GitHub issues via `gh`, triage labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`), and how agents should read the glossary before exploring.

The pipeline writes the raw corpus. `coach_app` is the advising package that admits volumes into the curated store.

## Notes and limits

- `py -3 -m coach_app` opens the coach-only screens in a browser on this machine. `CuratedStore.open(location)` is a persisted store so a later runtime loads the same records. This package does not name a database engine or an application framework.
- Throwaway prototypes under `prototypes/` are not product code.
- Close the target video in players before `py -m bjj_pipeline chapters --apply`, pipeline `--embed`, or `py -m bjj_pipeline organize --apply`, or Windows may refuse to replace the file.
- `py -m bjj_pipeline match` takes `--library` and `--output`; it does not hardcode a disk path.
- `py -m bjj_pipeline organize` without `--url` needs a terminal so it can confirm a Fanatics lookup, unless a matching row in `bjjfanatics_matches.csv` already has a product URL (the pipeline uses that URL with no prompt). `--url` may be a `brainlearns.org` course page when the Fanatics product is gone; that scrape uses Part headings as untimed volume contents. `--url` may also be a local `file://` course JSON (or a course PDF with a sibling `.json`) printed from a Fanatics player.
- Automatic title-card detection can miss plates held for less than about one second.
- A hex plate that fails coverage can fall back to a dark-saturated pixel test (high saturation, low value).
- `py -m bjj_pipeline transcribe` treats two videos that differ only by extension and would share one JSON path as a failure (nothing written for that pair).
- Corpus JSON and video roots are machine-local; they are not committed here.

## License

No license file is present in this repository yet. Clarify ownership and reuse terms before redistributing.
