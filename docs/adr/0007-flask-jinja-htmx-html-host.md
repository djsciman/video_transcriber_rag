---
status: accepted
---

# Flask + Jinja2 + vendored htmx as the HTML host

The three-job coach shell needs in-place find-list updates after Accept, Curate, and Convert, while tests still POST HTML and assert `ExtractedIndex` / `CuratedStore`. The live spec-70 shell is stdlib `ThreadingHTTPServer` and HTML strings.

The implementation spec pins **Flask 3.1.3**, **Jinja2 3.1.6 or newer**, and **vendored htmx 2.x**. Bind `127.0.0.1`. Debug and the reloader stay off. Accept, Curate, and Convert stay HTML form posts. htmx swaps the find-list fragment in place so hop chips stay put. FastAPI and its docs UI stay out. The README still names a coach-only advising application.

Vendored **Alpine.js** (3.14.8 or newer 3.x) is only for client filter of an already-shown find list and for the native HTML `<dialog>` confirm. Design stays in-page JS.

Locked on [Grilling: Pin the HTML host and filter/confirm library](https://github.com/djsciman/video_transcriber_rag/issues/136).

## Considered options

- Stay on stdlib `http.server`. Rejected: in-place fragment swap after Accept, Curate, and Convert is a spec requirement; a hand-rolled fragment host repeats Flask plus htmx.
- Starlette + Uvicorn + python-multipart. Rejected: interchangeable HTML host with Flask; extra ASGI process and form parser for sync facade tests on Python 3.12.
- FastAPI as the coach-facing host. Rejected: OpenAPI docs UI is extra chrome the coach should not see.
- Lit for filter and confirm. Rejected: web components are more than chips and a native `<dialog>`.
- NiceGUI, Streamlit, Dash, Gradio, Flet, Reflex. Rejected on [Review: UI/UX Research Findings, Prototype Evaluation, and Design Decisions](https://github.com/djsciman/video_transcriber_rag/issues/89).

## Consequences

Job screens are not rewritten on this map. JS is vendored (no CDN in production). Flask, Jinja2, htmx, and Alpine stay implementation names and stay out of `GLOSSARY.md`.
