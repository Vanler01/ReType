"""Tests for settings.py — Settings persistence and defaults."""
import sys
import json
from pathlib import Path
from unittest.mock import patch
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))


class TestSettingsDefaults:
    def _make_settings(self, tmp_path):
        cache = tmp_path / "cache"
        settings_file = cache / "settings.json"
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file):
            from settings import Settings
            return Settings(), settings_file

    def test_defaults_when_no_file(self, tmp_path):
        s, _ = self._make_settings(tmp_path)
        assert s.configured is False
        assert s.accept_key == "space"
        assert s.dismiss_bs is False

    def test_loads_from_file(self, tmp_path):
        cache = tmp_path / "cache"
        cache.mkdir()
        settings_file = cache / "settings.json"
        settings_file.write_text(
            json.dumps({"accept_key": "enter", "dismiss_bs": True, "configured": True}),
            encoding="utf-8",
        )
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file):
            from settings import Settings
            s = Settings()
        assert s.accept_key == "enter"
        assert s.dismiss_bs is True
        assert s.configured is True

    def test_corrupt_file_falls_back_to_defaults(self, tmp_path):
        cache = tmp_path / "cache"
        cache.mkdir()
        settings_file = cache / "settings.json"
        settings_file.write_text("{{not valid json", encoding="utf-8")
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file):
            from settings import Settings
            s = Settings()
        assert s.accept_key == "space"
        assert s.configured is False

    def test_partial_file_merges_with_defaults(self, tmp_path):
        cache = tmp_path / "cache"
        cache.mkdir()
        settings_file = cache / "settings.json"
        settings_file.write_text(
            json.dumps({"accept_key": "enter"}), encoding="utf-8"
        )
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file):
            from settings import Settings
            s = Settings()
        assert s.accept_key == "enter"
        assert s.dismiss_bs is False  # still default


class TestSettingsSave:
    def test_save_persists_to_file(self, tmp_path):
        cache = tmp_path / "cache"
        settings_file = cache / "settings.json"
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file):
            from settings import Settings
            s = Settings()
            s._d["accept_key"] = "enter"
            s.save()
        data = json.loads(settings_file.read_text())
        assert data["accept_key"] == "enter"

    def test_save_creates_cache_dir(self, tmp_path):
        cache = tmp_path / "newcache"
        settings_file = cache / "settings.json"
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file):
            from settings import Settings
            s = Settings()
            s.save()
        assert settings_file.exists()


class TestApplyDefaultsNoninteractive:
    def test_sets_configured_true_and_saves(self, tmp_path):
        cache = tmp_path / "cache"
        settings_file = cache / "settings.json"
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file):
            from settings import Settings
            s = Settings()
            assert s.configured is False
            s.apply_defaults_noninteractive()
        assert s.configured is True
        data = json.loads(settings_file.read_text())
        assert data["configured"] is True


class TestAutoStartProperty:
    """auto_start property — was untested before BUG-4."""

    def test_default_is_true_when_no_file(self, tmp_path):
        cache = tmp_path / "cache"
        settings_file = cache / "settings.json"
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file):
            from settings import Settings
            s = Settings()
        assert s.auto_start is True

    def test_reads_false_from_file(self, tmp_path):
        cache = tmp_path / "cache"
        cache.mkdir()
        settings_file = cache / "settings.json"
        settings_file.write_text(json.dumps({"auto_start": False}), encoding="utf-8")
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file):
            from settings import Settings
            s = Settings()
        assert s.auto_start is False

    def test_reads_true_from_file(self, tmp_path):
        cache = tmp_path / "cache"
        cache.mkdir()
        settings_file = cache / "settings.json"
        settings_file.write_text(json.dumps({"auto_start": True}), encoding="utf-8")
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file):
            from settings import Settings
            s = Settings()
        assert s.auto_start is True

    def test_partial_file_falls_back_to_default(self, tmp_path):
        cache = tmp_path / "cache"
        cache.mkdir()
        settings_file = cache / "settings.json"
        settings_file.write_text(json.dumps({"accept_key": "enter"}), encoding="utf-8")
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file):
            from settings import Settings
            s = Settings()
        assert s.auto_start is True  # key absent → default

    def test_corrupt_file_falls_back_to_default(self, tmp_path):
        cache = tmp_path / "cache"
        cache.mkdir()
        settings_file = cache / "settings.json"
        settings_file.write_text("{not valid", encoding="utf-8")
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file):
            from settings import Settings
            s = Settings()
        assert s.auto_start is True


class TestSetAutoStart:
    """set_auto_start() — launchctl load/unload + persistence (BUG-4).

    subprocess and _PLIST are mocked so no real LaunchAgent is touched.
    """

    def test_no_plist_is_noop(self, tmp_path):
        cache = tmp_path / "cache"
        settings_file = cache / "settings.json"
        missing_plist = tmp_path / "absent.plist"
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file), \
             patch("settings._PLIST", missing_plist), \
             patch("settings.subprocess") as sp:
            from settings import Settings
            s = Settings()
            assert s.auto_start is True
            s.set_auto_start(False)
        sp.run.assert_not_called()           # launchctl never invoked
        assert s.auto_start is True           # value unchanged
        assert not settings_file.exists()     # save() not called

    def test_enable_loads_launchagent_and_persists(self, tmp_path):
        cache = tmp_path / "cache"
        settings_file = cache / "settings.json"
        plist = tmp_path / "agent.plist"
        plist.write_text("x")
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file), \
             patch("settings._PLIST", plist), \
             patch("settings.subprocess") as sp:
            from settings import Settings, _LABEL
            s = Settings()
            s.set_auto_start(True)
        # `enable` must clear the override a previous disable wrote, or the
        # agent stays off at the next login despite `load -w`.
        import os
        calls = [c.args[0] for c in sp.run.call_args_list]
        assert calls == [
            ["launchctl", "enable", f"gui/{os.getuid()}/{_LABEL}"],
            ["launchctl", "load", "-w", str(plist)],
        ]
        assert s.auto_start is True
        assert json.loads(settings_file.read_text())["auto_start"] is True

    def test_disable_unloads_launchagent_and_persists(self, tmp_path):
        # A plain `unload` is undone at the next login because the plist stays
        # in LaunchAgents; disabling must write launchd's persistent override.
        import os
        cache = tmp_path / "cache"
        settings_file = cache / "settings.json"
        plist = tmp_path / "agent.plist"
        plist.write_text("x")
        with patch("settings._CACHE", cache), patch("settings._FILE", settings_file), \
             patch("settings._PLIST", plist), \
             patch("settings.subprocess") as sp:
            from settings import Settings, _LABEL
            s = Settings()
            s.set_auto_start(False)
        calls = [c.args[0] for c in sp.run.call_args_list]
        assert ["launchctl", "unload", "-w", str(plist)] in calls
        assert ["launchctl", "disable", f"gui/{os.getuid()}/{_LABEL}"] in calls
        assert ["launchctl", "unload", str(plist)] not in calls   # the non-persistent form
        assert s.auto_start is False
        assert json.loads(settings_file.read_text())["auto_start"] is False
