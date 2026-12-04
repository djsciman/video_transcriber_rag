"""Local coach-only application opened in a browser on this machine."""

from __future__ import annotations

import argparse
import html
import inspect
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode

from flask import Flask, redirect, request
from werkzeug.serving import make_server

from coach_app.settings import (
    extracted_index_path,
    set_extracted_index_path,
    transcript_folder as saved_transcript_folder,
    video_root as saved_video_root,
)
from coach_app.store import CuratedStore

DEFAULT_LOCATION = Path.cwd() / "curated-store"
_CSS = (Path(__file__).with_name("shell.css")).read_text(encoding="utf-8")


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
    tabs = []
    for name, path, label in _JOBS:
        current_attr = ' aria-current="page"' if name == current else ""
        tabs.append(
            f'<a role="tab" href="{html.escape(path, quote=True)}"{current_attr}>'
            f"{html.escape(label)}</a>"
        )
    links = []
    for screen in nav_items():
        current_attr = ' aria-current="page"' if screen.name == current else ""
        links.append(
            f'<a href="{html.escape(screen.path, quote=True)}"{current_attr}>'
            f"{html.escape(screen.label)}</a>"
        )
    nav = "\n".join(links)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f"<title>{html.escape(title)}</title>\n"
        f"<style>{_CSS}</style>\n"
        "</head>\n"
        "<body>\n"
        '<div class="page">\n'
        "<header>\n"
        "<h1>Advising</h1>\n"
        '<p class="meta">Coach-only. Students never use this application.</p>\n'
        '<div class="job-bar">\n'
        '<div class="job-tabs" role="tablist" aria-label="Jobs">\n'
        + "\n".join(tabs)
        + "\n</div>\n"
        '<button type="button" class="settings-button" popovertarget="settings-panel">Settings</button>\n'
        "</div>\n"
        "</header>\n"
        f'<nav aria-label="Screens">{nav}</nav>\n'
        f"<main>{body}</main>\n"
        f"{_settings_panel()}\n"
        "</div>\n"
        "</body>\n"
        "</html>\n"
    )


def render_home(store: CuratedStore) -> str:
    topics = store.topics()
    if topics:
        items = "".join(
            _topic_link(topic.name, topic.ruleset) for topic in topics
        )
        topics_body = f"<ul>{items}</ul>"
    else:
        topics_body = '<p class="empty">No topics yet.</p>'
    body = (
        '<section class="panel" id="topics">\n'
        "<h2>Topics</h2>\n"
        f"{topics_body}\n"
        '<form method="post" action="/topics">\n'
        '<label for="topic_name">Topic name</label>\n'
        '<input id="topic_name" name="name" type="text">\n'
        '<div class="choices">\n'
        '<label><input type="radio" name="ruleset" value="gi"> gi</label>\n'
        '<label><input type="radio" name="ruleset" value="no-gi"> no-gi</label>\n'
        "</div>\n"
        '<button type="submit">Open</button>\n'
        "</form>\n"
        "</section>\n"
    )
    return render_shell(title="Coach advising", current="home", body=body)


def render_accept(app: CoachApp, fields: dict[str, list[str]]) -> str:
    from coach_app.ui_accept import accept_body

    return render_shell(
        title="Accept",
        current="accept",
        body=accept_body(fields, embedder=app.embedder),
    )


def post_accept(app: CoachApp, fields: dict[str, list[str]]) -> str:
    from coach_app.ui_accept import post_accept as write_accept

    return write_accept(fields, embedder=app.embedder)


def render_build(store: CuratedStore) -> str:
    return render_shell(
        title="Build a unit",
        current="build",
        body='<section class="panel"><h2>Build a unit</h2></section>',
    )


def _settings_panel() -> str:
    root = saved_video_root() or ""
    folder = saved_transcript_folder() or ""
    return (
        '<div id="settings-panel" popover>\n'
        "<h2>Settings</h2>\n"
        '<p class="helper">Video root, transcript folder, and extracted-index path.</p>\n'
        '<form method="post" action="/settings">\n'
        '<label for="video_root">Video root</label>\n'
        f'<input id="video_root" name="video_root" type="text" value="{html.escape(root, quote=True)}">\n'
        '<label for="transcript_folder">Transcript folder</label>\n'
        f'<input id="transcript_folder" name="transcript_folder" type="text" value="{html.escape(folder, quote=True)}">\n'
        '<label for="extracted_index">Extracted-index path</label>\n'
        f'<input id="extracted_index" name="extracted_index" type="text" value="{html.escape(_extracted_index_value(), quote=True)}">\n'
        '<button type="submit">Save</button>\n'
        "</form>\n"
        "</div>\n"
    )


def save_settings(store: CuratedStore, fields: dict[str, list[str]]) -> str:
    store.set_video_root(_optional(fields.get("video_root", [""])[0]))
    store.set_transcript_folder(_optional(fields.get("transcript_folder", [""])[0]))
    if "extracted_index" in fields:
        set_extracted_index_path(_optional(fields.get("extracted_index", [""])[0]))
    return "/"


def _extracted_index_value() -> str:
    location = extracted_index_path()
    if location is None:
        return ""
    return str(location)


def _optional(value: str) -> str | None:
    stripped = value.strip()
    return stripped or None


def _topic_link(name: str, ruleset: str) -> str:
    href = "/topics?" + urlencode({"name": name, "ruleset": ruleset})
    label = f"{html.escape(name)} ({html.escape(ruleset)})"
    return f'<li><a href="{html.escape(href, quote=True)}">{label}</a></li>'


def _invoke(fn, app: "CoachApp", fields: dict[str, list[str]]):
    args = []
    for name in inspect.signature(fn).parameters:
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


add_screen(Screen("home", "/", "Home", get=render_home))
add_screen(Screen("accept", "/accept", "", get=render_accept, post=post_accept))
add_screen(Screen("build", "/build", "", get=render_build))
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


class CoachApp:
    """Serve the coach screens against one curated store on localhost."""

    def __init__(
        self,
        location,
        host: str = "127.0.0.1",
        port: int = 0,
        *,
        embedder=None,
    ) -> None:
        self.location = Path(location)
        self.store = CuratedStore.open(self.location)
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
        if self._thread is not None:
            self._thread.join()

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
    flask_app = Flask("coach_app")
    flask_app.debug = False
    flask_app.config["DEBUG"] = False
    logging.getLogger("werkzeug").setLevel(logging.ERROR)

    @flask_app.route("/", defaults={"subpath": ""}, methods=["GET", "POST"])
    @flask_app.route("/<path:subpath>", methods=["GET", "POST"])
    def dispatch(subpath: str):
        path = f"/{subpath}" if subpath else "/"
        screen = screen_for(path)
        if request.method == "POST":
            if screen is None or screen.post is None:
                return "Not found", 404, {"Content-Type": "text/plain; charset=utf-8"}
            fields = {key: request.form.getlist(key) for key in request.form}
            location = _invoke(screen.post, coach, fields)
            return redirect(location, code=303)
        if screen is None or screen.get is None:
            return "Not found", 404, {"Content-Type": "text/plain; charset=utf-8"}
        fields = {key: request.args.getlist(key) for key in request.args}
        return _call_get(screen, coach, fields)

    return flask_app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Open the coach-only advising application in a browser on this machine."
    )
    parser.add_argument(
        "--location",
        default=str(DEFAULT_LOCATION),
        help="Curated store location (default: curated-store next to the process).",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Listen on this machine only (default: 127.0.0.1).",
    )
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    app = CoachApp(args.location, host=args.host, port=args.port)
    app.start()
    print(f"Coach advising is open at {app.url} on this machine.")
    try:
        app.wait()
    except KeyboardInterrupt:
        app.stop()
    else:
        app.stop()
    return 0
