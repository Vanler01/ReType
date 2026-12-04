"""
The user's own words — names, brands, loanwords — that no dictionary has.

The user adds the word as they write it ("Maccy", "หมาล่า"); the daemon works
out for itself what that word looks like when typed on the other layout
("?ฟแแั", "s,k]jk") and offers the word when it sees that shape.

Stored in DATA_DIR/personal_dict.json (0600, atomic writes). Words the user
typed live here by design — as in user_learned.json — but never in the log.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from jsonstore import read_json, write_json
from keyboard_map import (
    KEDMANEE_FULL,
    is_common_thai_word,
    is_valid_thai_word,
    thai_to_english,
)
from lexicon import is_english_word
from logutil import log
from paths import DATA_DIR

FILE = DATA_DIR / "personal_dict.json"
VERSION = 1

LATIN = "latin"   # a word written in Latin script: English today, fr/de from v0.6
THAI = "th"


def detect_lang(word: str) -> str:
    """Which script the user wrote the word in."""
    return THAI if any("฀" <= ch <= "๿" for ch in word) else LATIN


def _case_variants(word: str) -> list[str]:
    """The spellings worth mapping. Shift changes which key is pressed, so
    "Maccy", "maccy" and "MACCY" leave different traces on the Thai layout."""
    out = []
    for variant in (word, word.lower(), word.upper(), word.capitalize()):
        if variant and variant not in out:
            out.append(variant)
    return out


def twins_for(word: str, lang: str) -> list[str]:
    """What `word` looks like when typed on the other layout, one entry per
    case variant. Empty when some key has no equivalent there."""
    twins: list[str] = []
    for variant in _case_variants(word):
        if lang == THAI:
            twin = thai_to_english(variant)
        else:
            twin = ("".join(KEDMANEE_FULL[ch] for ch in variant)
                    if all(ch in KEDMANEE_FULL for ch in variant) else None)
        if twin and twin not in twins:
            twins.append(twin)
    return twins


def check_twins(twins: list[str], lang: str) -> tuple[list[str], list[str]]:
    """(blocking, warning) — twins that are words in their own right.

    Adding such a word makes the daemon interrupt that ordinary word instead:
    "so" → "หน" would fire whenever the user types หน. An everyday word
    (English, or Thai above the frequency gate) blocks the add until the user
    insists; a rarer one is only reported (validator review, 2026-09-20).
    """
    if lang == THAI:
        # No frequency data exists for English, so every dictionary word
        # blocks: adding a Thai word is stricter than adding a Latin one.
        real = [t for t in twins if is_english_word(t)]
        return real, []
    valid = [t for t in twins if is_valid_thai_word(t)]
    blocking = [t for t in valid if is_common_thai_word(t)]
    return blocking, [t for t in valid if t not in blocking]


@dataclass
class AddResult:
    """What `add()` did, or refused to do."""
    word: str
    lang: str
    twins: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)   # need force
    warnings: list[str] = field(default_factory=list)    # added, but worth saying
    added: bool = False
    reason: str = ""


class PersonalDict:
    """The user's words, and the layout shapes that should offer them."""

    def __init__(self, path: Path = FILE) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._mtime = 0.0
        self._entries: list[dict] = []
        self._by_twin: dict[str, dict] = {}
        self.reload()

    # ── Reading ───────────────────────────────────────────────────────────────

    def reload(self) -> None:
        """Re-read the file (the CLI may have written it) and rebuild lookups."""
        with self._lock:
            data = read_json(self._path)
            self._entries = [e for e in data.get("entries", []) if e.get("word")]
            self._mtime = self._stat_mtime()
            self._by_twin = {}
            for entry in self._entries:
                for twin in entry.get("twins", []):
                    self._by_twin.setdefault(twin, entry)

    def _stat_mtime(self) -> float:
        try:
            return self._path.stat().st_mtime
        except OSError:
            return 0.0

    def reload_if_changed(self) -> bool:
        """Reload when the file changed underneath us. Called on the run loop,
        never from the event-tap callback."""
        if self._stat_mtime() == self._mtime:
            return False
        self.reload()
        log.info("personal dictionary reloaded: %d words", len(self._entries))
        return True

    def lookup(self, typed: str, mode: str) -> str | None:
        """The user's word for what was typed, or None.

        `mode` is the daemon's buffer mode: "thai" means the keys landed on the
        Thai layout (so a Latin word may be hiding), "en" the other way round.
        """
        entry = self._by_twin.get(typed)
        if entry is None:
            return None
        wanted = LATIN if mode == "thai" else THAI
        return entry["word"] if entry.get("lang") == wanted else None

    def words(self, lang: str | None = None) -> list[str]:
        return [e["word"] for e in self._entries if lang is None or e.get("lang") == lang]

    @property
    def latin_words(self) -> frozenset[str]:
        """Lower-cased, for "did they mean to type this?" checks."""
        return frozenset(w.lower() for w in self.words(LATIN))

    @property
    def thai_words(self) -> frozenset[str]:
        return frozenset(self.words(THAI))

    @property
    def entries(self) -> list[dict]:
        return list(self._entries)

    # ── Writing ───────────────────────────────────────────────────────────────

    def add(self, word: str, force: bool = False) -> AddResult:
        """Add `word`. A twin that is itself an everyday word needs `force`."""
        word = word.strip()
        lang = detect_lang(word)
        result = AddResult(word=word, lang=lang)
        if len(word) < 2:
            result.reason = "too short"
            return result
        if any(w.lower() == word.lower() for w in self.words()):
            # Case variants share their twins, so a second spelling would be
            # dead weight the lookup could never reach (code review, v0.4.0).
            result.reason = "already added"
            return result
        result.twins = twins_for(word, lang)
        if not result.twins:
            result.reason = "cannot be typed on the other layout"
            return result
        result.conflicts, result.warnings = check_twins(result.twins, lang)
        if result.conflicts and not force:
            result.reason = "twin is an everyday word"
            return result
        entry = {
            "word": word,
            "lang": lang,
            "twins": result.twins,
            "added": int(time.time()),
        }
        if result.conflicts:
            entry["forced"] = True
        with self._lock:
            self._entries.append(entry)
            for twin in result.twins:
                self._by_twin.setdefault(twin, entry)
            self._save()
        log.info("personal dictionary: one %s word added (%d total)",
                 lang, len(self._entries))
        result.added = True
        return result

    def remove(self, word: str) -> bool:
        with self._lock:
            kept = [e for e in self._entries if e["word"] != word]
            if len(kept) == len(self._entries):
                return False
            self._entries = kept
            self._by_twin = {}
            for entry in self._entries:
                for twin in entry.get("twins", []):
                    self._by_twin.setdefault(twin, entry)
            self._save()
        log.info("personal dictionary: one word removed (%d total)", len(self._entries))
        return True

    def _save(self) -> None:
        write_json(self._path, {"version": VERSION, "entries": self._entries})
        self._mtime = self._stat_mtime()


personal = PersonalDict()
