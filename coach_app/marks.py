"""One look for a hop value, wherever the coach app prints it."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from html import escape
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from coach_app.enrichment import FIXED_OCCUPANCY, FIXED_RULESET
from coach_app.settings import settings_path

_PACKAGE = Path(__file__).resolve().parent
_SEED = _PACKAGE.parent / "docs" / "enrichment-seed" / "seed.json"
_ICONS = _PACKAGE / "static" / "marks"
_PHOTO_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")
_COMMONS_SUFFIX = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
_USER_AGENT = "coach-app/0.1 (local instructional catalog)"

# Column-scoped paints. Kind and status keep their own classes.
RULESET_CLASS = {
    "gi": "chip-ruleset-gi",
    "no-gi": "chip-ruleset-no-gi",
    "both": "chip-ruleset-both",
}
OCCUPANCY_CLASS = {
    "top": "chip-occupancy-top",
    "bottom": "chip-occupancy-bottom",
    "neutral": "chip-occupancy-neutral",
}
TYPE_CLASS = {
    "takedown": "chip-type-takedown",
    "sweep": "chip-type-sweep",
    "pass": "chip-type-pass",
    "escape": "chip-type-escape",
    "submission": "chip-type-submission",
    "transition": "chip-type-transition",
    "back-take": "chip-type-back-take",
}
PAINT_CLASSES = set(RULESET_CLASS.values()) | set(OCCUPANCY_CLASS.values()) | set(TYPE_CLASS.values())
AVATAR_HUES = 8
ICON_CREDIT = (
    "Icons made by Lorc, Delapouite, Skoll, Sbed. "
    "Available on https://game-icons.net"
)
_FAMILY_ICON = {
    "guard": "guard",
    "leg-entanglement": "knot",
    "turtle": "turtle",
    "pin": "weight",
    "passing": "gate",
    "back": "backpack",
    "standing": "standing",
    "other": "circle",
    "submission": "submission",
}
ICON_ORDER = (
    "guard",
    "knot",
    "turtle",
    "weight",
    "gate",
    "backpack",
    "standing",
    "circle",
    "submission",
)
MORE_ICONS = (
    "kimono",
    "black-belt",
    "grab",
    "high-kick",
    "kneeling",
    "pull",
    "push",
    "biceps",
    "back-pain",
    "spine-arrow",
    "padlock",
    "stopwatch",
    "body-balance",
    "barefoot",
    "knee-pad",
    "elbow-pad",
    "fist",
    "open-palm",
    "cartwheel",
    "cycle",
    "handcuffs",
    "prisoner",
    "falling",
    "scales",
    "muscle-up",
)
ICON_COLOR = {
    "guard": "#1e3a8a",
    "knot": "#7c2d12",
    "turtle": "#14532d",
    "weight": "#3f6212",
    "gate": "#854d0e",
    "backpack": "#312e81",
    "standing": "#134e4a",
    "circle": "#3f3f46",
    "submission": "#9f1239",
    "kimono": "#172554",
    "black-belt": "#18181b",
    "grab": "#7f1d1d",
    "high-kick": "#c2410c",
    "kneeling": "#365314",
    "pull": "#1d4ed8",
    "push": "#0f766e",
    "biceps": "#be123c",
    "back-pain": "#4c1d95",
    "spine-arrow": "#155e75",
    "padlock": "#713f12",
    "stopwatch": "#334155",
    "body-balance": "#166534",
    "barefoot": "#44403c",
    "knee-pad": "#92400e",
    "elbow-pad": "#57534e",
    "fist": "#881337",
    "open-palm": "#1e40af",
    "cartwheel": "#6d28d9",
    "cycle": "#0e7490",
    "handcuffs": "#374151",
    "prisoner": "#4a044e",
    "falling": "#9a3412",
    "scales": "#064e3b",
    "muscle-up": "#831843",
}
_MAX_PHOTO = 2_000_000
_WIKIDATA_QUIET_SECONDS = 600
_WIKIDATA_QUIET_UNTIL = 0.0
_MENU_COLUMNS = {
    "ruleset",
    "start_occupancy",
    "end_occupancy",
    "start_position",
    "end_position",
    "move_type",
}
_SEED_MAPS: tuple[dict[str, str], set[str]] | None = None
_SVG: dict[str, str] = {}


@dataclass(frozen=True)
class CommonsPhoto:
    image: bytes
    suffix: str
    author: str
    license: str
    source: str


def value_html(column: str, value: str) -> str:
    """HTML for one hop value. An empty value stays empty."""
    if not isinstance(value, str) or not value.strip():
        return ""
    text = value.strip()
    if column in {"kind", "status"}:
        return _plain_chip(column, text)
    if column == "ruleset":
        return _ruleset_html(text)
    if column in {"start_occupancy", "end_occupancy", "occupancy"}:
        return _occupancy_html(column, text)
    if column in {"type", "move_type"}:
        return _type_html(column, text)
    if column == "instructor":
        return instructor_html(text)
    if column in {"start_position", "end_position", "position"}:
        return position_html(column, text)
    return escape(text)


def menu_html(
    name: str,
    label: str,
    options: tuple[str, ...] | list[str] | tuple[tuple[str, str], ...],
    selected: str,
    *,
    element_id: str = "",
) -> str:
    """Single-select dropdown whose closed face and open list share one mark."""
    current = selected if isinstance(selected, str) else ""
    values, chosen = _menu_options(list(options), current)
    select_id = element_id or f"attr-{name}"
    option_tags = ['<option value=""></option>']
    list_items = [
        '<li role="presentation">'
        '<button type="button" data-mark-option data-value="">'
        "</button></li>"
    ]
    seen = {""}
    face = ""
    for value, text in values:
        if value in seen:
            continue
        seen.add(value)
        mark = " selected" if value == chosen else ""
        if value == chosen:
            face = value_html(name, text)
        option_tags.append(
            f'<option value="{escape(value, quote=True)}"{mark}>'
            f"{escape(text)}</option>"
        )
        list_items.append(
            '<li role="presentation">'
            f'<button type="button" role="option" data-mark-option '
            f'data-value="{escape(value, quote=True)}">'
            f"{value_html(name, text)}</button></li>"
        )
    return (
        f'<label for="{escape(select_id, quote=True)}">{escape(label)}</label>\n'
        '<div class="mark-menu" data-mark-menu>\n'
        '<button type="button" class="mark-face" data-mark-face '
        'aria-haspopup="listbox" aria-expanded="false">'
        f"{face}</button>\n"
        '<ul class="mark-list" role="listbox">\n'
        + "\n".join(list_items)
        + "\n</ul>\n"
        f'<select id="{escape(select_id, quote=True)}" class="mark-native" '
        f'name="{escape(name, quote=True)}">\n'
        + "\n".join(option_tags)
        + "\n</select>\n"
        "</div>\n"
    )


def catalog_values(column: str) -> tuple[str, ...]:
    if column == "ruleset":
        return FIXED_RULESET
    if column in {"start_occupancy", "end_occupancy", "occupancy"}:
        return FIXED_OCCUPANCY
    if column == "start_position":
        return _labels("position")
    if column == "end_position":
        return _labels("position") + _labels("submission")
    if column == "move_type":
        return _labels("move")
    return ()


def instructor_html(name: str, *, fetch=None, lookup: bool = True) -> str:
    mark = instructor_mark(name, fetch=fetch, lookup=lookup)
    if not mark:
        return escape(name) if name else ""
    return _instructor_row(name, mark)


def instructor_mark(name: str, *, fetch=None, lookup: bool = True) -> str:
    """Round photo or initials for this instructor. Empty when the name is empty."""
    slug = instructor_slug(name)
    if not slug:
        return ""
    if _local_photo(slug) is not None:
        return _photo_tag(slug)
    cached = _read_credit(slug)
    if cached is not None:
        if cached.get("status") == "photo" and _credit_file(slug, cached) is not None:
            return _photo_tag(slug)
        return _initials_tag(name)
    if not lookup:
        return _initials_tag(name)
    if fetch is None and (
        _wikidata_paused() or os.environ.get("COACH_APP_WIKIDATA", "1") == "0"
    ):
        return _initials_tag(name)
    finder = fetch_commons if fetch is None else fetch
    try:
        found = finder(name)
    except (URLError, TimeoutError, OSError, ValueError) as error:
        if fetch is None and (
            not isinstance(error, HTTPError)
            or error.code in {429, 503}
            or error.code >= 500
        ):
            _pause_wikidata()
        return _initials_tag(name)
    if isinstance(found, CommonsPhoto):
        filename = f"{slug}.commons{found.suffix}"
        folder = instructor_dir()
        folder.mkdir(parents=True, exist_ok=True)
        (folder / filename).write_bytes(found.image)
        _write_credit(
            slug,
            {
                "status": "photo",
                "file": filename,
                "author": found.author,
                "license": found.license,
                "source": found.source,
                "name": name,
            },
        )
        return _photo_tag(slug)
    _write_credit(slug, {"status": "initials", "name": name})
    return _initials_tag(name)


def _wikidata_paused() -> bool:
    return time.monotonic() < _WIKIDATA_QUIET_UNTIL


def _pause_wikidata() -> None:
    global _WIKIDATA_QUIET_UNTIL
    _WIKIDATA_QUIET_UNTIL = time.monotonic() + _WIKIDATA_QUIET_SECONDS


def instructor_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")


def instructor_initials(name: str) -> str:
    parts = [part for part in re.split(r"\s+", name.strip()) if part]
    if not parts:
        return ""
    if len(parts) == 1:
        letters = re.sub(r"[^0-9A-Za-z]", "", parts[0])
        return letters[:2].upper()
    first = re.sub(r"[^0-9A-Za-z]", "", parts[0])[:1]
    last = re.sub(r"[^0-9A-Za-z]", "", parts[-1])[:1]
    return (first + last).upper()


def instructor_hue_class(name: str) -> str:
    digest = hashlib.sha256(name.casefold().encode("utf-8")).digest()
    return f"avatar-h{digest[0] % AVATAR_HUES}"


def instructor_dir() -> Path:
    return settings_path().parent / "instructors"


def photo_file_for_slug(slug: str) -> Path | None:
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug or ""):
        return None
    local = _local_photo(slug)
    if local is not None:
        return local
    credit = _read_credit(slug)
    if credit and credit.get("status") == "photo":
        return _credit_file(slug, credit)
    return None


def commons_in_use() -> tuple[dict[str, str], ...]:
    folder = instructor_dir()
    if not folder.is_dir():
        return ()
    rows = []
    for path in sorted(folder.glob("*.credit.json")):
        slug = path.name[: -len(".credit.json")]
        if _local_photo(slug) is not None:
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict) or payload.get("status") != "photo":
            continue
        if _credit_file(slug, payload) is None:
            continue
        rows.append(
            {
                "name": str(payload.get("name") or slug),
                "author": str(payload.get("author") or ""),
                "license": str(payload.get("license") or ""),
                "source": str(payload.get("source") or ""),
            }
        )
    return tuple(rows)


def fetch_commons(name: str) -> CommonsPhoto | None:
    """Wikidata plus Commons. None when there is not one free person photo."""
    folded = name.casefold().strip()
    if not folded:
        return None
    search = _get_json(
        "https://www.wikidata.org/w/api.php?"
        + urlencode(
            {
                "action": "wbsearchentities",
                "search": name,
                "language": "en",
                "uselang": "en",
                "type": "item",
                "format": "json",
                "limit": "10",
            }
        )
    )
    ids = []
    for item in search.get("search") or []:
        label = str(item.get("label") or "")
        if label.casefold() == folded and item.get("id"):
            ids.append(str(item["id"]))
    if not ids:
        return None
    entities = _get_json(
        "https://www.wikidata.org/w/api.php?"
        + urlencode(
            {
                "action": "wbgetentities",
                "ids": "|".join(ids[:10]),
                "props": "claims|labels",
                "languages": "en",
                "format": "json",
            }
        )
    )
    chosen = choose_person(entities.get("entities") or {}, folded)
    if chosen is None:
        return None
    filename = _image_name(chosen)
    if not filename:
        return None
    info = _get_json(
        "https://commons.wikimedia.org/w/api.php?"
        + urlencode(
            {
                "action": "query",
                "titles": "File:" + filename,
                "prop": "imageinfo",
                "iiprop": "url|mime|extmetadata",
                "format": "json",
            }
        )
    )
    pages = (info.get("query") or {}).get("pages") or {}
    page = next(iter(pages.values()), {})
    imageinfo = (page.get("imageinfo") or [{}])[0]
    meta = imageinfo.get("extmetadata") or {}
    license_name = _meta_text(meta, "LicenseShortName")
    if not freely_licensed(license_name):
        return None
    suffix = _COMMONS_SUFFIX.get(str(imageinfo.get("mime") or ""))
    url = str(imageinfo.get("url") or "")
    if suffix is None or not url.startswith("https://"):
        return None
    image = _get_bytes(url)
    if not image:
        return None
    source = str(imageinfo.get("descriptionurl") or url)
    return CommonsPhoto(
        image=image,
        suffix=suffix,
        author=_plain_text(_meta_text(meta, "Artist")),
        license=license_name,
        source=source,
    )


def choose_person(entities: dict, folded_name: str):
    """The one human whose English label is exactly this name, or None."""
    people = []
    for entity in entities.values():
        if not isinstance(entity, dict):
            continue
        label = ((entity.get("labels") or {}).get("en") or {}).get("value") or ""
        if str(label).casefold() != folded_name:
            continue
        if "Q5" not in _claim_ids(entity, "P31"):
            continue
        people.append(entity)
    if len(people) != 1:
        return None
    return people[0]


def freely_licensed(name: str) -> bool:
    folded = str(name or "").casefold()
    if not folded:
        return False
    if any(token in folded for token in ("noncommercial", "-nc", "noderiv", "-nd")):
        return False
    return any(
        token in folded
        for token in ("cc0", "cc-zero", "public domain", "cc by", "cc-by")
    )


def position_html(column: str, text: str) -> str:
    override = _node_mark(column, text)
    if override is not None:
        icon, color = override
        return f"{icon_card_html(icon, color)} {escape(text)}"
    icon = _icon_name(column, text)
    if icon is None:
        return escape(text)
    return f"{icon_card_html(icon)} {escape(text)}"


def icon_card_html(icon: str, color: str = "") -> str:
    """One family icon on its card. The color stays with that icon unless set."""
    if icon not in ICON_COLOR:
        return ""
    paint = color.lower() if _hex_color(color) else ICON_COLOR[icon]
    return (
        f'<span class="icon-card" data-icon-card="{escape(icon, quote=True)}" '
        f'style="background:{paint}">{_icon_svg(icon)}</span>'
    )


def default_icon(node) -> str:
    stored = str(getattr(node, "mark_icon", "") or "")
    if stored in ICON_COLOR:
        return stored
    if getattr(node, "kind", "") == "submission":
        return "submission"
    family = str(getattr(node, "family", "") or "other")
    return _FAMILY_ICON.get(family, "circle")


def default_color(node) -> str:
    icon = default_icon(node)
    stored = str(getattr(node, "mark_color", "") or "")
    if _hex_color(stored):
        return stored.lower()
    return ICON_COLOR.get(icon, ICON_COLOR["circle"])


def save_instructor_photo(name: str, data: bytes | None) -> str:
    """Remember an instructor and, when bytes are present, store a thumbnail.

    Returns "" when the name is stored, or a short refusal code.
    """
    title = str(name or "").strip()
    slug = instructor_slug(title)
    if not slug:
        return "needs-instructor-name"
    folder = instructor_dir()
    folder.mkdir(parents=True, exist_ok=True)
    if data is not None:
        suffix = _image_suffix(data)
        if not data or len(data) > _MAX_PHOTO or not suffix:
            return "bad-thumbnail"
        for old in _PHOTO_SUFFIXES:
            path = folder / f"{slug}{old}"
            if path.is_file():
                path.unlink()
        (folder / f"{slug}{suffix}").write_bytes(data)
    (folder / f"{slug}.name").write_text(title + "\n", encoding="utf-8")
    return ""


def remembered_instructors() -> tuple[str, ...]:
    folder = instructor_dir()
    if not folder.is_dir():
        return ()
    names = []
    for path in sorted(folder.glob("*.name")):
        try:
            text = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if text:
            names.append(text)
    return tuple(names)


MARK_SCRIPT = """
document.addEventListener("click", function (event) {
  var option = event.target.closest("[data-mark-option]");
  if (option) {
    event.preventDefault();
    var menu = option.closest("[data-mark-menu]");
    if (!menu) return;
    var select = menu.querySelector("select");
    if (select) select.value = option.getAttribute("data-value") || "";
    var face = menu.querySelector("[data-mark-face]");
    if (face) {
      face.innerHTML = option.innerHTML;
      face.setAttribute("aria-expanded", "false");
    }
    menu.classList.remove("is-open");
    return;
  }
  var face = event.target.closest("[data-mark-face]");
  if (face) {
    event.preventDefault();
    var opened = face.closest("[data-mark-menu]");
    document.querySelectorAll("[data-mark-menu].is-open").forEach(function (other) {
      if (other === opened) return;
      other.classList.remove("is-open");
      var otherFace = other.querySelector("[data-mark-face]");
      if (otherFace) otherFace.setAttribute("aria-expanded", "false");
    });
    if (!opened) return;
    var open = opened.classList.toggle("is-open");
    face.setAttribute("aria-expanded", open ? "true" : "false");
    return;
  }
  if (!event.target.closest("[data-mark-menu]")) {
    document.querySelectorAll("[data-mark-menu].is-open").forEach(function (menu) {
      menu.classList.remove("is-open");
      var face = menu.querySelector("[data-mark-face]");
      if (face) face.setAttribute("aria-expanded", "false");
    });
  }
});
""".strip()


def _ruleset_html(text: str) -> str:
    paint = RULESET_CLASS.get(_slug(text))
    if paint is None:
        return escape(text)
    return _chip("ruleset", paint, text)


def _occupancy_html(column: str, text: str) -> str:
    paint = OCCUPANCY_CLASS.get(_slug(text.rstrip("*")))
    if paint is None:
        paint = "chip-occupancy-other"
    return _chip(column, paint, text)


def _type_html(column: str, text: str) -> str:
    paint = TYPE_CLASS.get(_slug(text))
    if paint is None:
        paint = "chip-type-other"
    return _chip(column, paint, text)


def _chip(column: str, paint: str, text: str) -> str:
    return (
        f'<span class="chip chip-{escape(column, quote=True)} {escape(paint, quote=True)}" '
        f'data-chip="{escape(column, quote=True)}">{escape(text)}</span>'
    )


def _plain_chip(column: str, text: str) -> str:
    slug = _slug(text)
    return (
        f'<span class="chip chip-{escape(column, quote=True)} chip-{escape(slug, quote=True)}" '
        f'data-chip="{escape(column, quote=True)}">{escape(text)}</span>'
    )


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").rstrip("*").casefold()).strip()


def _menu_options(
    options: list, selected: str
) -> tuple[list[tuple[str, str]], str]:
    """Catalog pairs keep their stored value. Plain strings keep the row spelling."""
    current = selected if isinstance(selected, str) else ""
    folded = current.casefold()
    folded_key = current.rstrip("*").casefold()
    found = False
    chosen = ""
    aligned: list[tuple[str, str]] = []
    seen: set[str] = set()
    for option in options:
        if isinstance(option, tuple):
            value, text = str(option[0]), str(option[1])
            plain = False
        else:
            value = text = str(option)
            plain = True
        if not value or value in seen:
            continue
        if plain:
            matches = bool(current) and value.casefold() == folded
        else:
            matches = bool(current) and (
                value.casefold() in {folded, folded_key}
                or text.casefold() in {folded, folded_key}
            )
        if matches and not found:
            if plain:
                value = text = current
            aligned.append((value, text))
            seen.add(value)
            chosen = value
            found = True
            continue
        seen.add(value)
        aligned.append((value, text))
    if current and not found:
        aligned.append((current, current))
        chosen = current
    return aligned, chosen


def _instructor_row(name: str, mark: str) -> str:
    return (
        '<span class="instructor">'
        f"{mark}"
        f'<span class="instructor-name">{escape(name)}</span>'
        "</span>"
    )


def _photo_tag(slug: str) -> str:
    return (
        f'<img class="avatar" src="/instructor-photo/{escape(slug, quote=True)}" '
        'alt="" width="20" height="20">'
    )


def _initials_tag(name: str) -> str:
    hue = instructor_hue_class(name)
    letters = instructor_initials(name)
    return (
        f'<span class="avatar {hue}" aria-hidden="true">{escape(letters)}</span>'
    )


def _local_photo(slug: str) -> Path | None:
    folder = instructor_dir()
    for suffix in _PHOTO_SUFFIXES:
        path = folder / f"{slug}{suffix}"
        if path.is_file():
            return path
    return None


def _credit_path(slug: str) -> Path:
    return instructor_dir() / f"{slug}.credit.json"


def _read_credit(slug: str) -> dict | None:
    path = _credit_path(slug)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _write_credit(slug: str, payload: dict) -> None:
    folder = instructor_dir()
    folder.mkdir(parents=True, exist_ok=True)
    _credit_path(slug).write_text(
        json.dumps(payload, ensure_ascii=True, indent=2),
        encoding="utf-8",
    )


def _credit_file(slug: str, payload: dict) -> Path | None:
    name = str(payload.get("file") or "")
    if not name or "/" in name or "\\" in name or name.startswith("."):
        return None
    path = instructor_dir() / name
    if path.is_file() and path.parent == instructor_dir():
        return path
    del slug
    return None


def _hex_color(value: str) -> bool:
    return bool(re.fullmatch(r"#[0-9a-fA-F]{6}", str(value or "")))


def _image_suffix(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    return ""


def _node_mark(column: str, text: str) -> tuple[str, str] | None:
    key = _norm(text)
    if not key or column not in {"start_position", "end_position", "position"}:
        return None
    matches = []
    for node in _request_nodes():
        kind = str(getattr(node, "kind", "") or "")
        if column in {"start_position", "position"} and kind != "position":
            continue
        if column == "end_position" and kind not in {"position", "submission"}:
            continue
        labels = [getattr(node, "id", ""), getattr(node, "name", "")]
        labels.extend(getattr(node, "aliases", ()) or ())
        folded = {_norm(str(item or "")) for item in labels}
        folded.discard("")
        if key not in folded:
            continue
        icon = str(getattr(node, "mark_icon", "") or "")
        color = str(getattr(node, "mark_color", "") or "")
        if icon in ICON_COLOR or _hex_color(color):
            matches.append(node)
    if not matches:
        return None
    node = matches[0]
    if column == "end_position":
        submissions = [
            item for item in matches if getattr(item, "kind", "") == "submission"
        ]
        if submissions and _norm(text) in _submission_keys():
            node = submissions[0]
    icon = default_icon(node)
    return icon, default_color(node)


def _submission_keys() -> set[str]:
    _positions, submissions = _maps()
    return submissions


def _icon_name(column: str, text: str) -> str | None:
    key = _norm(text)
    if not key:
        return None
    positions, submissions = _maps()
    if key in submissions and (column == "end_position" or key not in positions):
        return "submission"
    family = positions.get(key)
    if family is None:
        return None
    return _FAMILY_ICON.get(family, "circle")


def _icon_svg(icon: str) -> str:
    cached = _SVG.get(icon)
    if cached is not None:
        return cached
    path = _ICONS / f"{icon}.svg"
    raw = path.read_text(encoding="utf-8")
    raw = re.sub(
        r"<svg\b",
        f'<svg class="mark-icon" data-icon="{icon}" width="16" height="16"',
        raw,
        count=1,
    )
    raw = raw.replace("<svg ", '<svg aria-hidden="true" focusable="false" ', 1)
    _SVG[icon] = raw
    return raw


def _maps() -> tuple[dict[str, str], set[str]]:
    positions, submissions = _seed_maps()
    for node in _request_nodes():
        kind = str(getattr(node, "kind", "") or "")
        names = [getattr(node, "id", ""), getattr(node, "name", "")]
        names.extend(getattr(node, "aliases", ()) or ())
        if kind == "submission":
            for name in names:
                key = _norm(str(name or ""))
                if key:
                    submissions.add(key)
        elif kind == "position":
            family = str(getattr(node, "family", "") or "")
            for name in names:
                key = _norm(str(name or ""))
                if not key:
                    continue
                if family and family != "other":
                    positions[key] = family
                else:
                    positions.setdefault(key, family or "other")
    return positions, submissions


def _seed_maps() -> tuple[dict[str, str], set[str]]:
    global _SEED_MAPS
    if _SEED_MAPS is None:
        _SEED_MAPS = _read_seed()
    positions, submissions = _SEED_MAPS
    return dict(positions), set(submissions)


def _read_seed() -> tuple[dict[str, str], set[str]]:
    raw = json.loads(_SEED.read_text(encoding="utf-8"))
    positions: dict[str, str] = {}
    submissions: set[str] = set()

    def add(item: dict, kind: str) -> None:
        keys = [item.get("id"), item.get("label")]
        keys.extend(item.get("aliases") or [])
        if kind == "submission":
            for key in keys:
                norm = _norm(str(key or ""))
                if norm:
                    submissions.add(norm)
            return
        family = str(item.get("family") or "")
        for key in keys:
            norm = _norm(str(key or ""))
            if not norm:
                continue
            if family:
                positions[norm] = family
            else:
                positions.setdefault(norm, "other")

    for item in raw.get("starting_positions") or []:
        add(item, "position")
    for item in raw.get("ending_positions_or_submissions") or []:
        if item.get("kind") == "submission":
            add(item, "submission")
        else:
            add(item, "position")
    move_labels = []
    for item in raw.get("move_types") or []:
        label = str(item.get("label") or item.get("id") or "")
        if label:
            move_labels.append(label)
    _read_seed.labels = {
        "position": _unique_labels(raw.get("starting_positions") or []),
        "submission": _unique_labels(
            [
                item
                for item in raw.get("ending_positions_or_submissions") or []
                if item.get("kind") == "submission"
            ]
        ),
        "move": tuple(move_labels),
    }
    return positions, submissions


def _labels(kind: str) -> tuple[str, ...]:
    _seed_maps()
    labels = getattr(_read_seed, "labels", {})
    return tuple(labels.get(kind) or ())


def _unique_labels(items) -> tuple[str, ...]:
    found = []
    for item in items:
        label = str(item.get("label") or item.get("id") or "").strip()
        if label and label not in found:
            found.append(label)
    found.sort(key=str.casefold)
    return tuple(found)


def _request_nodes():
    try:
        from flask import g, has_request_context
    except ImportError:
        return ()
    if not has_request_context():
        return ()
    return tuple(getattr(g, "mark_nodes", ()) or ())


def _claim_ids(entity: dict, prop: str) -> set[str]:
    found = set()
    for claim in (entity.get("claims") or {}).get(prop) or []:
        value = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if isinstance(value, dict) and value.get("id"):
            found.add(str(value["id"]))
    return found


def _image_name(entity: dict) -> str:
    for claim in (entity.get("claims") or {}).get("P18") or []:
        value = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _meta_text(meta: dict, key: str) -> str:
    slot = meta.get(key) or {}
    if isinstance(slot, dict):
        return str(slot.get("value") or "")
    return str(slot or "")


def _plain_text(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", text).strip()


def _get_json(url: str) -> dict:
    payload = json.loads(_get_bytes(url).decode("utf-8"))
    return payload if isinstance(payload, dict) else {}


def _get_bytes(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": _USER_AGENT})
    with urlopen(request, timeout=6) as response:
        return response.read(2_000_000)
