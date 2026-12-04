"""
Corpus updater + personal-exclusion learner.

Runs as a daemon thread on every startup. Updates at most once per day.

Sources
-------
Thai words   : bundled with the PyThaiNLP package (words_th.txt) — not
               downloadable; it changes only with `pip install -U pythainlp`
EN internet  : Wiktionary Category:English_internet_slang API
User learning: after DISMISS_THRESHOLD dismissals of the same word,
               that word is added to a personal exclusion list so it
               never triggers a suggestion again.
"""

from __future__ import annotations
import json, time, threading, urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import ClassVar

from jsonstore import read_json, write_json
from logutil import log
from paths import DATA_DIR

CACHE  = DATA_DIR
META   = CACHE / "meta.json"
EN_FILE  = CACHE / "en_internet.txt"
TH_FILE  = CACHE / "th_extra.txt"
LEARN    = CACHE / "user_learned.json"

UPDATE_INTERVAL   = 86_400   # seconds between corpus updates (24 h)
DISMISS_THRESHOLD = 2        # dismissals before a word enters personal exclusion


# ── Helpers ───────────────────────────────────────────────────────────────────

def _read_json(path: Path) -> dict:
    return read_json(path)


def _write_json(path: Path, data: dict) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    write_json(path, data)


def _fetch(url: str, timeout: int = 8) -> bytes | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Retype/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except Exception as e:
        log.warning("updater: fetch failed %s…: %s", url[:60], e)
        return None


# ── Thai corpus ───────────────────────────────────────────────────────────────

def load_thai_corpus() -> frozenset[str]:
    try:
        from pythainlp.corpus.common import thai_words
        return frozenset(thai_words())
    except Exception:
        return frozenset()


# ── English internet slang (Wiktionary) ──────────────────────────────────────

_WIKI_CATEGORIES = [
    "English_internet_slang",
    "English_text_messaging_abbreviations",
    "English_internet_abbreviations",
]


def _fetch_wiktionary_category(cat: str) -> list[str]:
    base = (
        "https://en.wiktionary.org/w/api.php"
        f"?action=query&list=categorymembers&cmtitle=Category:{cat}"
        "&cmlimit=500&format=json"
    )
    words: list[str] = []
    url = base
    while True:
        raw = _fetch(url)
        if not raw:
            break
        try:
            data = json.loads(raw)
            for m in data.get("query", {}).get("categorymembers", []):
                t = m.get("title", "").lower().strip()
                if m.get("ns") == 0 and 1 <= len(t) <= 12 and t.replace("-","").replace("'","").replace(".","").isalpha():
                    words.append(t)
            cont = data.get("continue", {}).get("cmcontinue")
            if not cont:
                break
            url = base + f"&cmcontinue={cont}"
        except Exception:
            break
    return words


def _update_en_internet() -> int:
    words: set[str] = set()
    for cat in _WIKI_CATEGORIES:
        words.update(_fetch_wiktionary_category(cat))
    if words:
        CACHE.mkdir(parents=True, exist_ok=True)
        EN_FILE.write_text("\n".join(sorted(words)), encoding="utf-8")
    return len(words)


def load_en_internet_cache() -> frozenset[str]:
    try:
        return frozenset(
            w.strip().lower()
            for w in EN_FILE.read_text(encoding="utf-8").splitlines()
            if w.strip()
        ) if EN_FILE.exists() else frozenset()
    except Exception:
        return frozenset()


# ── Background update orchestrator ───────────────────────────────────────────

def _do_update(force: bool = False) -> bool:
    """Refresh the EN internet-slang list if 24h have passed (or force).

    Returns True when a refresh actually ran, so a caller can reload what it
    loaded at import time. Thai words are not refreshed here: PyThaiNLP ships
    them inside the package and has no downloadable words_th corpus.
    """
    meta = _read_json(META)
    if not force and time.time() - meta.get("last_update", 0) < UPDATE_INTERVAL:
        return False   # already up to date

    log.info("updater: refreshing EN internet-slang list")
    n_en = _update_en_internet()
    meta["last_update"] = time.time()
    if n_en:
        meta["en_slang_count"] = n_en
    _write_json(META, meta)
    if n_en:
        log.info("updater: done — EN internet: %d words", n_en)
    else:
        log.warning("updater: EN internet fetch failed — kept the previous list")
    return True


def run_background_update(on_done: Callable[[], None] | None = None) -> None:
    """Start the corpus refresh in a non-blocking daemon thread.

    `on_done` runs on that thread after a refresh that actually ran.
    """
    def _run() -> None:
        if _do_update() and on_done is not None:
            on_done()

    threading.Thread(target=_run, daemon=True).start()


# ── User dismiss / accept tracker ────────────────────────────────────────────

class UserTracker:
    """
    Records every time the user dismisses or accepts a suggestion.

    After DISMISS_THRESHOLD dismissals of the same (word, mode) pair,
    the word is written to a personal exclusion list so it is permanently
    excluded from that suggestion direction — no retraining needed.

    Accepts (user pressing Space to confirm) remove the word from the
    exclusion list in case a word was added by mistake.
    """

    #: mode tag (main._trigger_mode_orig) → (dismiss-count key, exclusion-list
    #: key). "de" is v0.7's en-de pair (§2.6 of the plan): one shared list for
    #: both of that pair's directions, added as a new key — old
    #: user_learned.json files on disk simply lack it, which _read_json
    #: leaves to the `.setdefault` calls below rather than a KeyError.
    _BUCKETS: ClassVar[dict[str, tuple[str, str]]] = {
        "en": ("dismissed_en", "en_exclusions"),
        "thai": ("dismissed_th", "th_exclusions"),
        "th": ("dismissed_th", "th_exclusions"),   # both spellings are in use
        "de": ("dismissed_de", "de_exclusions"),
        "fr": ("dismissed_fr", "fr_exclusions"),
        "it": ("dismissed_it", "it_exclusions"),
    }

    @staticmethod
    def _bucket(mode: str) -> tuple[str, str] | None:
        """Where `mode` learns, or None when it does not learn at all.

        Anything unrecognised used to be filed as Thai, which was right while
        "not English" could only mean Thai. With a third bucket that default
        became a place for tags to go missing: an accent offer carries
        main.ACCENT_MODE and must never reach this store at all (v0.6.0 code
        review), so the History window's "Never" on one of those rows was
        writing a Latin word into the Thai exclusion list, where nothing can
        ever match it.
        """
        return UserTracker._BUCKETS.get(mode)

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data = _read_json(LEARN) or {
            "dismissed_en": {},
            "dismissed_th": {},
            "en_exclusions": [],
            "th_exclusions": [],
        }
        for dismiss_key, exclusions_key in self._BUCKETS.values():
            self._data.setdefault(dismiss_key, {})
            self._data.setdefault(exclusions_key, [])

    def _save(self) -> None:
        _write_json(LEARN, self._data)

    def record_dismiss(self, word: str, mode: str) -> None:
        """Call when user presses Esc/Backspace to dismiss suggestion."""
        bucket = self._bucket(mode)
        if bucket is None:
            log.info("[learned] nothing recorded for mode %s", mode)
            return
        with self._lock:
            key, exc = bucket
            d = self._data[key]
            d[word] = d.get(word, 0) + 1
            if d[word] >= DISMISS_THRESHOLD and word not in self._data[exc]:
                self._data[exc].append(word)
                # Never log the word itself — it is something the user typed.
                log.info("[learned] one %s word added to personal exclusions "
                         "(dismissed %d times)", mode, d[word])
            self._save()

    def exclude(self, word: str, mode: str) -> None:
        """Never suggest for `word` again — the user said so outright, rather
        than by dismissing it DISMISS_THRESHOLD times."""
        bucket = self._bucket(mode)
        if bucket is None:
            log.info("[learned] no exclusion list for mode %s", mode)
            return
        with self._lock:
            _, exc = bucket
            if word and word not in self._data[exc]:
                self._data[exc].append(word)
                self._save()
                log.info("[learned] one %s word excluded on request", mode)

    def record_accept(self, word: str, mode: str) -> None:
        """Call when user presses Space to accept suggestion (positive signal)."""
        bucket = self._bucket(mode)
        if bucket is None:
            return
        with self._lock:
            changed = False
            key, exc = bucket
            if word in self._data[exc]:
                self._data[exc].remove(word)
                log.info("[learned] one %s word accepted — removed from exclusions", mode)
                changed = True
            if self._data[key].pop(word, None) is not None:
                changed = True
            if changed:
                self._save()

    @property
    def en_exclusions(self) -> frozenset[str]:
        return frozenset(self._data.get("en_exclusions", []))

    @property
    def th_exclusions(self) -> frozenset[str]:
        return frozenset(self._data.get("th_exclusions", []))

    @property
    def de_exclusions(self) -> frozenset[str]:
        return frozenset(self._data.get("de_exclusions", []))

    @property
    def fr_exclusions(self) -> frozenset[str]:
        return frozenset(self._data.get("fr_exclusions", []))

    @property
    def it_exclusions(self) -> frozenset[str]:
        return frozenset(self._data.get("it_exclusions", []))

    def stats(self) -> str:
        d = self._data
        return (
            f"EN excluded: {len(d.get('en_exclusions',[]))}  "
            f"TH excluded: {len(d.get('th_exclusions',[]))}  "
            f"DE excluded: {len(d.get('de_exclusions',[]))}  "
            f"FR excluded: {len(d.get('fr_exclusions',[]))}  "
            f"IT excluded: {len(d.get('it_exclusions',[]))}  "
            f"EN dismissed: {len(d.get('dismissed_en',{}))}  "
            f"TH dismissed: {len(d.get('dismissed_th',{}))}  "
            f"DE dismissed: {len(d.get('dismissed_de',{}))}  "
            f"FR dismissed: {len(d.get('dismissed_fr',{}))}  "
            f"IT dismissed: {len(d.get('dismissed_it',{}))}"
        )


# Module-level singleton — imported by main.py
tracker = UserTracker()
