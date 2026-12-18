"""Curate is the technique queue. Playback of an accepted technique is on Build."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from coach_app.app import CoachApp
from coach_app.store import CuratedStore


class _Page(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__()
        self.text_parts: list[str] = []
        self.links: list[tuple[str, str]] = []
        self._current_href = ""
        self._link_text: list[str] = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs) -> None:
        attrs = dict(attrs)
        if tag == "a":
            self._current_href = attrs.get("href", "")
            self._link_text = []

    def handle_endtag(self, tag) -> None:
        if tag == "a":
            self.links.append((self._current_href, "".join(self._link_text).strip()))
            self._current_href = ""
            self._link_text = []

    def handle_data(self, data) -> None:
        if self._current_href:
            self._link_text.append(data)
        self.text_parts.append(data)

    @property
    def text(self) -> str:
        return " ".join(part.strip() for part in self.text_parts if part.strip())


def _get(url: str) -> str:
    with urlopen(url, timeout=5) as response:
        return response.read().decode("utf-8")


def _post(url: str, fields: dict[str, str]) -> str:
    request = Request(
        url,
        data=urlencode(fields).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urlopen(request, timeout=5) as response:
        return response.read().decode("utf-8")


def _hop_nav(markup: str) -> list[str]:
    body = markup.split('id="advanced-search"', 1)[1].split("</nav>", 1)[0]
    return re.findall(r'name="hop" value="([^"]+)"', body)


def _accept_knee_cut(store: CuratedStore):
    return store.accept(
        {
            "movement": "The knee cut",
            "instructor": "John Danaher",
            "chapter": "The knee cut",
            "cleaned_statement": "Frame the far hip and cut the knee to mount.",
            "step_bullets": ("Frame the far hip.", "Cut the knee to mount."),
            "details": ({"speech_start": 12.5, "text": "frame the far hip"},),
        },
        instructional="Half Guard Passing and Dynamic Pins",
        video_file="Half Guard Passing and Dynamic Pins - Volume 1.mp4",
    )


def test_curate_job_is_the_technique_queue(tmp_path):
    with CoachApp(tmp_path) as app:
        base = app.url.rstrip("/")
        home = _Page(_get(app.url))
        markup = _get(base + "/curate")
        page = _Page(markup)
        try:
            _get(base + "/curate/volume")
        except HTTPError as error:
            status = error.code
        else:
            status = 200
        accept = _get(base + "/accept")
        curate_hops = _hop_nav(markup)
        hopped_only = _get(
            base + "/curate?" + urlencode({"hop": "named_move", "show": "all"})
        )
        opened_search = _get(
            base
            + "/curate?"
            + urlencode(
                {
                    "advanced": "1",
                    "hop": "named_move",
                    "show": "all",
                    "ruleset": "no-gi",
                }
            )
        )
        show_links = {
            label: href
            for href, label in _Page(opened_search).links
            if label in {"All", "Techniques", "Concepts"}
        }
        techniques = _get(base + show_links["Techniques"])

    assert any(href == "/curate" and label == "Curate" for href, label in home.links)
    assert "Techniques/Concepts" in page.text
    assert "Pick a volume" not in page.text
    assert "PROTOTYPE" not in page.text
    assert 'class="find-well"' in markup
    assert 'class="look"' in markup
    assert 'class="filter-bar"' in markup
    assert 'class="hop-slot"' in markup
    assert 'class="hop-drawer"' in markup
    assert 'class="hop-acc"' in markup
    assert 'id="advanced-search"' in markup
    assert 'class="hop-drawer" open' not in markup
    assert 'class="hop-drawer" open' not in hopped_only
    assert 'class="hop-drawer" open' in opened_search
    assert "advanced=1" in show_links["Techniques"]
    assert "ruleset=no-gi" in show_links["Techniques"]
    assert 'class="hop-drawer" open' in techniques
    assert "no-gi" in techniques
    look_at = markup.index('class="look"')
    drawer_at = markup.index('id="advanced-search"')
    filters_at = markup.index('class="filter-bar"')
    assert look_at < drawer_at < filters_at
    assert markup.index('class="hop-slot"') < drawer_at
    assert curate_hops == _hop_nav(accept)
    assert "volume" in curate_hops
    assert "instructor" in curate_hops
    assert 'class="queue-table"' in markup
    assert "Queue" in page.text
    assert "Coach-authored" in page.text
    assert "New technique" in page.text
    assert status == 404
    store = CuratedStore.open(tmp_path)
    assert store.citations() == ()
    assert store.volumes() == ()


def test_briefing_shows_timestamp_volume_and_a_missing_file(tmp_path):
    seeded = CuratedStore.open(tmp_path)
    _accept_knee_cut(seeded)
    library = tmp_path / "library"
    folder = library / "Half Guard Passing and Dynamic Pins"
    folder.mkdir(parents=True)
    video = folder / "Half Guard Passing and Dynamic Pins - Volume 1.mp4"
    video.write_bytes(b"")

    with CoachApp(tmp_path) as app:
        base = app.url.rstrip("/")
        _post(
            base + "/settings",
            {
                "video_root": str(library),
                "transcript_folder": "Half Guard Passing and Dynamic Pins",
            },
        )
        _post(base + "/build", {"name": "Knee cut", "ruleset": "gi"})
        briefing = base + "/build?" + urlencode(
            {"phase": "briefing", "name": "Knee cut", "ruleset": "gi"}
        )
        present = _Page(_get(briefing))
        assert "12.5" in present.text
        assert "Half Guard Passing and Dynamic Pins - Volume 1.mp4" in present.text
        assert "available" in present.text.casefold()

        video.unlink()
        missing = _Page(_get(briefing))

    assert "12.5" in missing.text
    assert "Half Guard Passing and Dynamic Pins - Volume 1.mp4" in missing.text
    assert "missing" in missing.text.casefold()
    store = CuratedStore.open(tmp_path)
    assert store.citations()
    assert store.citations()[0].showings[0].timestamp == 12.5
