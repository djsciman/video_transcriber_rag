---
status: accepted
---

# Skip a pipeline stage when its artifact exists

The corpus-prep command walks a library of instructionals. Re-searching Fanatics, concatenating volumes, or re-running Whisper on a finished show is waste. A second run should fill gaps only.

Each selected stage prints SKIP when its artifact already exists, RUN when it would work, and FAIL when it cannot. Omitting `--apply` on `run` is a dry run that prints those labels without writing files, decoding a volume, or starting speech. `--force` redoes a selected stage whose own artifact already exists. `--force-stage` does that and also runs the stage when the artifact it needs is missing. It does not limit the run to that stage. Visual embed of sidecar chapter files is `--embed` and is not implied by `--apply`.

Skip artifacts today: match skips a folder that already has a product URL in the match CSV; organize skips when `tvshow.nfo` and at least one `Season ##` folder are on disk; chapters (the stage formerly called detect; `detect` remains an alias) skips a volume that already has container chapters or a sidecar. Uncombined chapter-file seasons warn and skip unless `--force-stage chapters` (or `--force-stage detect`). Transcribe skips when every titled chapter in the mirrored JSON already has `transcript_raw`. A missing artifact blocks the next stage unless that artifact is already on disk or `--force-stage` names the blocked stage. Chapters is in the default stages. Visual embed stays `--embed`. The index step is part of prepare when `--llm` is on (the default for `run`).

## Considered options

- Always re-run every stage. Rejected because Whisper and concat dominate the wait.
- Using organize repair letters as the skip oracle. Rejected because a letter can be true when the product page has no timestamps.
- Treating `--apply` as embed. Rejected so OCR titles can be reviewed in sidecars before they go into the volume.

## Consequences

A corpus built from pre-concat chapter files is not skip-stable after organize concatenates those clips into volumes. Force on transcribe re-runs speech only; chapter and `video_file` stamps still happen in the same write. Force organize re-plans; repair stays a separate operator path. Prepare `--llm` skip is per chapter (`transcript_cleaned`); see ADR-0005. An applied `run` that reaches the end of the folder walk then runs `py -3 tools/build_index.py` with its working directory set to the transcript repo that contains that script. A dry run and a usage error before the walk do not.
