#!/usr/bin/env python3
"""
Type a line into a make-believe document and see what the daemon leaves behind.

macOS has no simulator for this kind of daemon: there is no macOS equivalent of
the Android emulator, and XCUITest needs an Xcode project. So this harness
stands in for the app being typed into. It drives the real `main._callback`
with synthetic key events and applies whatever the daemon forwards or injects
to an in-memory document — no Accessibility permission, no real keyboard, no
event tap, deterministic, and usable from pytest.

    python3 tools/typebench.py "ดนสกำพ  "        → 'folder '
    python3 tools/typebench.py --dict Maccy "?ฟแแั  "

Key notation for `type()` and the CLI:
    " " Space · "\\n" Return · "\\t" Tab · "\\b" Backspace · "\\x1b" Esc
Anything else is typed as that character.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import ClassVar
from unittest.mock import MagicMock

_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_DIR))

for _name in ("Quartz", "AppKit", "CoreFoundation", "PyObjCTools",
              "PyObjCTools.AppHelper", "ApplicationServices", "Foundation"):
    if _name not in sys.modules:
        sys.modules[_name] = MagicMock()

import erase
import main as _main  # noqa: E402
import pairs

KEY_SPACE, KEY_RETURN, KEY_ESC, KEY_BS, KEY_TAB = 49, 36, 53, 51, 48
_SPECIAL = {" ": KEY_SPACE, "\n": KEY_RETURN, "\t": KEY_TAB,
            "\b": KEY_BS, "\x1b": KEY_ESC}
_OTHER_KEY = 8          # any key that is not one of the special ones


class Document:
    """The text field being typed into: characters before the caret."""

    def __init__(self, text: str = "", clusters: bool = False) -> None:
        self.text = text
        #: Backspace removes a grapheme cluster, as Zed does (erase.py), not a code point.
        self.clusters = clusters

    def insert(self, text: str) -> None:
        self.text += text

    def backspace(self, n: int = 1) -> None:
        for _ in range(n):
            if not self.text:
                return
            cut = len(self.text) - 1
            while self.clusters and cut > 0 and erase._extends(self.text[cut]):
                cut -= 1
            self.text = self.text[:cut]


class _FakeWatcher:
    """Stands in for inputsource.Watcher: only `current` is ever read."""

    def __init__(self, current: str | None) -> None:
        self.current = current

    def refresh(self) -> None:
        pass


class Typebench:
    """Drives the daemon's callback and records what the document receives."""

    #: main's globals this harness replaces, restored by close()/__exit__.
    _PATCHED = ("Quartz", "_MOD_CMD", "_MOD_CTRL", "_MOD_ALT", "_in_password_field",
                "_in_terminal_app", "_frontmost_bundle_id", "_panel", "_post_text", "_post_backspaces",
                "callAfter", "tracker", "history", "personal", "_overlay", "_LANGS",
                "spell")

    #: Also live in pairs.py (en_th.suggest reads its own copies, not main's —
    #: v0.7 moved the suggestion policy there) and must be faked in lockstep,
    #: or a test's fake dictionary is silently ignored in favour of whatever
    #: this machine's real personal_dict.json / user_learned.json happen to say.
    _PAIRS_PATCHED = ("tracker", "personal", "spell")

    #: v0.7 layout-pair state, faked in lockstep the same way _PAIRS_PATCHED
    #: is — _decide() reads main's own copies, never pairs.py's, and the
    #: real inputsource.Watcher this harness never calls would otherwise
    #: leave every German scenario silently on en-th.
    _PAIR_STATE = ("_active_source", "_active_pairs", "_active_layout", "_active_extra_chars",
                   "_last_foreign_source", "_watcher", "_ENABLED_PAIRS")

    def __init__(self, text: str = "", dictionary: list[str] | None = None,
                 secure: bool = False, panel_open: bool = False,
                 languages: list[str] | None = None, speller=None,
                 pair: str | None = None, app: str | None = None) -> None:
        self.doc = Document(text, clusters=erase.by_cluster(app))
        self.popups: list[str] = []
        self._saved = {name: getattr(_main, name, None) for name in self._PATCHED}
        self._saved_pairs = {name: getattr(pairs, name, None) for name in self._PAIRS_PATCHED}
        self._saved_pair_state = {name: getattr(_main, name, None) for name in self._PAIR_STATE}
        self._quartz = MagicMock()
        _main.Quartz = self._quartz
        _main._MOD_CMD, _main._MOD_CTRL, _main._MOD_ALT = 1, 2, 4
        self._reset_daemon_state()
        _main._in_password_field = lambda: secure
        _main._in_terminal_app = lambda: False
        _main._frontmost_bundle_id = lambda: app
        _main._panel = MagicMock(focused=panel_open) if panel_open else None
        _main._post_text = self.doc.insert
        _main._post_backspaces = self.doc.backspace
        # The run loop would run these right after the callback returns.
        _main.callAfter = lambda fn, *a: fn(*a)
        _main.tracker = pairs.tracker = MagicMock(
            en_exclusions=frozenset(), th_exclusions=frozenset(), de_exclusions=frozenset(),
            fr_exclusions=frozenset(), it_exclusions=frozenset())
        _main.history = MagicMock()
        _main.personal = pairs.personal = _FakeDictionary(dictionary or [])
        _main._LANGS = list(languages or [])
        if speller is not None:
            # Under mocked AppKit the real spell checker answers nothing, so
            # tests hand in one that behaves like macOS deterministically.
            # Leaving it out is NOT a way to check against the real
            # dictionaries: this module mocks AppKit at import, so every
            # accent case reads back as "nothing offered". That, and
            # _in_password_field() answering True for a process with no
            # frontmost app of its own, is what a "German accent restoration
            # is broken" report turned out to be (2026-09-21 — the feature
            # was fine; import AppKit for real *before* this module to see
            # it, as tools/bench_fp.py does).
            _main.spell = pairs.spell = speller
        self.set_pair(pair)
        _main._overlay = _Overlay(self.popups)

    #: Test-only aliases, "<pair>:<side>": "en-de:de" is German active
    #: (recovering English typed with US muscle memory), "en-de:en" is US
    #: active (recovering German typed with QWERTZ muscle memory). A plain
    #: source id cannot say which pair is meant on the shared US side.
    _PAIR_ALIASES: ClassVar[dict[str, tuple[str, str]]] = {
        "en-de:de": ("en-de", "com.apple.keylayout.German"),
        "en-de:en": ("en-de", "com.apple.keylayout.US"),
        "en-fr:fr": ("en-fr", "com.apple.keylayout.French"),
        "en-fr:en": ("en-fr", "com.apple.keylayout.US"),
        "en-it:it": ("en-it", "com.apple.keylayout.Italian"),
        "en-it:en": ("en-it", "com.apple.keylayout.US"),
    }

    def set_pair(self, pair: str | None) -> None:
        """Set which layout pair is "active" and on which of its sides, as if
        the OS reported that input source. `pair=None` (default) leaves en-th
        as the only active pair, matching every test written before v0.7."""
        if pair is None:
            self.set_source(None)
        elif pair in self._PAIR_ALIASES:
            pair_id, source = self._PAIR_ALIASES[pair]
            self.set_source(source, pairs_on=[pair_id])
        else:
            self.set_source(pair, pairs_on=[p.id for p in pairs.PAIRS
                                            if not p.default_on and pair in p.b.sources])

    def set_source(self, source: str | None, pairs_on: list[str] | tuple[str, ...] = (),
                   last_foreign: str | None = None) -> None:
        """Make `source` the active input source with `pairs_on` turned on,
        through main's real _recompute_active_pair() — not by setting its
        results directly: in v0.7 this harness did that, and a bug in the
        resolver itself passed every test (code-reviewer, 2026-09-21)."""
        _main._ENABLED_PAIRS = list(pairs_on)
        _main._last_foreign_source = last_foreign
        _main._watcher = _FakeWatcher(source)
        _main._recompute_active_pair()

    def _reset_daemon_state(self) -> None:
        _main._buf, _main._buf_mode = [], ""
        _main._suggestion, _main._word_len = None, 0
        _main._awaiting_confirm = False
        _main._just_dismissed = False
        _main._glued_to_letter = False
        _main._switch_idx = 0
        _main._paused = False

    def close(self) -> None:
        """Put main and pairs back as they were — other tests share these modules."""
        for name, value in self._saved.items():
            setattr(_main, name, value)
        for name, value in self._saved_pairs.items():
            setattr(pairs, name, value)
        for name, value in self._saved_pair_state.items():
            setattr(_main, name, value)
        self._reset_daemon_state()

    def __enter__(self) -> Typebench:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ── Input ─────────────────────────────────────────────────────────────────

    def type(self, keys: str) -> Typebench:
        """Type `keys` one key at a time, as a person would."""
        for key in keys:
            self.key(key)
        return self

    def key(self, key: str) -> Typebench:
        keycode = _SPECIAL.get(key, _OTHER_KEY)
        self._configure(keycode, key)
        result = _main._callback(None, self._quartz.kCGEventKeyDown, object(), None)
        if result is not None:          # the app receives what the daemon forwards
            self._apply(key)
        return self

    def click(self) -> Typebench:
        """A mouse click somewhere in the document (the caret may move)."""
        _main._callback(None, _main._MOUSE_DOWN_TYPES[0], object(), None)
        return self

    def _configure(self, keycode: int, key: str) -> None:
        q = self._quartz

        def read(event, field):
            return 0 if field == q.kCGEventSourceUserData else keycode

        q.CGEventGetIntegerValueField.side_effect = read
        q.CGEventGetFlags.return_value = 0
        q.CGEventKeyboardGetUnicodeString.return_value = (1, key)

    def _apply(self, key: str) -> None:
        if key == "\b":
            self.doc.backspace()
        elif key == "\x1b":
            pass                        # Esc types nothing
        else:
            self.doc.insert(key)

    # ── Output ────────────────────────────────────────────────────────────────

    @property
    def text(self) -> str:
        return self.doc.text

    @property
    def popup(self) -> str | None:
        """The suggestion currently offered, if any."""
        return _main._suggestion


class _Overlay:
    """Stands in for the floating panel; remembers what was offered."""

    def __init__(self, seen: list[str]) -> None:
        self._seen = seen

    def show(self, suggestion: str, hint: str = "", caret=None) -> None:
        self._seen.append(suggestion)

    def hide(self) -> None:
        pass


class FakeSpeller:
    """Stands in for macOS spelling: `known` words, `accents` to restore."""

    def __init__(self, known: set[str] | None = None,
                 accents: dict[str, str] | None = None) -> None:
        self._known = {w.lower() for w in (known or set())}
        self._accents = {w.lower(): a for w, a in (accents or {}).items()}

    def knows(self, word: str, lang: str) -> bool:
        return word.lower() in self._known

    def accented(self, word: str, lang: str) -> str | None:
        return None if self.knows(word, lang) else self._accents.get(word.lower())


class _FakeDictionary:
    """A personal dictionary holding `words`, twins computed as the real one."""

    def __init__(self, words: list[str]) -> None:
        from personal import LATIN, THAI, detect_lang, twins_for
        self._by_twin: dict[str, tuple[str, str]] = {}
        self.latin_words = frozenset(w.lower() for w in words
                                     if detect_lang(w) == LATIN)
        self.thai_words = frozenset(w for w in words if detect_lang(w) == THAI)
        for word in words:
            lang = detect_lang(word)
            for twin in twins_for(word, lang):
                self._by_twin.setdefault(twin, (word, lang))

    def lookup(self, typed: str, mode: str):
        from personal import LATIN, THAI
        hit = self._by_twin.get(typed)
        if hit is None:
            return None
        word, lang = hit
        wanted = LATIN if mode == "thai" else THAI
        return word if lang == wanted else None


def run(keys: str, **kwargs) -> str:
    """Type `keys` into a fresh document and return the result."""
    with Typebench(**kwargs) as bench:
        return bench.type(keys).text


#: --layout names the layout the *keys typed* belong to, not necessarily the
#: one active in the OS: "German" demonstrates someone with QWERTZ muscle
#: memory typing on a Mac that is actually still set to US (en-de's
#: _meant_german direction — the OS itself is what makes "yeit" ambiguous
#: with plain English, which is why en-de needs inputsource.Watcher at all,
#: unlike Thai, whose own script already says which layout produced it).
_LAYOUT_TO_PAIR = {"thai": "com.apple.keylayout.Thai", "german": "en-de:en"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("keys", help="what to type; two spaces accept a suggestion")
    ap.add_argument("--dict", action="append", default=[],
                    help="a word in the personal dictionary (repeatable)")
    ap.add_argument("--start", default="", help="text already in the document")
    ap.add_argument("--lang", action="append", default=[],
                    help="an extra language to know, e.g. fr (repeatable)")
    ap.add_argument("--layout", choices=sorted(_LAYOUT_TO_PAIR),
                    type=str.lower, help="layout the keys were typed on (Thai, German)")
    ap.add_argument("--app", default=None,
                    help="bundle id of the app typed into, e.g. dev.zed.Zed (Backspace style)")
    args = ap.parse_args()
    bench = Typebench(text=args.start, dictionary=args.dict, languages=args.lang,
                       pair=_LAYOUT_TO_PAIR.get(args.layout) if args.layout else None,
                       app=args.app)
    bench.type(args.keys.replace("\\n", "\n").replace("\\t", "\t"))
    print("typed:    %r" % args.keys)
    print("document: %r" % bench.text)
    print("offered:  %s" % (", ".join(bench.popups) or "—"))


if __name__ == "__main__":
    main()
