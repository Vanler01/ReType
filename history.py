"""
What the daemon has swapped — the list behind the History window.

Each entry is one suggestion the user answered: accepted (the text was
replaced) or dismissed. Suggestions the user never saw, and ones cancelled by
a click or a focus change, are not recorded.

Stored in DATA_DIR/history.json (0600, atomic writes), newest first, capped.
This is a record of words the user typed: it stays out of the log, it can be
switched off in settings, and "Clear all" empties it.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from jsonstore import read_json, write_json
from logutil import log
from paths import DATA_DIR

FILE = DATA_DIR / "history.json"
VERSION = 1
MAX_ENTRIES = 300

ACCEPTED = "accepted"
DISMISSED = "dismissed"


def trim(entries: list[dict], limit: int = MAX_ENTRIES) -> list[dict]:
    """Keep the newest `limit` entries."""
    return entries[:limit]


def filter_entries(entries: list[dict], query: str) -> list[dict]:
    """Entries matching `query` in either the typed or the suggested word."""
    q = query.strip().lower()
    if not q:
        return list(entries)
    return [e for e in entries
            if q in e.get("typed", "").lower() or q in e.get("suggested", "").lower()]


def row_text(entry: dict) -> tuple[str, str]:
    """(what to show for the swap, what to show on the right) for one row."""
    arrow = "→" if entry.get("action") == ACCEPTED else "✕"
    left = "%s  %s  %s" % (entry.get("typed", ""), arrow, entry.get("suggested", ""))
    when = time.strftime("%d %b %H:%M", time.localtime(entry.get("ts", 0)))
    return left, when


class History:
    """The swap list. Recording is in memory; `flush()` writes the file, and
    is called from the run loop so the event tap never waits on disk."""

    def __init__(self, path: Path = FILE, limit: int = MAX_ENTRIES) -> None:
        self._path = path
        self._limit = limit
        self._lock = threading.Lock()
        self._dirty = False
        self._entries: list[dict] = trim(read_json(path).get("entries", []), limit)

    @property
    def entries(self) -> list[dict]:
        with self._lock:
            return list(self._entries)

    def record(self, typed: str, suggested: str, mode: str, action: str) -> None:
        """Remember one answered suggestion. Cheap: no disk access."""
        if not typed or not suggested:
            return
        entry = {"ts": int(time.time()), "typed": typed, "suggested": suggested,
                 "mode": mode, "action": action}
        with self._lock:
            self._entries.insert(0, entry)
            self._entries = trim(self._entries, self._limit)
            self._dirty = True

    def flush(self) -> bool:
        """Write the file if anything changed. Returns whether it wrote."""
        with self._lock:
            if not self._dirty:
                return False
            entries = list(self._entries)
            self._dirty = False
        try:
            write_json(self._path, {"version": VERSION, "entries": entries})
        except OSError as exc:
            log.warning("history: could not be written (%s)", exc)
            return False
        return True

    def clear(self) -> None:
        with self._lock:
            self._entries = []
            self._dirty = False
        write_json(self._path, {"version": VERSION, "entries": []})
        log.info("history: cleared")


history = History()
