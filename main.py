#!/usr/bin/env python3
"""
Retype daemon — bidirectional keyboard-swap suggestion
────────────────────────────────────────────────────────────────
Direction A  (Thai mode on → type ดนสกำพ → suggest "folder")
Direction B  (English mode on → type df → suggest "กด")

Trigger: Space
  Space again  → accept (replace typed chars with suggestion)
  Esc          → dismiss (silent)
  Any other    → dismiss, key forwarded

Requires Accessibility:
  System Settings → Privacy & Security → Accessibility → add Retype.app
  (or python3 / Terminal when run from source); the menu-bar item shows ⚠ until then
"""

import fcntl
import os
import signal
import sys

sys.path.insert(0, os.path.dirname(__file__))

from pathlib import Path

import erase
import keyboard_map
from history import ACCEPTED, DISMISSED, history
import inputsource
from keyboard_map import EN_TO_THAI
from lexicon import spell, is_english_word
import mixed
from logutil import log, setup_logging
import pairs
from pairs import en_th
from paths import DATA_DIR
from personal import personal
from procutil import is_our_daemon, swift_daemon_pids
from settings import Settings
from settings import mtime as settings_mtime
from updater import load_en_internet_cache, run_background_update, tracker

_SETTINGS  = Settings()
_PID_FILE  = DATA_DIR / "daemon.pid"
_LOCK_FILE = DATA_DIR / "daemon.lock"

import Quartz
from AppKit import NSApplication
from CoreFoundation import (
    CFMachPortCreateRunLoopSource,
    CFRunLoopAddSource,
    CFRunLoopGetCurrent,
    kCFRunLoopCommonModes,
)
from PyObjCTools.AppHelper import callAfter, callLater, runEventLoop

from caret import caret_rect

# ── Password / secure-field detection ────────────────────────────────────────
# Uses the Accessibility API to check if the focused UI element is a secure
# text field (password box). Only native macOS / browser password fields are
# detectable this way; terminal prompts (sudo, ssh) are NOT detected.
#
# The query is IPC to the frontmost app and runs inside the tap callback. A hung
# app would block it for the default ~6 s, and macOS disables any tap whose
# callback stalls (kCGEventTapDisabledByTimeout). Setting the timeout on the
# system-wide element makes it the global default for every AX call we make.
_AX_TIMEOUT_S        = 0.25
_AX_ERR_CANNOT_COMPLETE = -25204   # kAXErrorCannotComplete — includes timeouts

try:
    from ApplicationServices import (
        AXUIElementCopyAttributeValue as _AXAttr,
    )
    from ApplicationServices import (
        AXUIElementCreateSystemWide as _AXSystem,
    )
    from ApplicationServices import (
        AXUIElementSetMessagingTimeout as _AXSetTimeout,
    )
    _AX_SYSREF    = _AXSystem()
    _AXSetTimeout(_AX_SYSREF, _AX_TIMEOUT_S)
    _AX_AVAILABLE = True
except Exception:
    _AX_AVAILABLE = False

def _in_password_field() -> bool:
    """True when the focused element is an AXSecureTextField.

    An app too slow to answer counts as secure: staying silent for one keystroke
    is harmless, guessing "not a password field" is not.
    """
    if not _AX_AVAILABLE:
        return False
    try:
        err, el = _AXAttr(_AX_SYSREF, "AXFocusedUIElement", None)
        if err == _AX_ERR_CANNOT_COMPLETE:
            return True
        if err != 0 or not el:
            return False
        err2, role = _AXAttr(el, "AXRole", None)
        if err2 == _AX_ERR_CANNOT_COMPLETE:
            return True
        return err2 == 0 and role == "AXSecureTextField"
    except Exception:
        return False

# Terminal emulators render sudo/ssh/mysql password prompts as ordinary text
# areas, so Accessibility never reports a secure field (the AXSecureTextField
# check above always returns False there). Typing into such a prompt would risk
# injecting a suggestion into a password. Word-swap is also rarely useful for
# shell commands, so we suppress ALL suggestions while a terminal is frontmost.
_BLOCKED_BUNDLES: frozenset[str] = frozenset({
    "com.apple.Terminal",
    "com.googlecode.iterm2",
    "co.zeit.hyper",
    "net.kovidgoyal.kitty",
    "io.alacritty",
    "com.github.wez.wezterm",
    "dev.warp.Warp-Stable",
    "org.tabby",
})

def _is_blocked_bundle(bundle_id: str | None) -> bool:
    """True if bundle_id is a terminal where we must stay silent (pure check)."""
    return bool(bundle_id) and bundle_id in _BLOCKED_BUNDLES

def _frontmost_bundle_id() -> str | None:
    """Bundle identifier of the frontmost application, or None if unavailable."""
    try:
        from AppKit import NSWorkspace
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is None:
            return None
        return app.bundleIdentifier()
    except Exception:
        return None

def _in_terminal_app() -> bool:
    """True when the frontmost app is a terminal emulator (password-unsafe)."""
    return _is_blocked_bundle(_frontmost_bundle_id())

# ── Active layout pair (v0.7) ─────────────────────────────────────────────────
# Which pair (if any) besides en-th is live right now, derived from the active
# TIS input source. inputsource.read() is Carbon IPC (§2.2 of the v0.7 plan:
# 0.36 ms measured, later remeasured at 0.002 ms on this machine — still never
# called from the tap callback, which is a hygiene rule, not just a latency
# one) — only _watcher.current is ever cheap enough for that. The callback
# reads _active_pairs/_active_layout/_active_extra_chars only; every write happens on the run
# loop, in _recompute_active_pair() or its poll wrapper below.


#: Pair ids turned on besides en-th (settings "enabled_pairs"), refreshed in
#: _poll_external_changes the same way _LANGS is — reading _SETTINGS.
#: enabled_pairs directly would miss a `retype --pair enable en-de` run from
#: another process, since _SETTINGS itself is only ever constructed once.
def _pairs_on(enabled: list[str], disabled: list[str],
              installed: frozenset[str]) -> list[str]:
    """Pair ids that are on beyond en-th: the ones turned on by hand, plus —
    unless turned off by hand — every Latin pair whose layout is in the
    user's input menu (v0.7.1). Someone with only ABC and Thai gets no
    French or German suggestions; add the French layout and en-fr is on."""
    on = [pair_id for pair_id in enabled if pair_id not in disabled]
    for pair in pairs.PAIRS:
        if pair.default_on or pair.id in on or pair.id in disabled:
            continue
        if pair.b.sources & installed:
            on.append(pair.id)
    return on


#: Keyboard input sources in the user's input menu. Read on the run loop at
#: start and on every poll (inputsource.enabled_sources is a TIS call — never
#: at import, never in the tap callback).
_INSTALLED_SOURCES: frozenset[str] = frozenset()

_ENABLED_PAIRS: list[str] = _pairs_on(_SETTINGS.enabled_pairs, _SETTINGS.disabled_pairs,
                                      _INSTALLED_SOURCES)


def _pair_enabled(pair: pairs.Pair) -> bool:
    return pair.default_on or pair.id in _ENABLED_PAIRS


def _pair_languages(enabled_pairs: list[str]) -> list[str]:
    """Language codes the layout pairs that are on imply on their own.

    Turning on en-de says "I type German on this machine" as plainly as
    `retype --lang add de` does, and the pair's own policy already asks macOS's
    German dictionary about every word it looks at. Without this the other
    half of the daemon never heard about it: a German word typed on the German
    layout still went through en-th's Direction B with no German dictionary to
    vouch for it, and "auf" was offered "ฟีด" (measured 2026-09-21).

    English is never one of these — NSSpellChecker accepts "df" and "vs",
    which would kill Direction B (v0.6.0's own rule) — and neither is Thai,
    which is validated against the PyThaiNLP corpus, not a spelling service.
    """
    codes: list[str] = []
    for pair in pairs.PAIRS:
        if pair.default_on or pair.id not in enabled_pairs:
            continue
        for side in (pair.a, pair.b):
            if side.code not in ("en", "th") and side.code not in codes:
                codes.append(side.code)
    return codes


def _effective_langs(settings_langs: list[str], enabled_pairs: list[str]) -> list[str]:
    """What the daemon treats as "languages this person writes": the ones they
    turned on by name, plus the ones an enabled layout pair already implies."""
    return settings_langs + [code for code in _pair_languages(enabled_pairs)
                             if code not in settings_langs]


#: Latin languages besides English the daemon knows this person writes: the
#: settings' own "languages" list plus whatever the enabled pairs imply (see
#: _effective_langs). Their words must not be flagged, and their accents can be
#: restored. Not pair-specific (accent restoration uses it too), so main.py
#: keeps the one copy and hands it to en_th.suggest() at call time.
_LANGS: list[str] = _effective_langs(_SETTINGS.languages, _ENABLED_PAIRS)


def _recompute_active_pair() -> None:
    """Derive _active_source/_active_pairs/_active_layout/_active_extra_chars
    from _watcher.current (already fresh — either a poll just refreshed it, or
    a notification already did). Cheap, but still never called from the tap
    callback itself — see the module note above. A no-op before main() has
    built _watcher (module import must never call inputsource.read() itself
    — tests/test_inputsource.py's "never called from the tap callback" check
    imports this module standalone, with no daemon ever started).

    Which Latin pairs get a say (v0.7.1 — until then, only the first match):
    - one of a pair's own layouts is active → that pair alone, recovering
      English typed with US muscle memory;
    - US/ABC is active → every Latin pair that is on, each recovering its own
      language typed with that layout's muscle memory. The pair whose layout
      was used last goes first: that is where the muscle memory comes from.
    - anything else (Thai) → none; en-th covers it, as it always has.

    Deliberately NOT `pairs.pair_for_source(_active_source)`: its "first
    pair registered wins" answer is always en-th for the shared English
    source, and the Latin pairs' "US active" direction would never fire
    (code-reviewer, 2026-09-21 — caught by a real run, not by the test suite:
    typebench.set_pair() then set _active_pair directly and bypassed this
    function; it goes through it now)."""
    global _active_source, _active_pairs, _active_layout, _active_extra_chars
    global _last_foreign_source
    if _watcher is None:
        return
    _active_source = _watcher.current
    latin = [pair for pair in pairs.PAIRS
             if pair is not pairs.EN_TH and _pair_enabled(pair)]
    own = [pair for pair in latin if _active_source in pair.b.sources]
    _active_layout = pairs.foreign_layout(_active_source)
    if _active_layout is not None:
        _last_foreign_source = _active_source
    if own:
        _active_pairs = (own[0],)
    elif _active_source in pairs.EN_TH.a.sources:
        latin.sort(key=lambda pair: _last_foreign_source not in pair.b.sources)
        _active_pairs = tuple(latin)
    else:
        _active_pairs = ()
    extra: set[str] = set()
    for pair in _active_pairs:
        extra |= pairs.LATIN_POLICIES[pair.id].extra_chars
    if _active_layout is not None:
        # en-th reads keys through this layout (see _get_suggestion), so the
        # buffer must keep what it types at Kedmanee's letter keys.
        extra |= keyboard_map.thai_key_chars(_active_layout.name)
    _active_extra_chars = frozenset(extra)


def _poll_active_pair() -> None:
    """Poll fallback: re-read the input source, then recompute. Catches a
    switch missed while a modal loop suspended notification delivery."""
    if _watcher is None:
        return
    _watcher.refresh()
    _recompute_active_pair()


#: Built in main() — never at import time (module import must stay free of
#: real TIS/Carbon calls; see _recompute_active_pair's docstring above).
_watcher: inputsource.Watcher | None = None
_active_source: str | None = None
_active_pairs: tuple[pairs.Pair, ...] = ()
#: The foreign Latin layout that is active, if any (whether or not its pair
#: is on) — en-th reads the keys through it.
_active_layout: pairs.Layout | None = None
#: The last foreign Latin layout seen active: where muscle memory comes from
#: when the user is back on US/ABC.
_last_foreign_source: str | None = None
_active_extra_chars: frozenset[str] = frozenset()

# ── State ─────────────────────────────────────────────────────────────────────
_buf: list[str]   = []
_buf_mode: str    = ""   # "thai" | "en" | ""
_suggestion: str | None = None
_word_len: int    = 0
_trigger_last_ch: str = ""
_trigger_word_orig: str = ""   # original word that triggered popup (for tracker)
_trigger_mode_orig: str = ""   # its mode
_awaiting_confirm  = False
_just_dismissed    = False
# True when the buffered word began by switching script straight after a letter
# ("helloดนสกำพ"): the accepted English word then needs a separating space. Any
# other start — line start, after a space, after punctuation — needs none.
# It is set on the script switch and cleared only at real boundaries (space,
# Return, punctuation, click, …) — never just because the buffer is empty, since
# backspacing the current word away leaves the glued letter before the caret.
_glued_to_letter   = False
# Index in _buf where the current script run starts. 0 means the whole buffer
# is one run; anything else means the word was typed across two layouts, which
# is what mixed.py reads (v0.5.0).
_switch_idx        = 0
_settings_mtime    = settings_mtime()
_tap               = None   # the CFMachPort, so the callback can re-enable it
_paused            = False  # set from the menu bar; every event passes through untouched
_statusbar         = None
_panel             = None
# Tag stamped on our own synthetic events (via the source's userData) so the
# callback identifies them by content instead of counting. The old counter
# could mismatch when real keys interleaved with async CGEventPost delivery
# (BUG-9). Verified to survive the HID tap round-trip.
_SYNTH_MARK        = 0x454E5448   # "ENTH"
_overlay           = None

_KC_SPACE  = 49
_KC_ESCAPE = 53
_KC_BS     = 51
_KC_RETURN = 36
_KC_TAB    = 48
_KC_H      = 4     # Ctrl+Opt+H opens the history window

_MOD_CMD  = Quartz.kCGEventFlagMaskCommand
_MOD_CTRL = Quartz.kCGEventFlagMaskControl
_MOD_ALT  = Quartz.kCGEventFlagMaskAlternate

_MOUSE_DOWN_TYPES = (
    Quartz.kCGEventLeftMouseDown,
    Quartz.kCGEventRightMouseDown,
    Quartz.kCGEventOtherMouseDown,
)
# Key-downs to act on, plus mouse-downs so a click resets the buffered word.
# Tap-disabled notifications need no bit: macOS always delivers them.
_EVENT_MASK = Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown)
for _t in _MOUSE_DOWN_TYPES:
    _EVENT_MASK |= Quartz.CGEventMaskBit(_t)

# ── Keystroke injection ───────────────────────────────────────────────────────
# Every synthetic event is tagged on its source with _SYNTH_MARK (userData).
# The callback recognises that tag and passes the event straight through, so
# injected keystrokes are never re-processed — regardless of how async
# CGEventPost interleaves them with real keys (BUG-9, replaces the old counter).

def _synth_source() -> "Quartz.CGEventSourceRef":
    """A HID event source tagged so our own events are identifiable downstream."""
    src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
    Quartz.CGEventSourceSetUserData(src, _SYNTH_MARK)
    return src


def _post_backspaces(n: int) -> None:
    if n <= 0:
        return
    src = _synth_source()
    for _ in range(n):
        Quartz.CGEventPost(Quartz.kCGHIDEventTap,
                           Quartz.CGEventCreateKeyboardEvent(src, _KC_BS, True))
        Quartz.CGEventPost(Quartz.kCGHIDEventTap,
                           Quartz.CGEventCreateKeyboardEvent(src, _KC_BS, False))


def _post_text(text: str) -> None:
    src = _synth_source()
    for ch in text:
        down = Quartz.CGEventCreateKeyboardEvent(src, 0, True)
        Quartz.CGEventKeyboardSetUnicodeString(down, len(ch), ch)
        up = Quartz.CGEventCreateKeyboardEvent(src, 0, False)
        Quartz.CGEventKeyboardSetUnicodeString(up, len(ch), ch)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, down)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, up)

# ── Accept / dismiss ──────────────────────────────────────────────────────────
def _record_history(typed: str, suggested: str, mode: str, action: str) -> None:
    """Add one answered suggestion to the history, if it is switched on.

    Recording is in memory; the file is written on the run loop, because this
    runs inside the tap callback and a stalled callback disables the tap.
    """
    if not _SETTINGS.history_enabled:
        return
    history.record(typed, suggested, mode, action)
    callAfter(history.flush)


def _accept() -> None:
    global _buf, _buf_mode, _suggestion, _word_len, _trigger_last_ch
    global _awaiting_confirm, _glued_to_letter
    global _trigger_word_orig, _trigger_mode_orig
    if not _suggestion:
        return
    text = _suggestion
    n    = _word_len
    w, m = _trigger_word_orig, _trigger_mode_orig
    # Only an English result glued to a preceding letter needs a leading gap;
    # Thai is written without spaces between words, so a Thai result never
    # gets one. ACCENT_MODE always restores a Latin word, so it is spaced.
    writes_spaces = True if m == ACCENT_MODE else pairs.OUTPUT_WRITES_SPACES.get(m, True)
    gap = " " if (_glued_to_letter and writes_spaces) else ""
    # The trailing space is the same story: accepting used to always add one,
    # on the assumption that pressing Space to confirm also means "end of
    # word" — true for English, wrong for Thai, which put a space in the
    # middle of a Thai sentence typed on the wrong layout.
    trailing = " " if writes_spaces else ""
    _buf.clear(); _buf_mode = ""
    _suggestion = None; _word_len = 0; _trigger_last_ch = ""
    _trigger_word_orig = ""; _trigger_mode_orig = ""
    _awaiting_confirm = False; _glued_to_letter = False
    if _overlay:
        _overlay.hide()
    if w:
        if m != ACCENT_MODE:
            tracker.record_accept(w, m)
        _record_history(w, text, m, ACCEPTED)
    _post_backspaces(_erase_presses(w + " " if m == ACCENT_MODE else w, n))
    _post_text(gap + text + trailing)


def _erase_presses(erased: str, n: int) -> int:
    """Backspace presses that remove the n code points just typed (erased).

    Zed deletes a whole grapheme cluster per press, so 6 presses for
    ``ยัะ้นื`` (3 clusters) ate 3 characters before the word (v0.7.3,
    ``erase.py``). The frontmost-app lookup is the one ``_in_terminal_app``
    already makes on every key. Falls back to n when the word is unknown.
    """
    if len(erased) != n:
        return n
    return erase.presses(erased, erase.by_cluster(_frontmost_bundle_id()))


def _dismiss() -> None:
    global _suggestion, _word_len, _trigger_last_ch, _awaiting_confirm, _just_dismissed
    global _trigger_word_orig, _trigger_mode_orig, _glued_to_letter
    w, m = _trigger_word_orig, _trigger_mode_orig
    offered = _suggestion or ""
    _suggestion = None; _word_len = 0; _trigger_last_ch = ""
    _trigger_word_orig = ""; _trigger_mode_orig = ""
    _awaiting_confirm = False
    _just_dismissed   = True
    _glued_to_letter  = False
    if w:
        if m != ACCENT_MODE:
            tracker.record_dismiss(w, m)
        _record_history(w, offered, m, DISMISSED)
    if _overlay:
        _overlay.hide()

# ── Suggestion logic ──────────────────────────────────────────────────────────
def _get_suggestion(word: str, mode: str) -> str | None:
    """en-th's answer for `word` (the Latin pairs are tried after it, in
    _decide). On AZERTY, QWERTZ or QZERTY the characters typed are not the
    US keys Kedmanee is laid out on — "c]t" (และ) arrives as "c$t" on
    French — so en-th reads the keys back through the active layout, while
    the user's intent is still judged on what was actually typed (v0.7.1)."""
    if mode == "en" and _active_layout is not None:
        keys = keyboard_map.to_us_keys(word, _active_layout.name)
        return en_th.suggest(keys, mode, _LANGS, typed=word)
    return en_th.suggest(word, mode, _LANGS)

# ── Popup / pause ─────────────────────────────────────────────────────────────
def _show_overlay(suggestion: str) -> None:
    """Show the popup next to the caret. Runs on the main run loop right after
    the tap callback; skips a suggestion the user already answered."""
    if not _overlay or not _awaiting_confirm or _suggestion != suggestion:
        return
    # Focus may have moved since Space was pressed; never open a popup over a
    # password field or terminal.
    if _in_password_field() or _in_terminal_app():
        _cancel_pending()
        return
    accept_hint = "Enter" if _SETTINGS.accept_key == "enter" else "Space"
    dismiss_hint = "Esc/BS" if _SETTINGS.dismiss_bs else "Esc"
    _overlay.show(suggestion, "%s=accept  %s=dismiss" % (accept_hint, dismiss_hint),
                  caret=caret_rect())


def show_panel(mode: str = "history") -> None:
    """Open the History / My Words window. Runs on the run loop."""
    global _panel
    if _panel is None:
        from panel import SwapPanel
        _panel = SwapPanel(
            entries=lambda: history.entries,
            words=lambda: personal.entries,
            add_word=lambda word, force: personal.add(word, force=force),
            remove_word=personal.remove,
            never_suggest=tracker.exclude,
            clear_history=history.clear,
        )
    _panel.show(mode)


#: Shortest word worth looking for a missing accent in.
ACCENT_MIN_LEN = 4

#: Direction of an accent offer. It is deliberately neither "en" nor "thai":
#: those feed the learned-exclusion lists for the two swap directions, and a
#: missing accent has nothing to do with either (code review, v0.6.0).
ACCENT_MODE = "accent"


def _maybe_accent(word: str) -> None:
    """Offer the accented spelling of the word just typed: "etre" → "être".

    Runs on the run loop, not in the tap callback: asking for spelling guesses
    is slower than a keystroke may be. It does nothing if anything has been
    typed since, so it can never fight with what the user is doing.
    """
    global _suggestion, _word_len, _trigger_last_ch
    global _trigger_word_orig, _trigger_mode_orig, _awaiting_confirm
    if _awaiting_confirm or _buf or _paused:
        return
    if (_panel is not None and _panel.focused) or _in_password_field() or _in_terminal_app():
        return
    # An English word is spelled right in English: French or German being on
    # must not turn "thai" into "thaï" (Blanc, 2026-10-10).
    if is_english_word(word):
        return
    for lang in _LANGS:
        accented = spell.accented(word, lang)
        if not accented:
            continue
        _suggestion = accented
        # The space that ended the word is replaced along with it.
        _word_len = len(word) + 1
        _trigger_last_ch = word[-1]
        _trigger_word_orig = word
        _trigger_mode_orig = ACCENT_MODE
        _awaiting_confirm = True
        if _overlay:
            _show_overlay(accented)
        return


def set_paused(paused: bool) -> None:
    """Pause or resume suggestions (menu bar). Pausing drops the current word
    and any open popup."""
    global _paused
    _paused = paused
    if paused:
        _cancel_pending()
    else:
        _poll_active_pair()   # layout may have changed while paused
    log.info("suggestions %s", "paused" if paused else "resumed")


#: How much better a mixed reading must be before it overrides the plain one.
MIXED_MARGIN = 0.3


def _script_of(ch: str) -> str:
    return "thai" if mixed.is_thai(ch) else "en"


def _resync_run() -> None:
    """Work out which script run the buffer now ends with.

    Backspace can delete across a layout switch, and since v0.5.0 the buffer
    keeps both scripts — leaving `_buf_mode` and `_switch_idx` describing text
    that is no longer there would make the next accept delete the wrong number
    of characters (code review, v0.5.0).
    """
    global _buf_mode, _switch_idx, _glued_to_letter
    if not _buf:
        _buf_mode = ""
        _switch_idx = 0
        return
    _buf_mode = _script_of(_buf[-1])
    start = len(_buf) - 1
    while start > 0 and _script_of(_buf[start - 1]) == _buf_mode:
        start -= 1
    _switch_idx = start
    _glued_to_letter = start > 0


def _decide(run: str, switch_idx: int, mode: str) -> tuple[str, str, str] | None:
    """What to offer for `run`, as (suggestion, what it replaces, direction).

    Two readings compete: the text typed since the last layout change (what
    every version before v0.5.0 looked at), and the whole run read as one word
    typed across both layouts. The mixed reading has to be clearly better,
    because it replaces more of what the user typed.
    """
    tail = run[switch_idx:]
    plain = _get_suggestion(tail, mode)
    # record_mode is what tracker/history calls this suggestion's direction —
    # normally the same as the script `mode` that triggered it, except en-de
    # (v0.7): both its directions type in the "en" script bucket, but must
    # learn into tracker.de_exclusions, not en_th's own en_exclusions
    # (pairs.OUTPUT_WRITES_SPACES has a "de" entry for the same reason).
    record_mode = mode
    latin_hit = False
    if plain is None and mode == "en":
        for pair in _active_pairs:
            plain = pairs.LATIN_POLICIES[pair.id].suggest(tail, _active_source,
                                                          _last_foreign_source)
            if plain is not None:
                record_mode = pair.b.code
                latin_hit = True
                break
    # The Latin pairs are Latin↔Latin (Pair.mixed=False, §2.7): mixed.py's
    # cross-script scoring has nothing to say against one of their answers.
    # A Thai/Latin switch inside the word is still worth scoring whenever
    # they had none — until v0.7.1 turning en-de on switched that off on
    # US/ABC altogether. On a foreign layout the keys are not US ones, and
    # mixed.py only knows those.
    if switch_idx <= 0 or latin_hit or _active_layout is not None:
        return (plain, tail, record_mode) if plain else None

    candidate = mixed.best(run, personal.latin_words, personal.thai_words)
    if candidate:
        floor = mixed.plain_score(tail) if plain else 0.0
        if candidate.score >= floor + MIXED_MARGIN:
            # A Thai result means English keys were typed, and the other way
            # round — the same convention the single-script path uses.
            return (candidate.text, run, "thai" if candidate.lang == "en" else "en")
    return (plain, tail, record_mode) if plain else None


# ── CGEventTap callback ───────────────────────────────────────────────────────
def _cancel_pending() -> None:
    """Forget the buffered word and any open suggestion, without recording a
    dismiss — the user did not reject the word, the context just changed."""
    global _buf_mode, _suggestion, _word_len, _trigger_last_ch
    global _trigger_word_orig, _trigger_mode_orig, _awaiting_confirm, _glued_to_letter
    global _switch_idx
    _buf.clear(); _buf_mode = ""; _glued_to_letter = False; _switch_idx = 0
    if _awaiting_confirm:
        _awaiting_confirm = False
        _suggestion = None; _word_len = 0
        _trigger_last_ch = ""; _trigger_word_orig = ""; _trigger_mode_orig = ""
        if _overlay:
            _overlay.hide()


def _callback(proxy, event_type, event, refcon):
    global _buf, _buf_mode, _suggestion, _word_len, _trigger_last_ch
    global _trigger_word_orig, _trigger_mode_orig
    global _awaiting_confirm, _just_dismissed, _glued_to_letter, _switch_idx

    # macOS switches the tap off when a callback is too slow or on some user
    # input, and reports it exactly once through this event. Without turning it
    # back on the daemon keeps running but never sees another key.
    if event_type in (Quartz.kCGEventTapDisabledByTimeout,
                      Quartz.kCGEventTapDisabledByUserInput):
        if _tap is not None:
            Quartz.CGEventTapEnable(_tap, True)
        _cancel_pending()   # keys typed while the tap was off were never seen
        # The layout may have changed while the tap was off (e.g. a modal
        # loop ran); deferred, since this is still the callback itself.
        callAfter(_poll_active_pair)
        return event

    if _paused:
        return event

    # Our own window is a text field like any other, and none of the guards
    # below know about Retype itself. Without this, typing a word into
    # "My Words" and pressing Space would make the daemon backspace and
    # rewrite what is being typed (code review, v0.4.0). Only while it has
    # focus: left open behind another app, it must not switch Retype off
    # everywhere else (v0.7.0).
    if _panel is not None and _panel.focused:
        _cancel_pending()
        return event

    # A click can move the caret or focus another field, neither of which a
    # keyboard tap sees. Keeping the buffer would make the next accept delete
    # characters that belong to wherever the caret is now.
    if event_type in _MOUSE_DOWN_TYPES:
        _cancel_pending()
        return event

    if event_type != Quartz.kCGEventKeyDown:
        return event
    # Our own synthetic events carry _SYNTH_MARK on their source — pass them
    # straight through so injected keystrokes are never re-processed (BUG-9).
    if Quartz.CGEventGetIntegerValueField(event, Quartz.kCGEventSourceUserData) == _SYNTH_MARK:
        return event

    # ── Security: silent pass-through in password fields and terminals ───────
    # Terminals are included because their password prompts are invisible to
    # the Accessibility secure-field check (BUG-1).
    if _in_password_field() or _in_terminal_app():
        _cancel_pending()
        return event

    keycode = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
    flags   = Quartz.CGEventGetFlags(event)

    # Ctrl+Opt+H opens the history window. Checked before the modifier
    # bail-out below, and consumed so the app underneath never sees it.
    if (keycode == _KC_H and flags & _MOD_CTRL and flags & _MOD_ALT
            and not flags & _MOD_CMD):
        callAfter(show_panel, "history")
        return None

    if flags & (_MOD_CMD | _MOD_CTRL | _MOD_ALT):
        if _awaiting_confirm:
            _dismiss()          # records dismiss + sets _just_dismissed
        _buf.clear(); _buf_mode = ""; _glued_to_letter = False; _switch_idx = 0
        return event

    # ── Popup visible ─────────────────────────────────────────────────────────
    if _awaiting_confirm:
        # Accept — Space or Enter depending on settings
        if (keycode == _KC_SPACE  and _SETTINGS.accept_key == "space") or \
           (keycode == _KC_RETURN and _SETTINGS.accept_key == "enter"):
            _accept()
            return None

        # Esc — always a clean silent dismiss (Esc has no text effect in any app)
        if keycode == _KC_ESCAPE:
            _dismiss()
            return None

        # Backspace — behaviour depends on settings
        if keycode == _KC_BS:
            if _SETTINGS.dismiss_bs:
                # Backspace configured as dismiss: re-inject the char so text is preserved.
                last_ch = _trigger_last_ch
                _dismiss()
                if last_ch:
                    _post_text(last_ch)
                return event
            else:
                # Backspace not configured as dismiss: popup closes, BS deletes normally.
                _dismiss()
                return event

        _dismiss()
        _buf.clear(); _buf_mode = ""; _glued_to_letter = False; _switch_idx = 0
        return event

    # ── Normal mode ───────────────────────────────────────────────────────────
    if keycode == _KC_SPACE:
        if _just_dismissed:
            _just_dismissed = False
            _buf.clear(); _buf_mode = ""; _glued_to_letter = False; _switch_idx = 0
            return event
        run_text = "".join(_buf)
        _switch_idx_at_space = _switch_idx
        decision = _decide(run_text, _switch_idx, _buf_mode)
        _buf.clear(); _buf_mode = ""; _switch_idx = 0
        if decision:
            suggestion, word, mode = decision
            if len(word) == len(run_text) and _switch_idx_at_space > 0:
                # The whole run is being replaced, layout switch and all, so
                # the switch was inside this word — there is nothing to
                # separate the suggestion from.
                _glued_to_letter = False
            _suggestion        = suggestion
            _word_len          = len(word)
            _trigger_last_ch   = word[-1] if word else ""
            _trigger_word_orig = word
            _trigger_mode_orig = mode
            _awaiting_confirm  = True
            if _overlay:
                # Finding the caret is Accessibility IPC to the frontmost app;
                # do it after the callback returns so the tap never waits on it.
                callAfter(_show_overlay, suggestion)
            return None           # consume Space; _glued_to_letter kept for _accept()
        # No suggestion — Space forwarded. A word in one of the user's other
        # languages may still be missing its accents; that check is too slow
        # for here, so it happens on the run loop once the key is through.
        _glued_to_letter = False
        if (_LANGS and len(run_text) >= ACCENT_MIN_LEN
                and run_text.isascii() and run_text.isalpha()):
            callAfter(_maybe_accent, run_text)
        return event

    if keycode == _KC_BS:
        if _buf:
            _buf.pop()
            _resync_run()
        else:
            _glued_to_letter = False   # deleting text we never saw — no longer known
        return event

    if keycode in (_KC_RETURN, _KC_ESCAPE, _KC_TAB):
        _buf.clear(); _buf_mode = ""; _glued_to_letter = False; _switch_idx = 0
        return event

    # ── Accumulate character ──────────────────────────────────────────────────
    try:
        n, chars = Quartz.CGEventKeyboardGetUnicodeString(event, 8, None, None)
        if not (n and chars):
            return event
        ch   = chars[0]
        code = ord(ch)

        is_thai = 0x0E00 <= code <= 0x0E7F
        # All Kedmanee-mappable keys go into EN buffer — including ; , . / '
        # (needed because e.g. "ฝีมือ" encodes as "/u,nv" which contains /, ,)
        is_en   = ch in EN_TO_THAI
        # ü ö ä ß etc, sent as-is by macOS when German is the active layout
        # (v0.7): not in EN_TO_THAI's ASCII key set, so without this a German
        # word's buffer would break exactly at its own umlaut. Empty whenever
        # the active pair is not en-de, so the Thai/English character set
        # this gate accepts is unchanged in every other case.
        is_extra = ch in _active_extra_chars

        if is_thai or is_en or is_extra:
            # New word started after a dismiss → allow it to be suggested again.
            # Without this, _just_dismissed would swallow the next Space (BUG-2).
            _just_dismissed = False
            script = _script_of(ch)
            if not _buf:
                _switch_idx = 0
                _glued_to_letter = False
            elif script != _buf_mode:
                # The layout changed mid-word. Keep what came before: the whole
                # run may be one word typed across both layouts (v0.5.0).
                _switch_idx = len(_buf)
                _glued_to_letter = True
            _buf.append(ch)
            _buf_mode = script
            if len(_buf) > mixed.MAX_RUN:
                dropped = len(_buf) - mixed.MAX_RUN
                del _buf[:dropped]
                _switch_idx = max(0, _switch_idx - dropped)

        else:
            _buf.clear(); _buf_mode = ""; _glued_to_letter = False; _switch_idx = 0

    except Exception:
        _buf.clear(); _buf_mode = ""; _glued_to_letter = False; _switch_idx = 0

    return event

# ── Entry point ───────────────────────────────────────────────────────────────
def _kill_existing() -> None:
    """Kill any previously running instance so only one daemon runs at a time."""
    if _PID_FILE.exists():
        try:
            old = int(_PID_FILE.read_text().strip())
            # A stale PID file can name a PID that now belongs to another app
            # (after a crash or reboot) — never signal a process that isn't ours.
            if old != os.getpid() and is_our_daemon(old):
                os.kill(old, signal.SIGTERM)
                import time; time.sleep(0.4)
                # SIGKILL fallback — ensures window is gone before we start
                try:
                    os.kill(old, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        except (ValueError, ProcessLookupError, PermissionError):
            pass


def _yield_to_swift() -> None:
    """Exit cleanly if RetypeSwift is running: it is the product, Python the spec.

    `_claim_singleton` would kill it, and launchd's KeepAlive would bring it back to
    kill this one in turn. A clean exit is not restarted by KeepAlive. To run the
    Python daemon anyway: `retype --stop` first.
    """
    pids = swift_daemon_pids()
    if pids:
        log.info("RetypeSwift is running (PID %s) — the Python daemon steps aside",
                 ", ".join(str(p) for p in pids))
        sys.exit(0)


def _claim_singleton() -> None:
    """Take over as the single running daemon: kill any prior instance and
    record our PID, serialized by an exclusive file lock so two simultaneous
    starts can't both survive (BUG-10). The lock is held only for this
    critical section, so a later start still sees our PID and replaces us."""
    _PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    lock_fd = os.open(str(_LOCK_FILE), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        _kill_existing()
        _PID_FILE.write_text(str(os.getpid()))
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)


def _on_quit() -> None:
    """Menu-bar Quit: keep what was learned, then let the app exit."""
    history.flush()
    _release_pid()


def _release_pid() -> None:
    """Remove the PID file if it still names this process. Runs from atexit,
    and from the menu's Quit — NSApp.terminate_ exits without atexit."""
    try:
        if _PID_FILE.exists() and _PID_FILE.read_text().strip() == str(os.getpid()):
            _PID_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def _create_tap():
    """Create the session event tap, or None without Accessibility permission."""
    return Quartz.CGEventTapCreate(
        Quartz.kCGSessionEventTap,
        Quartz.kCGHeadInsertEventTap,
        Quartz.kCGEventTapOptionDefault,
        _EVENT_MASK,
        _callback,
        None,
    )


def _reload_en_cache() -> None:
    """Pick up the slang list the background updater just wrote; it was read
    at import time, before the first refresh of this run could finish."""
    pairs._EN_CACHED = load_en_internet_cache()


_PERMISSION_RETRY_S = 30
_DICT_POLL_S = 5


def _refresh_external() -> None:
    """Pick up what the CLI changed in another process: words from
    `retype --dict add`, languages from `--lang add`, pairs from
    `--pair enable`. On the run loop — the tap callback must never touch the
    filesystem or call inputsource.read()."""
    global _LANGS, _ENABLED_PAIRS, _settings_mtime, _INSTALLED_SOURCES
    personal.reload_if_changed()
    stamp = settings_mtime()
    installed = inputsource.enabled_sources()
    if stamp != _settings_mtime or installed != _INSTALLED_SOURCES:
        _settings_mtime = stamp
        _INSTALLED_SOURCES = installed   # a layout added to the input menu turns its pair on
        fresh = Settings()
        enabled_pairs = _pairs_on(fresh.enabled_pairs, fresh.disabled_pairs, installed)
        if enabled_pairs != _ENABLED_PAIRS:
            _ENABLED_PAIRS = enabled_pairs
            log.info("pairs: %d enabled beyond en-th", len(_ENABLED_PAIRS))
        # After the pairs, never before: turning one on implies its language.
        languages = _effective_langs(fresh.languages, _ENABLED_PAIRS)
        if languages != _LANGS:
            _LANGS = languages
            spell.forget()      # answers cached for a language now turned off
            log.info("languages: %d turned on", len(_LANGS))
    _poll_active_pair()   # also covers a switch missed while a modal loop ran


def _poll_external_changes() -> None:
    """_refresh_external(), then again in _DICT_POLL_S seconds."""
    _refresh_external()
    callLater(_DICT_POLL_S, _poll_external_changes)


def _install_tap(tap) -> None:
    """Attach a created tap to the run loop and start receiving events."""
    global _tap
    _tap = tap   # the callback re-enables it if macOS switches it off
    src = CFMachPortCreateRunLoopSource(None, tap, 0)
    CFRunLoopAddSource(CFRunLoopGetCurrent(), src, kCFRunLoopCommonModes)
    Quartz.CGEventTapEnable(tap, True)
    if _statusbar:
        from statusbar import PAUSED, RUNNING
        _statusbar.set_state(PAUSED if _paused else RUNNING)
    accept_key = "Enter" if _SETTINGS.accept_key == "enter" else "Space"
    dismiss_key = "Esc/BS" if _SETTINGS.dismiss_bs else "Esc"
    log.info("running — Space=trigger  %s=accept  %s=dismiss", accept_key, dismiss_key)


def _retry_tap() -> None:
    """Try again to create the tap; reschedules itself until permission is
    granted. Runs on the run loop, so the menu bar stays responsive."""
    tap = _create_tap()
    if tap is None:
        log.info("still waiting for Accessibility permission")
        callLater(_PERMISSION_RETRY_S, _retry_tap)
        return
    log.info("Accessibility permission granted")
    _install_tap(tap)


def _request_permission() -> None:
    """Ask macOS to show its Accessibility prompt for this process (once)."""
    try:
        from ApplicationServices import (
            AXIsProcessTrustedWithOptions,
            kAXTrustedCheckOptionPrompt,
        )
        AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
    except ImportError:
        pass


def main() -> None:
    global _overlay, _statusbar, _watcher

    setup_logging()
    _yield_to_swift()
    _claim_singleton()

    # First real TIS read of this run (§2.2/§2.4 of the v0.7 plan) — deferred
    # to here rather than module import so importing main.py (every test file
    # does) never makes a real Carbon call on its own.
    _watcher = inputsource.Watcher(on_change=_recompute_active_pair)
    _refresh_external()   # input menu → which Latin pairs are on; recomputes the pair too

    for char, kept, lost in keyboard_map.FULL_TO_EN_COLLISIONS:
        log.warning("keyboard_map: '%s' types both '%s' and '%s' — using '%s'",
                    char, kept, lost, kept)
    for char, kept, lost in keyboard_map.EN_TO_THAI_COLLISIONS:
        log.warning("keyboard_map: '%s' types both '%s' and '%s' — using '%s'",
                    char, kept, lost, kept)
    for char, kept, lost in keyboard_map.GERMAN_TO_US_COLLISIONS:
        log.warning("keyboard_map: '%s' types both '%s' and '%s' — using '%s'",
                    char, kept, lost, kept)

    # Cleanup PID file on normal / Ctrl+C exit.
    # SIGTERM is intentionally left at default (kills process immediately).
    # Registering a Python SIGTERM handler suppresses the default "terminate"
    # behaviour while the Cocoa run loop is blocking in C, making the process
    # unkillable with `kill`. runEventLoop() handles Ctrl+C (SIGINT) on its own.
    import atexit
    atexit.register(_release_pid)

    # First-run: show settings wizard if not yet configured
    if not _SETTINGS.configured:
        if sys.stdin.isatty():
            _SETTINGS.run_wizard()
        else:
            _SETTINGS.apply_defaults_noninteractive()

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(1)

    from overlay import SuggestionOverlay
    _overlay = SuggestionOverlay()

    from logutil import LOG_FILE
    from statusbar import NO_PERMISSION, StatusBar
    _statusbar = StatusBar(on_pause=set_paused, log_file=str(LOG_FILE),
                           on_quit=_on_quit, on_open=show_panel)

    tap = _create_tap()
    if tap is None:
        # Wait on the run loop rather than sleeping: the menu bar then shows
        # the problem and offers to open the settings, instead of a frozen app.
        log.warning("cannot create event tap — Accessibility permission required "
                    "(System Settings → Privacy & Security → Accessibility); "
                    "retrying every %d s", _PERMISSION_RETRY_S)
        _statusbar.set_state(NO_PERMISSION)
        _request_permission()
        callLater(_PERMISSION_RETRY_S, _retry_tap)
    else:
        _install_tap(tap)

    # Daily slang-list refresh in a daemon thread; reload it once written.
    run_background_update(on_done=_reload_en_cache)
    callLater(_DICT_POLL_S, _poll_external_changes)
    _watcher.start()   # notification-driven refresh from here on
    if _ENABLED_PAIRS:
        log.info("pairs: %d enabled beyond en-th", len(_ENABLED_PAIRS))
    log.info("personal dictionary: %d words · history: %d entries",
             len(personal.words()), len(history.entries))

    runEventLoop()   # integrates Python signal handling with the Cocoa run loop


if __name__ == "__main__":
    main()
