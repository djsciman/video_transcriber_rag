"""Local coach-only application opened in a browser on this machine."""

from __future__ import annotations

import argparse
import inspect
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlparse

from flask import Flask, abort, g, redirect, render_template, request, send_file
from werkzeug.serving import make_server

from coach_app.citations import resolve_video_playback
from coach_app.marks import ICON_CREDIT, MARK_SCRIPT, commons_in_use, photo_file_for_slug
from coach_app.settings import (
    extracted_index_path,
    set_extracted_index_path,
    set_queue_columns,
    transcript_folder as saved_transcript_folder,
    video_root as saved_video_root,
)
from coach_app.leave_script import LEAVE_SCRIPT
from coach_app.store import CuratedStore

DEFAULT_LOCATION = Path.home() / ".coach_app" / "curated-store"
_PACKAGE = Path(__file__).resolve().parent
_CSS = (_PACKAGE / "shell.css").read_text(encoding="utf-8")


@dataclass(frozen=True)
class Screen:
    name: str
    path: str
    label: str
    get: Callable[[CuratedStore], str] | None = None
    post: Callable[[CuratedStore, dict[str, list[str]]], str] | None = None


SCREENS: list[Screen] = []


def add_screen(screen: Screen) -> Screen:
    SCREENS.append(screen)
    return screen


def nav_items() -> tuple[Screen, ...]:
    return tuple(screen for screen in SCREENS if screen.label)


def screen_for(path: str) -> Screen | None:
    for screen in SCREENS:
        if screen.path == path:
            return screen
    return None


_JOBS = (
    ("accept", "/accept", "Accept"),
    ("curate", "/curate", "Curate"),
    ("build", "/build", "Build a unit"),
)


def render_shell(*, title: str, current: str, body: str) -> str:
    tabs = [
        {"path": path, "label": label, "current": name == current}
        for name, path, label in _JOBS
    ]
    return render_template(
        "shell.html",
        title=title,
        css=_CSS,
        tabs=tabs,
        body=body,
        leave_script=LEAVE_SCRIPT,
        video_root=saved_video_root() or "",
        transcript_folder=saved_transcript_folder() or "",
        extracted_index=_extracted_index_value(),
        icon_credit=ICON_CREDIT,
        commons_credits=commons_in_use(),
        mark_script=MARK_SCRIPT,
    )


def render_accept(app: CoachApp, fields: dict[str, list[str]]) -> str:
    from coach_app.ui_accept import accept_body

    partial = request.headers.get("HX-Request", "").lower() == "true"
    body = accept_body(
        fields,
        embedder=app.embedder,
        chat=app.chat,
        store=app.store,
        partial=partial,
    )
    if partial:
        return body
    return render_shell(title="Accept", current="accept", body=body)


def post_accept(app: CoachApp, fields: dict[str, list[str]]) -> str:
    from coach_app.ui_accept import post_accept as write_accept

    return write_accept(
        fields, embedder=app.embedder, chat=app.chat, store=app.store
    )


def save_settings(store: CuratedStore, fields: dict[str, list[str]]) -> str:
    if "video_root" in fields:
        store.set_video_root(_optional(fields.get("video_root", [""])[0]))
    if "transcript_folder" in fields:
        store.set_transcript_folder(_optional(fields.get("transcript_folder", [""])[0]))
    if "extracted_index" in fields:
        set_extracted_index_path(_optional(fields.get("extracted_index", [""])[0]))
    if "queue_column" in fields:
        set_queue_columns(fields.get("queue_column") or [])
    target = _optional((fields.get("return_to") or [""])[0]) if "return_to" in fields else None
    if (
        target
        and target.startswith("/")
        and not target.startswith("//")
        and "://" not in target
        and "\\" not in target
    ):
        return target
    return "/"


def _extracted_index_value() -> str:
    location = extracted_index_path()
    if location is None:
        return ""
    return str(location)


def _optional(value: str) -> str | None:
    stripped = value.strip()
    return stripped or None


def _invoke(fn, app: "CoachApp", fields: dict[str, list[str]]):
    args = []
    for name, param in inspect.signature(fn).parameters.items():
        if param.kind in {
            inspect.Parameter.KEYWORD_ONLY,
            inspect.Parameter.VAR_KEYWORD,
            inspect.Parameter.VAR_POSITIONAL,
        }:
            continue
        if name == "app":
            args.append(app)
        elif name == "store":
            args.append(app.store)
        elif name == "fields":
            args.append(fields)
        elif not args:
            args.append(app.store)
        else:
            args.append(fields)
    return fn(*args)


def _call_get(screen: Screen, app: "CoachApp", fields: dict[str, list[str]]) -> str:
    get = screen.get
    if get is None:
        raise RuntimeError("screen has no get")
    return _invoke(get, app, fields)


add_screen(Screen("entry", "/", "", get=render_accept, post=post_accept))
add_screen(Screen("accept", "/accept", "", get=render_accept, post=post_accept))
add_screen(Screen("settings", "/settings", "", post=save_settings))
import coach_app.ui_topics
import coach_app.ui_curate  # noqa: E402
from coach_app import ui_finder
import coach_app.ui_placement
import coach_app.ui_briefing
import coach_app.ui_design
import coach_app.ui_sheet
import coach_app.ui_library
import coach_app.ui_print
import coach_app.ui_build  # noqa: E402


class CoachApp:
    """Serve the coach screens against one curated store on localhost."""

    def __init__(
        self,
        location,
        host: str = "127.0.0.1",
        port: int = 0,
        *,
        embedder=None,
        chat=None,
    ) -> None:
        self.location = Path(location)
        self.store = CuratedStore.open(self.location)
        self.chat = chat
        self.finder_walk = {
            "start": "",
            "type_of_move": "",
            "end": "",
            "query": "",
            "position": "",
            "sweep": "",
            "submission": "",
            "instructor": "",
            "ruleset": "",
        }
        self.library_walk = {"start": "", "type_of_move": "", "end": ""}
        self.library_search = {
            "position": "",
            "sweep": "",
            "submission": "",
            "instructor": "",
            "ruleset": "",
            "query": "",
            "ran": "",
        }
        self.curate: dict = {}
        self.design_ui: dict = {}
        self.sheet_ui: dict = {}
        self.embedder = embedder
        self.wsgi = _flask_app(self)
        self.httpd = make_coach_server(self.wsgi, host, port)
        self._thread: Thread | None = None

    @property
    def url(self) -> str:
        host, port = self.httpd.server_address
        if isinstance(host, bytes):
            host = host.decode()
        if host in {"0.0.0.0", "::", ""}:
            host = "127.0.0.1"
        return f"http://{host}:{port}"

    def start(self) -> CoachApp:
        self._thread = Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def wait(self) -> None:
        """Block until the server thread ends.

        Join in short steps. On Windows a join with no timeout does not
        notice Ctrl+C, so the process would keep serving.
        """
        thread = self._thread
        if thread is None:
            return
        while thread.is_alive():
            thread.join(timeout=0.2)

    def __enter__(self) -> CoachApp:
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()


def make_coach_server(flask_app: Flask, host: str, port: int):
    """Serve the coach on this machine. Debug and the reloader stay off."""
    flask_app.debug = False
    flask_app.config["DEBUG"] = False
    return make_server(host, port, flask_app, threaded=True)


def _flask_app(coach: CoachApp) -> Flask:
    flask_app = Flask(
        "coach_app",
        template_folder=str(_PACKAGE / "templates"),
        static_folder=str(_PACKAGE / "static"),
        static_url_path="/static",
    )
    flask_app.debug = False
    flask_app.config["DEBUG"] = False
    logging.getLogger("werkzeug").setLevel(logging.ERROR)

    @flask_app.route("/instructor-photo/<slug>", methods=["GET"])
    def instructor_photo(slug: str):
        path = photo_file_for_slug(slug)
        if path is None:
            abort(404)
        return send_file(path, conditional=True)

    @flask_app.route("/media", methods=["GET"])
    def media():
        path = _media_path(
            request.args.get("video_file", ""),
            request.args.get("transcript_folder", ""),
        )
        if path is None:
            abort(404)
        return send_file(path, conditional=True)

    @flask_app.route("/", defaults={"subpath": ""}, methods=["GET", "POST"])
    @flask_app.route("/<path:subpath>", methods=["GET", "POST"])
    def dispatch(subpath: str):
        g.mark_nodes = coach.store.enrichment_nodes()
        path = f"/{subpath}" if subpath else "/"
        screen = screen_for(path)
        if request.method == "POST":
            if screen is None or screen.post is None:
                return "Not found", 404, {"Content-Type": "text/plain; charset=utf-8"}
            fields = {key: request.form.getlist(key) for key in request.form}
            _drop_repeated_hops(fields)
            g.instructor_upload = _thumbnail_bytes()
            location = _invoke(screen.post, coach, fields)
            stayed = _window_stay(coach, fields, location)
            if stayed is not None:
                return stayed
            return redirect(location, code=303)
        if screen is None or screen.get is None:
            return "Not found", 404, {"Content-Type": "text/plain; charset=utf-8"}
        fields = {key: request.args.getlist(key) for key in request.args}
        _drop_repeated_hops(fields)
        return _call_get(screen, coach, fields)

    return flask_app


_WINDOW_STAY = {"save", "save_and_accept", "update_corpus", "write_corpus"}


def _drop_repeated_hops(fields: dict[str, list[str]]) -> None:
    from coach_app.field_grid import ADVANCED_SEARCH_HOPS, drop_repeated

    for name, _label, _long in ADVANCED_SEARCH_HOPS:
        if name in fields:
            fields[name] = drop_repeated(list(fields.get(name) or []))


def _window_stay(coach: CoachApp, fields: dict[str, list[str]], location: str):
    """Save buttons replace a status line. The sliding window itself stays put."""
    if request.headers.get("HX-Request", "").lower() != "true":
        return None
    action = (fields.get("action") or [""])[0]
    if action not in _WINDOW_STAY or not isinstance(location, str):
        return None
    if not location.startswith("/") or location.startswith("//"):
        return None
    if action == "save_and_accept" and request.path == "/curate":
        return _aside_inner(_render_location(coach, location))
    message = {
        "save": "Saved.",
        "save_and_accept": "Saved and accepted.",
        "update_corpus": "Corpus updated.",
        "write_corpus": "Corpus updated.",
    }[action]
    return (
        f'<p id="sitting-status" class="save-status">{message}</p>',
        200,
        {"Content-Type": "text/html; charset=utf-8"},
    )


def _render_location(coach: CoachApp, location: str) -> str:
    parsed = urlparse(location.split("#", 1)[0])
    query = {
        key: values
        for key, values in parse_qs(parsed.query, keep_blank_values=True).items()
    }
    path = parsed.path or "/"
    if path in {"/", "/accept"}:
        from coach_app.ui_accept import accept_body

        body = accept_body(
            query,
            embedder=coach.embedder,
            chat=coach.chat,
            store=coach.store,
            partial=False,
        )
        return render_shell(title="Accept", current="accept", body=body)
    if path == "/curate":
        from coach_app.ui_curate import render_technique_queue

        return render_technique_queue(coach, query, partial=False)
    return ""


def _aside_inner(markup: str) -> str:
    marker = '<aside class="detail-window'
    start = markup.find(marker)
    if start < 0:
        return markup
    open_end = markup.find(">", start)
    close = markup.rfind("</aside>")
    if open_end < 0 or close < open_end:
        return markup
    return markup[open_end + 1 : close]


def _thumbnail_bytes() -> bytes | None:
    photo = request.files.get("thumbnail") if request.files else None
    if photo is None or not (photo.filename or "").strip():
        return None
    return photo.read(2_000_001)


def _media_path(video_file: str, folder: str) -> Path | None:
    if not isinstance(video_file, str) or not isinstance(folder, str):
        return None
    video_file = video_file.strip()
    folder = folder.strip()
    if not video_file:
        return None
    video = Path(video_file)
    transcript = Path(folder)
    if video.is_absolute() or transcript.is_absolute():
        return None
    if ".." in video.parts or ".." in transcript.parts:
        return None
    root_raw = saved_video_root()
    if not root_raw:
        return None
    root = Path(root_raw).resolve()
    path, _start, available = resolve_video_playback(
        video_root=root,
        transcript_folder=folder,
        video_file=video_file,
        speech_start=0,
    )
    if not available:
        return None
    resolved = path.resolve()
    if resolved != root and root not in resolved.parents:
        return None
    return resolved


def _durable_store_location(location: Path) -> Path:
    location = location.expanduser()
    if location != DEFAULT_LOCATION:
        return location
    target = location / "state"
    if target.is_file():
        return location
    previous = Path.cwd() / "curated-store" / "state"
    if previous.is_file():
        location.mkdir(parents=True, exist_ok=True)
        target.write_bytes(previous.read_bytes())
    return location


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Open the coach-only advising application in a browser on this machine."
    )
    parser.add_argument(
        "--location",
        default=str(DEFAULT_LOCATION),
        help="Curated store location (default: ~/.coach_app/curated-store).",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Listen on this machine only (default: 127.0.0.1).",
    )
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    location = _durable_store_location(Path(args.location))
    app = CoachApp(location, host=args.host, port=args.port)
    app.start()
    from coach_app.settings import extracted_index_path, settings_path

    print(f"Coach advising is open at {app.url} on this machine.")
    print(f"Curated store (units, lessons, history): {location}")
    print(f"Settings: {settings_path()}")
    index = extracted_index_path()
    print(f"Extracted index: {index if index is not None else '(set in Settings)'}")
    try:
        app.wait()
    except KeyboardInterrupt:
        app.stop()
    else:
        app.stop()
    return 0
