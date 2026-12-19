"""Remember files this desktop already sent, so a repeat send can ask first."""

from __future__ import annotations

import json
import os
from pathlib import Path

_LIMIT = 200


def history_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "linktolinux" / "sent-files.json"


def file_key(filename: str, size_bytes: int) -> str:
    return f"{filename}\0{int(size_bytes)}"


def load_sent_files(path: Path | None = None) -> list[str]:
    target = path or history_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    keys = [item for item in data if isinstance(item, str) and "\0" in item]
    return keys[-_LIMIT:]


def remember_sent_file(filename: str, size_bytes: int, path: Path | None = None) -> list[str]:
    target = path or history_path()
    keys = [key for key in load_sent_files(target) if key != file_key(filename, size_bytes)]
    keys.append(file_key(filename, size_bytes))
    keys = keys[-_LIMIT:]
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(keys), encoding="utf-8")
    temporary.replace(target)
    return keys
