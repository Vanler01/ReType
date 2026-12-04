"""Tests for v0.3.0: pause, deferred caret-placed popup, menu-bar states,
popup geometry, rotating log, data directory.

PyObjC is mocked at sys.modules level as in the other test files; no event
tap, status item or window is ever created.
"""
import logging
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

# Reuse whatever Quartz mock main already holds: test_callback.py replaces it
# at collection time and captures its constants, so replacing it again here
# would break that file's event-type comparisons.
if not isinstance(_main_mod.Quartz, MagicMock):
    _main_mod.Quartz = MagicMock()
_main_mod._MOD_CMD, _main_mod._MOD_CTRL, _main_mod._MOD_ALT = 1, 2, 4
_KC_SPACE = 49


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(_main_mod, "_in_password_field", lambda: False)
    monkeypatch.setattr(_main_mod, "_in_terminal_app", lambda: False)
    monkeypatch.setattr(_main_mod, "_buf", [])
    monkeypatch.setattr(_main_mod, "_buf_mode", "")
    monkeypatch.setattr(_main_mod, "_suggestion", None)
    monkeypatch.setattr(_main_mod, "_awaiting_confirm", False)
    monkeypatch.setattr(_main_mod, "_just_dismissed", False)
    monkeypatch.setattr(_main_mod, "_glued_to_letter", False)
    monkeypatch.setattr(_main_mod, "_overlay", None)
    monkeypatch.setattr(_main_mod, "_paused", False)


def _read_field(keycode):
    q = _main_mod.Quartz
    return lambda event, field: 0 if field == q.kCGEventSourceUserData else keycode


def _send_char(ch):
    q = _main_mod.Quartz
    q.CGEventGetIntegerValueField.side_effect = _read_field(8)
    q.CGEventGetFlags.return_value = 0
    q.CGEventKeyboardGetUnicodeString.return_value = (1, ch)
    return _main_mod._callback(None, q.kCGEventKeyDown, object(), None)


def _send_space():
    q = _main_mod.Quartz
    q.CGEventGetIntegerValueField.side_effect = _read_field(_KC_SPACE)
    q.CGEventGetFlags.return_value = 0
    return _main_mod._callback(None, q.kCGEventKeyDown, object(), None)


# ── Pause ────────────────────────────────────────────────────────────────────

class TestPause:
    def test_paused_daemon_passes_keys_through_untouched(self, monkeypatch):
        monkeypatch.setattr(_main_mod, "_paused", True)
        assert _send_char("c") is not None
        assert _main_mod._buf == []

    def test_pausing_drops_the_open_suggestion(self, monkeypatch):
        overlay = MagicMock()
        monkeypatch.setattr(_main_mod, "_overlay", overlay)
        monkeypatch.setattr(_main_mod, "_awaiting_confirm", True)
        monkeypatch.setattr(_main_mod, "_suggestion", "folder")
        _main_mod.set_paused(True)
        assert _main_mod._awaiting_confirm is False
        overlay.hide.assert_called_once()
        _main_mod.set_paused(False)
        assert _main_mod._paused is False

    def test_tap_is_still_reenabled_while_paused(self, monkeypatch):
        # A paused daemon must come back when resumed, so a disabled tap is
        # turned on again even during the pause.
        monkeypatch.setattr(_main_mod, "_paused", True)
        monkeypatch.setattr(_main_mod, "_tap", sentinel := object())
        q = _main_mod.Quartz
        q.CGEventTapEnable.reset_mock()
        _main_mod._callback(None, q.kCGEventTapDisabledByTimeout, object(), None)
        q.CGEventTapEnable.assert_called_once_with(sentinel, True)


# ── Deferred popup ───────────────────────────────────────────────────────────

class TestDeferredPopup:
    def test_space_schedules_the_popup_instead_of_showing_it(self, monkeypatch):
        overlay = MagicMock()
        scheduled = MagicMock()
        monkeypatch.setattr(_main_mod, "_overlay", overlay)
        monkeypatch.setattr(_main_mod, "callAfter", scheduled)
        monkeypatch.setattr(_main_mod, "_get_suggestion", lambda w, m: "folder")
        for ch in "ดนสกำพ":
            _send_char(ch)
        assert _send_space() is None
        scheduled.assert_called_once_with(_main_mod._show_overlay, "folder")
        overlay.show.assert_not_called()   # nothing slow inside the tap callback

    def test_show_overlay_places_the_popup_at_the_caret(self, monkeypatch):
        overlay = MagicMock()
        monkeypatch.setattr(_main_mod, "_overlay", overlay)
        monkeypatch.setattr(_main_mod, "_awaiting_confirm", True)
        monkeypatch.setattr(_main_mod, "_suggestion", "folder")
        monkeypatch.setattr(_main_mod, "caret_rect", lambda: (10.0, 20.0, 0.0, 13.0))
        _main_mod._show_overlay("folder")
        args, kwargs = overlay.show.call_args
        assert args[0] == "folder"
        assert kwargs["caret"] == (10.0, 20.0, 0.0, 13.0)

    def test_show_overlay_skips_an_already_answered_suggestion(self, monkeypatch):
        # The user may press Space again (accept) before the run loop gets
        # to the scheduled show — then there is nothing to show.
        overlay = MagicMock()
        monkeypatch.setattr(_main_mod, "_overlay", overlay)
        monkeypatch.setattr(_main_mod, "_awaiting_confirm", False)
        _main_mod._show_overlay("folder")
        overlay.show.assert_not_called()


# ── Menu bar (pure parts) ────────────────────────────────────────────────────

class TestStatusBarMenus:
    def test_running_offers_pause(self):
        import statusbar
        assert statusbar.menu_titles(statusbar.RUNNING) == [
            "Pause", "Swap History…", "My Words…", "Open Log", "Quit"]

    def test_paused_offers_resume(self):
        import statusbar
        assert statusbar.menu_titles(statusbar.PAUSED)[0] == "Resume"

    def test_missing_permission_offers_settings_not_pause(self):
        import statusbar
        titles = statusbar.menu_titles(statusbar.NO_PERMISSION)
        assert titles[0] == "Open Accessibility Settings…"
        assert "Pause" not in titles

    def test_every_state_has_text(self):
        import statusbar
        for s in (statusbar.RUNNING, statusbar.PAUSED, statusbar.NO_PERMISSION):
            assert statusbar.state_text(s).startswith("Retype")


# ── Popup geometry ───────────────────────────────────────────────────────────

class TestPopupOrigin:
    SCREEN = (0.0, 0.0, 1512.0, 982.0)   # Cocoa frame of the primary display

    def test_below_the_caret(self):
        # Measured live in TextEdit: caret (162, 92, 0, 13) → origin (162, 827).
        from caret import popup_origin
        assert popup_origin((162.0, 92.0, 0.0, 13.0), 982.0, self.SCREEN, (440, 44)) \
            == (162.0, 827.0)

    def test_flips_above_near_the_bottom(self):
        from caret import popup_origin
        x, y = popup_origin((100.0, 960.0, 0.0, 13.0), 982.0, self.SCREEN, (440, 44))
        assert y == 982.0 - 960.0 + 6.0   # just above the caret's top edge

    def test_clamped_inside_the_right_edge(self):
        from caret import popup_origin
        x, _ = popup_origin((1500.0, 100.0, 0.0, 13.0), 982.0, self.SCREEN, (440, 44))
        assert x == 1512.0 - 440


# ── Logging ──────────────────────────────────────────────────────────────────

class TestRotatingLog:
    @pytest.fixture
    def fresh_logger(self):
        import logutil
        saved = list(logutil.log.handlers)
        logutil.log.handlers.clear()
        yield logutil
        for h in logutil.log.handlers:
            h.close()
        logutil.log.handlers[:] = saved

    def test_lines_are_timestamped(self, fresh_logger, tmp_path):
        f = tmp_path / "d.log"
        fresh_logger.setup_logging(f)
        fresh_logger.log.info("hello %d", 1)
        line = f.read_text().strip()
        assert line.endswith("INFO retype: hello 1")
        assert line[:4].isdigit()          # starts with the year

    def test_log_rotates_at_the_size_limit(self, fresh_logger, tmp_path, monkeypatch):
        monkeypatch.setattr(fresh_logger, "MAX_BYTES", 200)
        f = tmp_path / "d.log"
        fresh_logger.setup_logging(f)
        for i in range(50):
            fresh_logger.log.info("line %d padded to make it longer", i)
        assert (tmp_path / "d.log.1").exists()
        assert not (tmp_path / "d.log.4").exists()   # BACKUP_COUNT is 3

    def test_setup_is_idempotent(self, fresh_logger, tmp_path):
        fresh_logger.setup_logging(tmp_path / "d.log")
        fresh_logger.setup_logging(tmp_path / "d.log")
        assert len([h for h in fresh_logger.log.handlers
                    if isinstance(h, logging.FileHandler)]) == 1


# ── Data directory ───────────────────────────────────────────────────────────

class TestDataDir:
    def test_env_var_wins(self, monkeypatch, tmp_path):
        import paths
        monkeypatch.setenv(paths.ENV_VAR, str(tmp_path))
        assert paths._data_dir() == tmp_path

    def test_source_run_uses_project_cache(self, monkeypatch):
        import paths
        monkeypatch.delenv(paths.ENV_VAR, raising=False)
        monkeypatch.delattr(sys, "frozen", raising=False)
        assert paths._data_dir() == Path(paths.__file__).resolve().parent / "cache"

    def test_bundle_without_env_uses_application_support(self, monkeypatch):
        import paths
        monkeypatch.delenv(paths.ENV_VAR, raising=False)
        monkeypatch.setattr(sys, "frozen", "macosx_app", raising=False)
        assert paths._data_dir() == (Path.home() / "Library" / "Application Support"
                                     / paths.APP_NAME)


# ── Review follow-ups ────────────────────────────────────────────────────────

class TestReviewFollowUps:
    def test_popup_not_shown_if_focus_moved_to_a_password_field(self, monkeypatch):
        overlay = MagicMock()
        monkeypatch.setattr(_main_mod, "_overlay", overlay)
        monkeypatch.setattr(_main_mod, "_awaiting_confirm", True)
        monkeypatch.setattr(_main_mod, "_suggestion", "folder")
        monkeypatch.setattr(_main_mod, "_in_password_field", lambda: True)
        _main_mod._show_overlay("folder")
        overlay.show.assert_not_called()
        assert _main_mod._awaiting_confirm is False

    def test_release_pid_removes_only_our_own_pid_file(self, monkeypatch, tmp_path):
        import os
        pid_file = tmp_path / "daemon.pid"
        monkeypatch.setattr(_main_mod, "_PID_FILE", pid_file)
        pid_file.write_text("1")                 # someone else's
        _main_mod._release_pid()
        assert pid_file.exists()
        pid_file.write_text(str(os.getpid()))    # ours
        _main_mod._release_pid()
        assert not pid_file.exists()

    def test_quit_runs_cleanup_before_terminating(self, monkeypatch):
        import statusbar
        calls = []
        bar = statusbar.StatusBar.__new__(statusbar.StatusBar)   # no AppKit init
        bar._on_quit = lambda: calls.append("cleanup")
        appkit = sys.modules["AppKit"]
        monkeypatch.setattr(appkit, "NSApp", MagicMock(
            terminate_=lambda _: calls.append("terminate")), raising=False)
        bar.handle("Quit")
        assert calls == ["cleanup", "terminate"]
