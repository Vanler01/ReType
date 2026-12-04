"""Tests for v0.6.5: the rename to Retype, and the Maccy-style menu bar.

Nothing here is about suggestion quality — the whole point of this release is
that behaviour did not change. What is tested is the three things a rename can
break: recognising a daemon that started under the old name, finding data
written under the old name, and the menu-bar item itself.
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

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

import paths  # noqa: E402
import statusbar  # noqa: E402


# ── The data directory survives the rename ───────────────────────────────────

class TestDataDirectory:
    def test_the_new_environment_variable_wins(self, tmp_path, monkeypatch):
        monkeypatch.setenv(paths.ENV_VAR, str(tmp_path / "new"))
        monkeypatch.setenv(paths.OLD_ENV_VAR, str(tmp_path / "old"))
        assert paths._data_dir() == tmp_path / "new"

    def test_a_launchagent_from_before_the_rename_still_works(self, tmp_path, monkeypatch):
        # The old plist is still on disk setting only ENTH_DATA_DIR.
        monkeypatch.delenv(paths.ENV_VAR, raising=False)
        monkeypatch.setenv(paths.OLD_ENV_VAR, str(tmp_path / "old"))
        assert paths._data_dir() == tmp_path / "old"

    def test_application_support_is_moved_across_once(self, tmp_path):
        old = tmp_path / paths.OLD_APP_NAME
        old.mkdir()
        (old / "history.json").write_text("[]", encoding="utf-8")
        new = tmp_path / paths.APP_NAME
        paths._migrate(old, new)
        assert (new / "history.json").read_text(encoding="utf-8") == "[]"
        assert not old.exists()

    def test_existing_data_is_never_overwritten_by_older_data(self, tmp_path):
        old = tmp_path / paths.OLD_APP_NAME
        old.mkdir()
        (old / "history.json").write_text("stale", encoding="utf-8")
        new = tmp_path / paths.APP_NAME
        new.mkdir()
        (new / "history.json").write_text("current", encoding="utf-8")
        paths._migrate(old, new)
        assert (new / "history.json").read_text(encoding="utf-8") == "current"

    def test_a_directory_that_cannot_be_moved_is_not_fatal(self, tmp_path):
        old = tmp_path / paths.OLD_APP_NAME
        old.mkdir()
        with patch.object(paths.shutil, "move", side_effect=OSError("read-only")):
            paths._migrate(old, tmp_path / paths.APP_NAME)   # must not raise


# ── The menu bar ─────────────────────────────────────────────────────────────

class TestMenuBarIcon:
    def test_running_shows_the_symbol_and_no_text(self):
        bar = statusbar.StatusBar.__new__(statusbar.StatusBar)
        bar._item = MagicMock()
        image = object()
        with patch.object(statusbar, "_symbol_image", return_value=image):
            bar._render_button(statusbar.RUNNING)
        button = bar._item.button.return_value
        button.setImage_.assert_called_once_with(image)
        button.setTitle_.assert_called_once_with("")

    def test_paused_dims_the_same_symbol(self):
        bar = statusbar.StatusBar.__new__(statusbar.StatusBar)
        bar._item = MagicMock()
        with patch.object(statusbar, "_symbol_image", return_value=object()):
            bar._render_button(statusbar.PAUSED)
        bar._item.button.return_value.setAppearsDisabled_.assert_called_once_with(True)

    def test_running_is_not_dimmed(self):
        bar = statusbar.StatusBar.__new__(statusbar.StatusBar)
        bar._item = MagicMock()
        with patch.object(statusbar, "_symbol_image", return_value=object()):
            bar._render_button(statusbar.RUNNING)
        bar._item.button.return_value.setAppearsDisabled_.assert_called_once_with(False)

    def test_no_permission_uses_its_own_symbol(self):
        assert statusbar._SYMBOL[statusbar.NO_PERMISSION] != \
            statusbar._SYMBOL[statusbar.RUNNING]

    def test_without_sf_symbols_the_text_badge_comes_back(self):
        bar = statusbar.StatusBar.__new__(statusbar.StatusBar)
        bar._item = MagicMock()
        with patch.object(statusbar, "_symbol_image", return_value=None):
            bar._render_button(statusbar.RUNNING)
        button = bar._item.button.return_value
        button.setTitle_.assert_called_once_with(statusbar._TITLE[statusbar.RUNNING])
        button.setImage_.assert_called_once_with(None)

    def test_a_mock_is_not_mistaken_for_an_image(self):
        """A MagicMock grows any attribute it is asked for, so a `hasattr`
        probe would accept one. Under mocked AppKit this must still be None,
        or a test would be exercising a path production never takes."""
        assert statusbar._symbol_image("keyboard") is None

    def test_a_broken_appkit_never_takes_the_menu_bar_down(self):
        broken = MagicMock()
        broken.NSImage.imageWithSystemSymbolName_accessibilityDescription_.side_effect \
            = RuntimeError("no such selector")
        with patch.dict(sys.modules, {"AppKit": broken}):
            assert statusbar._symbol_image("keyboard") is None

    @pytest.mark.parametrize("state", [statusbar.RUNNING, statusbar.PAUSED,
                                       statusbar.NO_PERMISSION])
    def test_every_state_names_the_app(self, state):
        assert statusbar.state_text(state).startswith("Retype:")
