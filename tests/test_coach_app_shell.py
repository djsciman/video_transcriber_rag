"""Coach-facing application shell. Drive HTTP, then assert through the store."""

import inspect
import os
import subprocess
import sys
import re
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from coach_app.app import CoachApp
from coach_app.store import CuratedStore, Topic


class _Page(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
        self.title = ""
        self.text_parts: list[str] = []
        self.links: list[tuple[str, str]] = []
        self.inputs: dict[str, str] = {}
        self.forms: list[dict[str, object]] = []
        self._in_title = False
        self._current_form: dict[str, object] | None = None
        self._current_href = ""
        self._link_text: list[str] = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs) -> None:
        attrs = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "a":
            self._current_href = attrs.get("href", "")
            self._link_text = []
        elif tag == "form":
            self._current_form = {
                "action": attrs.get("action", ""),
                "method": attrs.get("method", "get").lower(),
                "inputs": {},
            }
        elif tag == "input":
            name = attrs.get("name")
            if name:
                value = attrs.get("value", "")
                self.inputs[name] = value
                if self._current_form is not None:
                    self._current_form["inputs"][name] = value

    def handle_endtag(self, tag) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "a":
            self.links.append((self._current_href, "".join(self._link_text).strip()))
            self._current_href = ""
            self._link_text = []
        elif tag == "form" and self._current_form is not None:
            self.forms.append(self._current_form)
            self._current_form = None

    def handle_data(self, data) -> None:
        if self._in_title:
            self.title += data
        if self._current_href:
            self._link_text.append(data)
        self.text_parts.append(data)

    @property
    def text(self) -> str:
        return " ".join(part.strip() for part in self.text_parts if part.strip())


def row_pick(markup: str, label: str) -> str:
    match = re.search(
        r'data-pick="([^"]*)"(?:(?!</li>)(?!</tr>).)*class="queue-pick"[^>]*>'
        + re.escape(label)
        + r"</button>",
        markup,
        re.S,
    )
    if match is None:
        raise AssertionError(f"no queue pick for {label!r}")
    return unescape(match.group(1))


def queue_labels(markup: str) -> list[str]:
    return re.findall(r'class="queue-pick"[^>]*>([^<]+)', markup)


def queue_label(markup: str, fragment: str) -> str:
    return next(label for label in queue_labels(markup) if fragment in label)


def edit_url(markup: str, *labels: str) -> str:
    match = re.search(r'<form id="queue-edit"[^>]*action="([^"]*)"', markup)
    path = match.group(1) if match else "/accept"
    pairs = []
    block = re.search(r'<form id="queue-edit"[^>]*>(.*?)</form>', markup, re.S)
    if block:
        for tag in re.findall(r"<input[^>]*>", block.group(1)):
            name = re.search(r'name="([^"]+)"', tag)
            value = re.search(r'value="([^"]*)"', tag)
            if name:
                pairs.append(
                    (
                        unescape(name.group(1)),
                        unescape(value.group(1) if value else ""),
                    )
                )
    for tag in re.findall(r"<input[^>]*form=\"queue-edit\"[^>]*>", markup):
        name = re.search(r'name="([^"]+)"', tag)
        value = re.search(r'value="([^"]*)"', tag)
        if name and name.group(1) != "pick":
            pairs.append(
                (
                    unescape(name.group(1)),
                    unescape(value.group(1) if value else ""),
                )
            )
    for label in labels:
        pairs.append(("pick", row_pick(markup, label)))
    encoded = urlencode(pairs)
    return path + (("?" + encoded) if encoded else "")


def _get(url: str) -> str:
    with urlopen(url, timeout=5) as response:
        return response.read().decode("utf-8")


def _post(url: str, fields) -> str:
    if isinstance(fields, dict):
        pairs = []
        for key, value in fields.items():
            if isinstance(value, (list, tuple)):
                pairs.extend((key, item) for item in value)
            else:
                pairs.append((key, value))
    else:
        pairs = list(fields)
    request = Request(
        url,
        data=urlencode(pairs).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urlopen(request, timeout=5) as response:
        return response.read().decode("utf-8")


_RETIRED_ROUTES = (
    "/topics",
    "/briefing",
    "/finder",
    "/design",
    "/sheet",
    "/place",
    "/print",
    "/custom",
    "/history",
    "/curate/volume",
)


def test_coach_opens_home_and_empty_topics_are_valid(tmp_path):
    """The browser entry is the three jobs, not the old topic home."""
    with CoachApp(tmp_path) as app:
        markup = _get(app.url)
        build_markup = _get(app.url.rstrip("/") + "/build")
        build = _Page(build_markup)
    page = _Page(markup)
    chrome = _Chrome(markup)

    assert [tab["label"] for tab in chrome.tabs] == ["Accept", "Curate", "Build a unit"]
    assert [tab["href"] for tab in chrome.tabs] == ["/accept", "/curate", "/build"]
    offered = {href.split("?", 1)[0] for href, _label in page.links}
    assert offered.isdisjoint(_RETIRED_ROUTES)
    assert "No topics yet." in build.text
    assert 'class="find-well topic-strip"' in build_markup
    assert 'class="catalog-open"' in build_markup
    assert "Systems" in build.text
    assert "Hop catalog" in build.text
    assert "student login" not in page.text.lower()
    assert "Coach-only" in page.text
    assert "PROTOTYPE" not in markup
    assert "Load sample" not in markup
    store = CuratedStore.open(tmp_path)
    assert store.topics() == ()


def test_home_lists_topics_already_in_the_store(tmp_path):
    seeded = CuratedStore.open(tmp_path)
    seeded.put_topic(Topic(name="Knee cut", ruleset="gi"))

    with CoachApp(tmp_path) as app:
        page = _Page(_get(app.url.rstrip("/") + "/build"))

    assert "Knee cut" in page.text
    assert "gi" in page.text
    store = CuratedStore.open(tmp_path)
    assert store.topics()[0].name == "Knee cut"
    assert store.topics()[0].ruleset == "gi"


def test_coach_sets_video_root_and_transcript_folder_from_the_form(tmp_path):
    with CoachApp(tmp_path) as app:
        home = _Page(_get(app.url))
        form = next(item for item in home.forms if "video_root" in item["inputs"])
        action = form["action"]
        assert form["method"] == "post"
        assert "video_root" in form["inputs"]
        assert "transcript_folder" in form["inputs"]
        markup = _post(
            app.url.rstrip("/") + action,
            {
                "video_root": r"D:\BJJ library",
                "transcript_folder": "Half Guard Passing and Dynamic Pins",
            },
        )
        page = _Page(markup)

    assert page.inputs["video_root"] == r"D:\BJJ library"
    assert page.inputs["transcript_folder"] == (
        "Half Guard Passing and Dynamic Pins"
    )
    store = CuratedStore.open(tmp_path)
    assert store.video_root() == r"D:\BJJ library"
    assert store.transcript_folder() == "Half Guard Passing and Dynamic Pins"


class _Chrome(HTMLParser):
    """Job bar the coach tabs through: underline tabs, then Settings."""

    def __init__(self, markup: str) -> None:
        super().__init__()
        self.markup = markup
        self.tabs: list[dict[str, str]] = []
        self.buttons: list[dict[str, str]] = []
        self._tablist_depth = 0
        self._tab: dict[str, str] | None = None
        self._button: dict[str, str] | None = None
        self.feed(markup)

    def handle_starttag(self, tag, attrs) -> None:
        attrs = dict(attrs)
        if self._tablist_depth == 0 and attrs.get("role") == "tablist":
            self._tablist_depth = 1
        elif self._tablist_depth:
            self._tablist_depth += 1
        if self._tablist_depth and attrs.get("role") == "tab":
            self._tab = {
                "tag": tag,
                "href": attrs.get("href", ""),
                "current": attrs.get("aria-current", ""),
                "tabindex": attrs.get("tabindex", ""),
                "label": "",
            }
        if tag == "button":
            self._button = {
                "role": attrs.get("role", ""),
                "tabindex": attrs.get("tabindex", ""),
                "in_tablist": "yes" if self._tablist_depth else "",
                "label": "",
            }

    def handle_endtag(self, tag) -> None:
        if tag == "button" and self._button is not None:
            self._button["label"] = " ".join(self._button["label"].split())
            self.buttons.append(self._button)
            self._button = None
        if self._tab is not None and tag == self._tab["tag"]:
            self._tab["label"] = " ".join(self._tab["label"].split())
            self.tabs.append(self._tab)
            self._tab = None
        if self._tablist_depth:
            self._tablist_depth -= 1

    def handle_data(self, data) -> None:
        if self._tab is not None:
            self._tab["label"] += data
        if self._button is not None:
            self._button["label"] += data


def test_job_bar_has_three_tabs_and_settings_is_not_a_tab(tmp_path):
    with CoachApp(tmp_path) as app:
        home = _Chrome(_get(app.url))
        accept = _Chrome(_get(app.url.rstrip("/") + "/accept"))
        curate_markup = _get(app.url.rstrip("/") + "/curate")
        build = _Chrome(_get(app.url.rstrip("/") + "/build"))

    assert [tab["label"] for tab in home.tabs] == ["Accept", "Curate", "Build a unit"]
    assert [tab["href"] for tab in home.tabs] == ["/accept", "/curate", "/build"]
    for tab in home.tabs:
        assert tab["tag"] in {"a", "button"}
        assert tab["tabindex"] != "-1"
    settings = [button for button in home.buttons if button["label"] == "Settings"]
    assert settings
    assert all(button["in_tablist"] == "" for button in settings)
    assert all(button["role"] != "tab" for button in settings)
    assert all(button["tabindex"] != "-1" for button in settings)
    assert "Settings" not in [tab["label"] for tab in home.tabs]
    assert accept.tabs[0]["current"] == "page"
    assert build.tabs[2]["current"] == "page"
    assert "<h2>Accept</h2>" in accept.markup
    assert "<h2>Build a unit</h2>" in build.markup
    assert "[aria-current=\"page\"]" in home.markup
    assert "border-bottom" in home.markup
    for markup in (accept.markup, curate_markup, build.markup):
        page = _Page(markup)
        form = next(item for item in page.forms if "video_root" in item["inputs"])
        assert "extracted_index" in form["inputs"]
        panel = markup.split('id="settings-panel"', 1)[0]
        assert "#settings-panel" in markup
        assert "background: var(--surface)" in markup
        assert panel.index(":root") < markup.index("#settings-panel {")


def test_default_curated_store_is_under_home_coach_app():
    from coach_app.app import DEFAULT_LOCATION

    assert DEFAULT_LOCATION == Path.home() / ".coach_app" / "curated-store"


def test_server_factory_is_flask_with_debug_and_reloader_off(tmp_path):
    import threading
    from importlib.metadata import version

    import jinja2
    from flask import Flask

    assert version("flask") == "3.1.3"
    jinja_version = tuple(int(part) for part in version("jinja2").split(".")[:3])
    assert jinja_version >= (3, 1, 6)
    with CoachApp(tmp_path) as app:
        wsgi = app.httpd.app
        assert isinstance(wsgi, Flask)
        assert isinstance(wsgi.jinja_env, jinja2.Environment)
        assert wsgi.debug is False
        assert wsgi.config["DEBUG"] is False
        host, _port = app.httpd.server_address
        assert host == "127.0.0.1"
        assert not any("reloader" in thread.name.lower() for thread in threading.enumerate())
        assert os.environ.get("WERKZEUG_RUN_MAIN") is None


def test_shell_binds_this_machine_and_spec70_screens_still_open(tmp_path):
    """Old spec-70 pages are gone. Settings on the job bar still saves."""
    with CoachApp(tmp_path) as app:
        host, _port = app.httpd.server_address
        assert host == "127.0.0.1"
        assert app.url.startswith("http://127.0.0.1:")
        for path in ("/", "/accept", "/curate", "/build"):
            markup = _get(app.url.rstrip("/") + path)
            page = _Page(markup)
            assert page.title
            tabs = _Chrome(markup).tabs
            assert [tab["label"] for tab in tabs[:3]] == [
                "Accept",
                "Curate",
                "Build a unit",
            ]
            assert [tab["href"] for tab in tabs[:3]] == ["/accept", "/curate", "/build"]
        for path in _RETIRED_ROUTES:
            try:
                _get(app.url.rstrip("/") + path)
            except HTTPError as error:
                assert error.code == 404
            else:
                raise AssertionError(path)
        _post(
            app.url.rstrip("/") + "/settings",
            {
                "video_root": r"D:\videos",
                "transcript_folder": "The Handle",
                "extracted_index": str(tmp_path / "index.sqlite"),
            },
        )
    assert os.environ.get("FLASK_DEBUG") in {None, "", "0"}
    assert os.environ.get("WERKZEUG_RUN_MAIN") is None


def test_shell_chrome_uses_night_shift_pairs(tmp_path):
    with CoachApp(tmp_path) as app:
        markup = _get(app.url)
    for token in (
        "IBM Plex Sans",
        "Segoe UI",
        "14px",
        "#f4f4f5",
        "#16181d",
        "#22252c",
        "#4f46e5",
        "5px",
        "28px",
        "#d4d8e0",
        "#e0e7ff",
        "#312e81",
    ):
        assert token in markup
    style = markup.split("</style>", 1)[0]
    assert "var(--ink)" in style
    assert ".job-tabs a" in style
    assert "h1, h2, label" in style


def test_settings_form_keeps_paths_in_the_settings_store(tmp_path):
    """The coach posts Settings, then a new runtime still has the three paths."""
    from coach_app.settings import extracted_index_path, transcript_folder, video_root

    index = Path(r"D:\BJJ library") / "extracted.sqlite"
    with CoachApp(tmp_path) as app:
        home = _Page(_get(app.url))
        form = next(item for item in home.forms if "video_root" in item["inputs"])
        assert form["method"] == "post"
        assert "transcript_folder" in form["inputs"]
        assert "extracted_index" in form["inputs"]
        _post(
            app.url.rstrip("/") + form["action"],
            {
                "video_root": r"D:\BJJ library",
                "transcript_folder": "Half Guard Passing and Dynamic Pins",
                "extracted_index": str(index),
            },
        )

    assert video_root() == r"D:\BJJ library"
    assert transcript_folder() == "Half Guard Passing and Dynamic Pins"
    assert extracted_index_path() == index

    with CoachApp(tmp_path) as later:
        page = _Page(_get(later.url))

    assert page.inputs["video_root"] == r"D:\BJJ library"
    assert page.inputs["transcript_folder"] == "Half Guard Passing and Dynamic Pins"
    assert page.inputs["extracted_index"] == str(index)
    assert video_root() == r"D:\BJJ library"
    assert transcript_folder() == "Half Guard Passing and Dynamic Pins"
    assert extracted_index_path() == index


def test_closing_and_opening_again_keeps_settings(tmp_path):
    with CoachApp(tmp_path) as app:
        _post(
            app.url.rstrip("/") + "/settings",
            {
                "video_root": r"E:\instructionals",
                "transcript_folder": "The Handle",
            },
        )

    with CoachApp(tmp_path) as later:
        page = _Page(_get(later.url))

    assert page.inputs["video_root"] == r"E:\instructionals"
    assert page.inputs["transcript_folder"] == "The Handle"
    store = CuratedStore.open(tmp_path)
    assert store.video_root() == r"E:\instructionals"
    assert store.transcript_folder() == "The Handle"


def test_first_launch_has_the_live_catalog(tmp_path):
    with CoachApp(tmp_path) as app:
        _get(app.url)

    store = CuratedStore.open(tmp_path)
    named = tuple(
        node for node in store.enrichment_nodes() if node.kind == "named move"
    )
    assert named
    assert any(node.name == "Knee slice pass" for node in named)


def test_first_launch_keeps_an_already_imported_catalog(tmp_path):
    existing = CuratedStore.open(tmp_path)
    knee = next(
        node
        for node in existing.enrichment_nodes()
        if node.kind == "named move" and node.name == "Knee slice pass"
    )
    existing.rename_enrichment_node(knee.id, "Coach knee slice")

    with CoachApp(tmp_path) as app:
        _get(app.url)

    store = CuratedStore.open(tmp_path)
    assert store.enrichment_node(knee.id).name == "Coach knee slice"
    assert all(
        node.name != "Knee slice pass"
        for node in store.enrichment_nodes()
        if node.kind == "named move"
    )


def test_module_help_is_for_the_coach():
    result = subprocess.run(
        [sys.executable, "-m", "coach_app", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "coach" in result.stdout.lower()
    assert "student login" not in result.stdout.lower()
    assert "127.0.0.1" in result.stdout
    assert "0.0.0.0" not in result.stdout
    help_text = result.stdout.casefold()
    assert "this machine" in help_text or "localhost" in help_text or "127.0.0.1" in result.stdout
    from coach_app.app import CoachApp

    assert inspect.signature(CoachApp.__init__).parameters["host"].default == "127.0.0.1"


def test_ctrl_c_reaches_the_waiting_server(tmp_path):
    app = CoachApp(tmp_path, port=0)
    app.start()
    real_join = app._thread.join

    def join(timeout=None):
        assert timeout is not None and timeout > 0
        raise KeyboardInterrupt

    app._thread.join = join
    try:
        try:
            app.wait()
        except KeyboardInterrupt:
            interrupted = True
        else:
            interrupted = False
        assert interrupted
    finally:
        app._thread.join = real_join
        app.stop()
