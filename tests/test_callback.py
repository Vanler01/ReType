"""Tests for _callback state handling (BUG-2).

All PyObjC/macOS modules are mocked at sys.modules level before importing
main, so the CGEventTap callback is driven without any real event tap. Each
keydown is simulated by configuring the Quartz mock's return values.
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock
import pytest

_MOCK_MODULES = [
    "Quartz", "AppKit", "CoreFoundation",
    "PyObjCTools", "PyObjCTools.AppHelper",
    "ApplicationServices", "Foundation",
]
for _m in _MOCK_MODULES:
    if _m not in sys.modules:
        sys.modules[_m] = MagicMock()

sys.path.insert(0, str(Path(__file__).parent.parent))

import main as _main_mod
import pairs

# main may have been imported with either the real or mocked Quartz depending
# on test collection order. Force a controlled mock we can configure per event;
# _callback resolves `Quartz` from main's namespace at call time, so this wins.
_main_mod.Quartz = MagicMock()

# Modifier masks come from the mocked Quartz module — make them real ints so
# `flags & (_MOD_CMD | ...)` evaluates numerically instead of returning a mock.
_main_mod._MOD_CMD = 1
_main_mod._MOD_CTRL = 2
_main_mod._MOD_ALT = 4

_KEYDOWN = _main_mod.Quartz.kCGEventKeyDown
_KC_SPACE = 49


@pytest.fixture(autouse=True)
def _no_secure_context(monkeypatch):
    """Never report a password/terminal context here; auto-restored per test
    so other test files (e.g. test_password_guard) see the real functions."""
    monkeypatch.setattr(_main_mod, "_in_password_field", lambda: False)
    monkeypatch.setattr(_main_mod, "_in_terminal_app", lambda: False)


def _reset_state():
    _main_mod._buf = []
    _main_mod._buf_mode = ""
    _main_mod._suggestion = None
    _main_mod._word_len = 0
    _main_mod._awaiting_confirm = False
    _main_mod._just_dismissed = False
    _main_mod._glued_to_letter = False
    _main_mod._switch_idx = 0
    _main_mod._trigger_word_orig = ""
    _main_mod._trigger_mode_orig = ""
    _main_mod._overlay = None
    _main_mod._tap = None


def _field_reader(keycode, marker=0):
    """Build a CGEventGetIntegerValueField side_effect: the source-userData
    field returns `marker`, any other field (the keycode field) returns keycode."""
    q = _main_mod.Quartz

    def _read(event, field):
        if field == q.kCGEventSourceUserData:
            return marker
        return keycode
    return _read


def _send_char(ch):
    q = _main_mod.Quartz
    q.CGEventGetIntegerValueField.side_effect = _field_reader(8)   # non-special keycode
    q.CGEventGetFlags.return_value = 0
    q.CGEventKeyboardGetUnicodeString.return_value = (1, ch)
    return _main_mod._callback(None, _KEYDOWN, object(), None)


def _send_key(keycode):
    q = _main_mod.Quartz
    q.CGEventGetIntegerValueField.side_effect = _field_reader(keycode)
    q.CGEventGetFlags.return_value = 0
    return _main_mod._callback(None, _KEYDOWN, object(), None)


class TestJustDismissedReset:
    def test_typing_after_dismiss_clears_just_dismissed(self):
        # A word typed right after a dismiss must be eligible for suggestion
        # again — the new char resets the flag (BUG-2).
        _reset_state()
        _main_mod._just_dismissed = True
        _send_char("c")
        assert _main_mod._just_dismissed is False
        assert _main_mod._buf == ["c"]

    def test_full_word_after_dismiss_is_buffered(self):
        _reset_state()
        _main_mod._just_dismissed = True
        for ch in "cat":
            _send_char(ch)
        assert _main_mod._just_dismissed is False
        assert "".join(_main_mod._buf) == "cat"

    def test_space_alone_after_dismiss_is_still_swallowed_once(self):
        # Intended behaviour preserved: with no new input, the first Space after
        # a dismiss is a literal space (flag cleared, buffer empty, event passes).
        _reset_state()
        _main_mod._just_dismissed = True
        result = _send_key(_KC_SPACE)
        assert _main_mod._just_dismissed is False
        assert _main_mod._buf == []
        assert result is not None   # Space forwarded to the app, not consumed


class TestSyntheticMarker:
    def test_marked_event_passes_through_without_touching_state(self):
        # A synthetic event tagged with _SYNTH_MARK must be ignored (BUG-9):
        # passed through untouched, never accumulated into the buffer.
        _reset_state()
        _main_mod._buf = ["x"]
        q = _main_mod.Quartz
        q.CGEventGetIntegerValueField.side_effect = _field_reader(
            8, marker=_main_mod._SYNTH_MARK
        )
        q.CGEventGetFlags.return_value = 0
        q.CGEventKeyboardGetUnicodeString.return_value = (1, "c")
        result = _main_mod._callback(None, _KEYDOWN, object(), None)
        assert result is not None       # passed through
        assert _main_mod._buf == ["x"]  # state untouched — not processed as a real key

    def test_unmarked_char_is_processed_normally(self):
        # Sanity: an unmarked (real) char still accumulates.
        _reset_state()
        _send_char("c")
        assert _main_mod._buf == ["c"]


class TestTapReenable:
    """macOS disables a tap whose callback stalls and says so exactly once."""

    def test_timeout_notification_reenables_the_tap(self):
        _reset_state()
        q = _main_mod.Quartz
        q.CGEventTapEnable.reset_mock()
        _main_mod._tap = sentinel = object()
        _main_mod._callback(None, q.kCGEventTapDisabledByTimeout, object(), None)
        q.CGEventTapEnable.assert_called_once_with(sentinel, True)

    def test_user_input_notification_reenables_the_tap(self):
        _reset_state()
        q = _main_mod.Quartz
        q.CGEventTapEnable.reset_mock()
        _main_mod._tap = sentinel = object()
        _main_mod._callback(None, q.kCGEventTapDisabledByUserInput, object(), None)
        q.CGEventTapEnable.assert_called_once_with(sentinel, True)

    def test_reenable_drops_the_half_seen_word(self):
        # Keys typed while the tap was off never reached us, so the buffer no
        # longer matches the text on screen.
        _reset_state()
        for ch in "cat":
            _send_char(ch)
        _main_mod._tap = object()
        _main_mod._callback(
            None, _main_mod.Quartz.kCGEventTapDisabledByTimeout, object(), None
        )
        assert _main_mod._buf == []


class TestMouseResetsBuffer:
    """A click can move the caret; the tap only sees it via mouse-down."""

    def test_click_clears_the_buffered_word(self):
        _reset_state()
        for ch in "ดน":
            _send_char(ch)
        result = _main_mod._callback(None, _main_mod._MOUSE_DOWN_TYPES[0], object(), None)
        assert result is not None          # the click itself passes through
        assert _main_mod._buf == []
        assert _main_mod._buf_mode == ""

    def test_click_closes_an_open_suggestion_without_recording_a_dismiss(self, monkeypatch):
        _reset_state()
        overlay = MagicMock()
        _main_mod._overlay = overlay
        _main_mod._awaiting_confirm = True
        _main_mod._suggestion = "folder"
        _main_mod._trigger_word_orig = "ดนสกำพ"
        _main_mod._trigger_mode_orig = "thai"
        dismissed = MagicMock()
        monkeypatch.setattr(_main_mod.tracker, "record_dismiss", dismissed)
        _main_mod._callback(None, _main_mod._MOUSE_DOWN_TYPES[1], object(), None)
        assert _main_mod._awaiting_confirm is False
        assert _main_mod._suggestion is None
        overlay.hide.assert_called_once()
        dismissed.assert_not_called()     # moving away is not rejecting the word


class TestAcceptSpacing:
    """_accept() must not add a leading space unless a word was glued to a
    letter of the other script (BUG: " folder " at line start)."""

    def _type_and_accept(self, monkeypatch, keys, suggestion="folder"):
        posted = []
        monkeypatch.setattr(_main_mod, "_get_suggestion", lambda w, m: suggestion)
        monkeypatch.setattr(_main_mod, "_post_backspaces", lambda n: posted.append(("bs", n)))
        monkeypatch.setattr(_main_mod, "_post_text", lambda t: posted.append(("text", t)))
        monkeypatch.setattr(_main_mod.tracker, "record_accept", lambda w, m: None)
        monkeypatch.setattr(_main_mod._SETTINGS, "_d",
                            {**_main_mod._SETTINGS._d, "accept_key": "space"})
        for k in keys:
            if k == " ":
                _send_key(_KC_SPACE)
            elif k == "\r":
                _send_key(36)
            elif k == "\b":
                _send_key(51)   # Backspace
            else:
                _send_char(k)
        _send_key(_KC_SPACE)   # first Space: shows the suggestion
        _send_key(_KC_SPACE)   # second Space: accepts it
        return posted

    def test_word_at_line_start_gets_no_leading_space(self, monkeypatch):
        _reset_state()
        posted = self._type_and_accept(monkeypatch, "ดนสกำพ")
        assert posted == [("bs", 6), ("text", "folder ")]

    def test_word_after_return_gets_no_leading_space(self, monkeypatch):
        _reset_state()
        posted = self._type_and_accept(monkeypatch, "\rดนสกำพ")
        assert posted[-1] == ("text", "folder ")

    def test_word_after_punctuation_gets_no_leading_space(self, monkeypatch):
        _reset_state()
        posted = self._type_and_accept(monkeypatch, "(ดนสกำพ")
        assert posted[-1] == ("text", "folder ")

    def test_word_after_space_gets_no_leading_space(self, monkeypatch):
        # "x ดนสกำพ": the first Space finds no suggestion and reaches the app.
        _reset_state()
        posted = []
        calls = iter([None, "folder"])
        monkeypatch.setattr(_main_mod, "_get_suggestion", lambda w, m: next(calls))
        monkeypatch.setattr(_main_mod, "_post_backspaces", lambda n: posted.append(("bs", n)))
        monkeypatch.setattr(_main_mod, "_post_text", lambda t: posted.append(("text", t)))
        monkeypatch.setattr(_main_mod.tracker, "record_accept", lambda w, m: None)
        monkeypatch.setattr(_main_mod._SETTINGS, "_d",
                            {**_main_mod._SETTINGS._d, "accept_key": "space"})
        _send_char("x")
        _send_key(_KC_SPACE)
        for ch in "ดนสกำพ":
            _send_char(ch)
        _send_key(_KC_SPACE)
        _send_key(_KC_SPACE)
        assert posted == [("bs", 6), ("text", "folder ")]

    def test_english_result_glued_to_english_letters_gets_a_gap(self, monkeypatch):
        # "helloดนสกำพ" — layout switched mid-stream with no space typed.
        _reset_state()
        posted = self._type_and_accept(monkeypatch, "helloดนสกำพ")
        assert posted == [("bs", 6), ("text", " folder ")]

    def test_glue_survives_backspacing_the_word_away(self, monkeypatch):
        # "hello" + "ด", Backspace, retype: "o" is still before the caret, so
        # the English result still needs its gap (code-review finding).
        _reset_state()
        posted = self._type_and_accept(monkeypatch, "helloด\bดนสกำพ")
        assert posted == [("bs", 6), ("text", " folder ")]

    def test_backspace_inside_a_known_run_keeps_the_gap(self, monkeypatch):
        # Since v0.5.0 the buffer keeps both scripts, so after two backspaces
        # the daemon still knows "hell" is in front of the caret and separates
        # the English result from it. The backspace count matters as much as
        # the text: getting it wrong leaves a stray character behind, which is
        # exactly what this missed before (code review, v0.5.0).
        _reset_state()
        posted = self._type_and_accept(monkeypatch, "helloด\b\bดนสกำพ")
        assert posted == [("bs", 6), ("text", " folder ")]

    def test_backspace_across_a_switch_resyncs_the_run(self, monkeypatch):
        # Deleting the only Thai character puts the buffer back to one run.
        _reset_state()
        for ch in "helloด":
            _send_char(ch)
        assert (_main_mod._switch_idx, _main_mod._buf_mode) == (5, "thai")
        _send_key(51)                      # Backspace
        assert (_main_mod._switch_idx, _main_mod._buf_mode) == (0, "en")
        assert _main_mod._glued_to_letter is False

    def test_thai_result_glued_to_thai_letters_gets_no_gap(self, monkeypatch):
        # Thai is written without spaces between words — no leading gap, and
        # (v0.7) no trailing space either: accepting must not add a space a
        # Thai sentence would never have (Blanc, 2026-09-21).
        _reset_state()
        posted = self._type_and_accept(monkeypatch, "ฉันdf", suggestion="กด")
        assert posted == [("bs", 2), ("text", "กด")]


class TestV020Buffering:
    """Number-row and Shift-layer keys now join the EN buffer (v0.2.0)."""

    def test_digits_and_capitals_accumulate(self):
        _reset_state()
        for ch in "Tok8ki":            # ธนาคาร typed on the EN layout
            _send_char(ch)
        assert "".join(_main_mod._buf) == "Tok8ki"
        assert _main_mod._buf_mode == "en"

    def test_shift_key_typing_ascii_still_resets(self):
        # Shift+W types '"', which is not a Thai key on Kedmanee.
        _reset_state()
        for ch in 'ab"c':
            _send_char(ch)
        assert _main_mod._buf == ["c"]

    def test_unmapped_digit_resets(self):
        # 2 and 3 type "/" and "_" on the Thai layout — not mapped.
        _reset_state()
        for ch in "ab2c":
            _send_char(ch)
        assert _main_mod._buf == ["c"]

    def test_switch_from_digits_to_thai_keeps_the_whole_run(self):
        # Before v0.5.0 the switch dropped what came first. Now it is kept and
        # remembered, because the run may be one word typed across layouts.
        _reset_state()
        for ch in "8ดน":
            _send_char(ch)
        assert _main_mod._buf == ["8", "ด", "น"]
        assert _main_mod._switch_idx == 1
        assert _main_mod._buf_mode == "thai"
        assert _main_mod._glued_to_letter is True

    def test_mistyped_thai_word_with_number_row_is_offered(self, monkeypatch):
        # End to end through the callback: "8o" Space → popup for คน.
        _reset_state()
        monkeypatch.setattr(pairs, "_EN_CACHED", frozenset())
        monkeypatch.setattr(pairs, "tracker",
                            MagicMock(en_exclusions=frozenset(), th_exclusions=frozenset()))
        for ch in "8o":
            _send_char(ch)
        result = _send_key(_KC_SPACE)
        assert result is None                     # Space consumed: popup shown
        assert _main_mod._suggestion == "คน"
