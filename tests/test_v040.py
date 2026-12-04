"""Tests for the v0.4.0 wiring in main: personal dictionary in the decision
path, history recorded on accept/dismiss, the Ctrl+Opt+H hotkey, and the new
menu items.

PyObjC is mocked at sys.modules level, as in the other main-level test files.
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

import main as _main_mod  # noqa: E402
import pairs
from history import ACCEPTED, DISMISSED  # noqa: E402

if not isinstance(_main_mod.Quartz, MagicMock):
    _main_mod.Quartz = MagicMock()
_main_mod._MOD_CMD, _main_mod._MOD_CTRL, _main_mod._MOD_ALT = 1, 2, 4


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(_main_mod, "_in_password_field", lambda: False)
    monkeypatch.setattr(_main_mod, "_in_terminal_app", lambda: False)
    monkeypatch.setattr(_main_mod, "_buf", [])
    monkeypatch.setattr(_main_mod, "_buf_mode", "")
    monkeypatch.setattr(_main_mod, "_suggestion", None)
    monkeypatch.setattr(_main_mod, "_awaiting_confirm", False)
    monkeypatch.setattr(_main_mod, "_paused", False)
    monkeypatch.setattr(_main_mod, "_overlay", None)


def _field_reader(keycode):
    q = _main_mod.Quartz
    return lambda event, field: 0 if field == q.kCGEventSourceUserData else keycode


def _send_key(keycode, flags=0):
    q = _main_mod.Quartz
    q.CGEventGetIntegerValueField.side_effect = _field_reader(keycode)
    q.CGEventGetFlags.return_value = flags
    return _main_mod._callback(None, q.kCGEventKeyDown, object(), None)


class _FakePersonal:
    """Stands in for the personal dictionary singleton."""

    def __init__(self, hits=None, thai_words=(), latin_words=()):
        self._hits = hits or {}
        self.thai_words = frozenset(thai_words)
        self.latin_words = frozenset(latin_words)

    def lookup(self, word, mode):
        return self._hits.get((word, mode))


class TestPersonalDictionaryInTheDecisionPath:
    def test_latin_word_offered_from_its_thai_layout_shape(self, monkeypatch):
        # "Maccy" typed on the Thai layout is "?ฟแแั" — not mappable Thai and
        # in no dictionary, so only the personal entry can answer.
        monkeypatch.setattr(pairs, "personal",
                            _FakePersonal({("?ฟแแั", "thai"): "Maccy"}))
        assert _main_mod._get_suggestion("?ฟแแั", "thai") == "Maccy"

    def test_thai_loanword_offered_from_english_keys(self, monkeypatch):
        monkeypatch.setattr(pairs, "personal",
                            _FakePersonal({("s,k]jk", "en"): "หมาล่า"}))
        assert _main_mod._get_suggestion("s,k]jk", "en") == "หมาล่า"

    def test_users_own_thai_word_is_not_flagged(self, monkeypatch):
        # Typing หมาล่า deliberately must stay silent even though it is not in
        # the PyThaiNLP corpus.
        monkeypatch.setattr(pairs, "personal",
                            _FakePersonal(thai_words=["หมาล่า"]))
        assert _main_mod._get_suggestion("หมาล่า", "thai") is None

    def test_users_own_latin_word_counts_as_intentional(self, monkeypatch):
        monkeypatch.setattr(pairs, "personal", _FakePersonal(latin_words=["maccy"]))
        assert pairs._is_intentional_english("Maccy", langs=[]) is True

    def test_dictionary_miss_leaves_the_old_behaviour(self, monkeypatch):
        monkeypatch.setattr(pairs, "personal", _FakePersonal())
        # This test's own word must not be excluded by whatever this machine's
        # real cache/user_learned.json happens to hold — "ดนสกำพ" is the
        # project's own canonical example everywhere (docs, other tests), so
        # dismissing it once for real during manual testing is exactly the
        # kind of thing that quietly makes this test machine-dependent
        # (found while adding v0.7's en-de tests, unrelated to en-de itself).
        monkeypatch.setattr(pairs, "tracker",
                            MagicMock(th_exclusions=frozenset(), en_exclusions=frozenset()))
        assert _main_mod._get_suggestion("ดนสกำพ", "thai") == "folder"


class TestHistoryRecording:
    def _history(self, monkeypatch, enabled=True):
        recorder = MagicMock()
        monkeypatch.setattr(_main_mod, "history", recorder)
        monkeypatch.setattr(_main_mod, "callAfter", MagicMock())
        monkeypatch.setattr(type(_main_mod._SETTINGS), "history_enabled",
                            property(lambda self: enabled))
        return recorder

    def test_accept_is_recorded(self, monkeypatch):
        recorder = self._history(monkeypatch)
        monkeypatch.setattr(_main_mod, "_post_backspaces", lambda n: None)
        monkeypatch.setattr(_main_mod, "_post_text", lambda t: None)
        monkeypatch.setattr(_main_mod.tracker, "record_accept", lambda w, m: None)
        monkeypatch.setattr(_main_mod, "_suggestion", "folder")
        monkeypatch.setattr(_main_mod, "_word_len", 6)
        monkeypatch.setattr(_main_mod, "_trigger_word_orig", "ดนสกำพ")
        monkeypatch.setattr(_main_mod, "_trigger_mode_orig", "thai")
        _main_mod._accept()
        recorder.record.assert_called_once_with("ดนสกำพ", "folder", "thai", ACCEPTED)

    def test_dismiss_is_recorded_with_what_was_offered(self, monkeypatch):
        recorder = self._history(monkeypatch)
        monkeypatch.setattr(_main_mod.tracker, "record_dismiss", lambda w, m: None)
        monkeypatch.setattr(_main_mod, "_suggestion", "อห")
        monkeypatch.setattr(_main_mod, "_trigger_word_orig", "vs")
        monkeypatch.setattr(_main_mod, "_trigger_mode_orig", "en")
        _main_mod._dismiss()
        recorder.record.assert_called_once_with("vs", "อห", "en", DISMISSED)

    def test_writing_happens_off_the_tap_callback(self, monkeypatch):
        recorder = self._history(monkeypatch)
        _main_mod._record_history("ดนสกำพ", "folder", "thai", ACCEPTED)
        recorder.flush.assert_not_called()               # not written inline
        _main_mod.callAfter.assert_called_once_with(recorder.flush)

    def test_nothing_is_recorded_when_history_is_off(self, monkeypatch):
        recorder = self._history(monkeypatch, enabled=False)
        _main_mod._record_history("ดนสกำพ", "folder", "thai", ACCEPTED)
        recorder.record.assert_not_called()
        _main_mod.callAfter.assert_not_called()


class TestHistoryHotkey:
    def test_ctrl_opt_h_opens_the_window_and_is_consumed(self, monkeypatch):
        scheduled = MagicMock()
        monkeypatch.setattr(_main_mod, "callAfter", scheduled)
        result = _send_key(_main_mod._KC_H, flags=_main_mod._MOD_CTRL | _main_mod._MOD_ALT)
        assert result is None                            # the app never sees it
        scheduled.assert_called_once_with(_main_mod.show_panel, "history")

    def test_plain_h_is_not_a_hotkey(self, monkeypatch):
        scheduled = MagicMock()
        monkeypatch.setattr(_main_mod, "callAfter", scheduled)
        monkeypatch.setattr(_main_mod.Quartz, "CGEventKeyboardGetUnicodeString",
                            MagicMock(return_value=(1, "h")))
        assert _send_key(_main_mod._KC_H) is not None
        scheduled.assert_not_called()

    def test_cmd_ctrl_opt_h_is_left_alone(self, monkeypatch):
        scheduled = MagicMock()
        monkeypatch.setattr(_main_mod, "callAfter", scheduled)
        flags = _main_mod._MOD_CTRL | _main_mod._MOD_ALT | _main_mod._MOD_CMD
        assert _send_key(_main_mod._KC_H, flags=flags) is not None
        scheduled.assert_not_called()


class TestMenu:
    def test_menu_offers_both_windows(self):
        import statusbar
        titles = statusbar.menu_titles(statusbar.RUNNING)
        assert "Swap History…" in titles
        assert "My Words…" in titles

    def test_menu_opens_the_right_mode(self, monkeypatch):
        import statusbar
        opened = []
        bar = statusbar.StatusBar.__new__(statusbar.StatusBar)
        bar._on_open = opened.append
        bar.handle("Swap History…")
        bar.handle("My Words…")
        assert opened == ["history", "dictionary"]


class TestOwnWindowIsLeftAlone:
    """The panel's own text fields must not be rewritten by the daemon."""

    def test_keys_pass_through_while_the_panel_is_open(self, monkeypatch):
        monkeypatch.setattr(_main_mod, "_panel", MagicMock(focused=True))
        monkeypatch.setattr(_main_mod, "_buf", ["ด", "น"])
        q = _main_mod.Quartz
        q.CGEventGetIntegerValueField.side_effect = _field_reader(8)
        q.CGEventGetFlags.return_value = 0
        q.CGEventKeyboardGetUnicodeString.return_value = (1, "ส")
        result = _main_mod._callback(None, q.kCGEventKeyDown, object(), None)
        assert result is not None        # the panel receives the key itself
        assert _main_mod._buf == []      # and nothing is buffered for a swap

    def test_space_in_the_panel_does_not_accept(self, monkeypatch):
        overlay = MagicMock()
        monkeypatch.setattr(_main_mod, "_panel", MagicMock(focused=True))
        monkeypatch.setattr(_main_mod, "_overlay", overlay)
        monkeypatch.setattr(_main_mod, "_awaiting_confirm", True)
        monkeypatch.setattr(_main_mod, "_suggestion", "folder")
        monkeypatch.setattr(_main_mod, "_post_text", MagicMock())
        assert _send_key(49) is not None          # Space reaches the panel
        _main_mod._post_text.assert_not_called()  # nothing was injected
        assert _main_mod._awaiting_confirm is False

    def test_closed_panel_does_not_interfere(self, monkeypatch):
        monkeypatch.setattr(_main_mod, "_panel", MagicMock(focused=False))
        q = _main_mod.Quartz
        q.CGEventGetIntegerValueField.side_effect = _field_reader(8)
        q.CGEventGetFlags.return_value = 0
        q.CGEventKeyboardGetUnicodeString.return_value = (1, "ด")
        _main_mod._callback(None, q.kCGEventKeyDown, object(), None)
        assert _main_mod._buf == ["ด"]
