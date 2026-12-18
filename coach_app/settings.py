"""Coach-facing application settings."""

from __future__ import annotations

import json
import os
from pathlib import Path

SETTINGS_PATH_ENV = "COACH_APP_SETTINGS_PATH"
EXTRACTED_INDEX_KEY = "extracted_index"
VIDEO_ROOT_KEY = "video_root"
TRANSCRIPT_FOLDER_KEY = "transcript_folder"
QUEUE_COLUMNS_KEY = "queue_columns"
API_KEY_NAMES = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "XAI_API_KEY")


def settings_path() -> Path:
    env = os.environ.get(SETTINGS_PATH_ENV)
    if isinstance(env, str) and env.strip():
        return Path(env)
    return Path.home() / ".coach_app" / "settings.json"


def secrets_path() -> Path:
    """API keys live beside settings.json, not inside it and not in the repo."""
    return settings_path().parent / "secrets.json"


def api_key(name: str) -> str:
    """Environment wins. Otherwise read the same name from secrets.json."""
    env = os.environ.get(name, "")
    if isinstance(env, str) and env.strip():
        return env.strip()
    raw = _load_secrets().get(name)
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return ""


def _load_secrets() -> dict:
    path = secrets_path()
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def extracted_index_path() -> Path | None:
    raw = _text(EXTRACTED_INDEX_KEY)
    if raw is None:
        return None
    return Path(raw)


def set_extracted_index_path(location) -> None:
    text = _clean(location)
    _put(EXTRACTED_INDEX_KEY, None if text is None else str(Path(text)))


def video_root() -> str | None:
    return _text(VIDEO_ROOT_KEY)


def set_video_root(location) -> None:
    _put(VIDEO_ROOT_KEY, _clean(location))


def transcript_folder() -> str | None:
    return _text(TRANSCRIPT_FOLDER_KEY)


def set_transcript_folder(location) -> None:
    _put(TRANSCRIPT_FOLDER_KEY, _clean(location))


def queue_columns() -> tuple[str, ...]:
    from coach_app.queue_table import DEFAULT_COLUMNS, parse_columns

    raw = _load().get(QUEUE_COLUMNS_KEY)
    parsed = parse_columns(raw)
    return parsed or DEFAULT_COLUMNS


def set_queue_columns(columns) -> None:
    from coach_app.queue_table import DEFAULT_COLUMNS, parse_columns

    parsed = parse_columns(columns)
    _put_value(QUEUE_COLUMNS_KEY, list(parsed or DEFAULT_COLUMNS))


def _clean(location) -> str | None:
    if location is None:
        return None
    text = str(location).strip()
    return text or None


def _text(key: str) -> str | None:
    raw = _load().get(key)
    if not isinstance(raw, str) or not raw.strip():
        return None
    return raw


def _put(key: str, value: str | None) -> None:
    _put_value(key, value)


def _put_value(key: str, value) -> None:
    data = _load()
    if value is None:
        data.pop(key, None)
    else:
        data[key] = value
    _save(data)


def _load() -> dict:
    path = settings_path()
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _save(data: dict) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
