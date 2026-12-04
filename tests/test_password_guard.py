"""Tests for the password / secure-context guard (BUG-1).

Terminal emulators (Terminal, iTerm, …) hide sudo/ssh/mysql password prompts
from the Accessibility API, so the daemon must suppress all suggestions while
a terminal is frontmost. These tests cover that detection without ever
creating a real event tap (CGEventTap is never touched here).
"""
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import main


class TestIsBlockedBundle:
    def test_known_terminals_are_blocked(self):
        for bundle in (
            "com.apple.Terminal",
            "com.googlecode.iterm2",
        ):
            assert main._is_blocked_bundle(bundle) is True, bundle

    def test_every_default_bundle_is_blocked(self):
        # The constant is the single source of truth; each entry must match.
        for bundle in main._BLOCKED_BUNDLES:
            assert main._is_blocked_bundle(bundle) is True, bundle

    def test_non_terminal_apps_are_not_blocked(self):
        for bundle in (
            "com.apple.Safari",
            "com.microsoft.VSCode",
            "com.apple.TextEdit",
            "com.tinyspeck.slackmacgap",
        ):
            assert main._is_blocked_bundle(bundle) is False, bundle

    def test_none_and_empty_are_not_blocked(self):
        assert main._is_blocked_bundle(None) is False
        assert main._is_blocked_bundle("") is False


class TestInTerminalApp:
    def test_true_when_frontmost_is_terminal(self):
        with patch.object(main, "_frontmost_bundle_id", return_value="com.apple.Terminal"):
            assert main._in_terminal_app() is True

    def test_false_when_frontmost_is_editor(self):
        with patch.object(main, "_frontmost_bundle_id", return_value="com.microsoft.VSCode"):
            assert main._in_terminal_app() is False

    def test_false_when_frontmost_unknown(self):
        with patch.object(main, "_frontmost_bundle_id", return_value=None):
            assert main._in_terminal_app() is False


class TestInPasswordFieldTimeout:
    """A frontmost app too slow to answer Accessibility counts as secure: the
    daemon stays silent for that key instead of guessing it is safe."""

    def _ax(self, *replies):
        it = iter(replies)
        return patch.object(main, "_AXAttr", side_effect=lambda *a: next(it))

    def test_timeout_on_focused_element_is_secure(self, monkeypatch):
        monkeypatch.setattr(main, "_AX_AVAILABLE", True)
        monkeypatch.setattr(main, "_AX_SYSREF", object(), raising=False)
        with self._ax((main._AX_ERR_CANNOT_COMPLETE, None)):
            assert main._in_password_field() is True

    def test_timeout_on_role_is_secure(self, monkeypatch):
        monkeypatch.setattr(main, "_AX_AVAILABLE", True)
        monkeypatch.setattr(main, "_AX_SYSREF", object(), raising=False)
        with self._ax((0, object()), (main._AX_ERR_CANNOT_COMPLETE, None)):
            assert main._in_password_field() is True

    def test_plain_text_field_is_not_secure(self, monkeypatch):
        monkeypatch.setattr(main, "_AX_AVAILABLE", True)
        monkeypatch.setattr(main, "_AX_SYSREF", object(), raising=False)
        with self._ax((0, object()), (0, "AXTextField")):
            assert main._in_password_field() is False

    def test_secure_text_field_is_secure(self, monkeypatch):
        monkeypatch.setattr(main, "_AX_AVAILABLE", True)
        monkeypatch.setattr(main, "_AX_SYSREF", object(), raising=False)
        with self._ax((0, object()), (0, "AXSecureTextField")):
            assert main._in_password_field() is True
