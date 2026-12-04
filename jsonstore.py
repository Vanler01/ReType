"""
Small JSON files that hold the user's own data (settings, learned words,
swap history, personal dictionary).

Writes are atomic: a half-written file after a crash or a full disk would
lose everything the user has taught the daemon. Files are created 0600 —
they contain words the user typed.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

FILE_MODE = 0o600


def read_json(path: Path) -> dict:
    """Parse `path`, or {} when it is missing, empty or damaged."""
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        return {}


def write_json(path: Path, data: dict) -> None:
    """Write `data` to `path` atomically: a reader sees the old file or the
    new one, never a partial one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, FILE_MODE)
        os.replace(tmp, path)   # atomic within one filesystem
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
