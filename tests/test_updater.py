"""Tests for updater.py — UserTracker, file I/O helpers, cache loading."""
import sys
import json
import threading
from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest
import tempfile
import os

sys.path.insert(0, str(Path(__file__).parent.parent))


# ── _read_json / _write_json ───────────────────────────────────────────────────

class TestJsonHelpers:
    def test_write_then_read(self, tmp_path):
        from updater import _read_json, _write_json
        with patch("updater.CACHE", tmp_path):
            f = tmp_path / "test.json"
            _write_json(f, {"key": "val", "num": 42})
            result = _read_json(f)
        assert result == {"key": "val", "num": 42}

    def test_read_missing_returns_empty(self, tmp_path):
        from updater import _read_json
        result = _read_json(tmp_path / "nonexistent.json")
        assert result == {}

    def test_read_corrupt_returns_empty(self, tmp_path):
        from updater import _read_json
        f = tmp_path / "bad.json"
        f.write_text("{ not valid json !!!", encoding="utf-8")
        assert _read_json(f) == {}

    def test_write_creates_cache_dir(self, tmp_path):
        from updater import _write_json
        sub = tmp_path / "newdir"
        with patch("updater.CACHE", sub):
            f = sub / "x.json"
            _write_json(f, {"a": 1})
        assert f.exists()


# ── load_en_internet_cache ────────────────────────────────────────────────────

class TestLoadEnInternetCache:
    def test_returns_frozenset_when_file_exists(self, tmp_path):
        from updater import load_en_internet_cache
        f = tmp_path / "en_internet.txt"
        f.write_text("lol\nomg\nbrb\n", encoding="utf-8")
        with patch("updater.EN_FILE", f):
            result = load_en_internet_cache()
        assert isinstance(result, frozenset)
        assert "lol" in result
        assert "omg" in result

    def test_returns_empty_when_file_missing(self, tmp_path):
        from updater import load_en_internet_cache
        with patch("updater.EN_FILE", tmp_path / "missing.txt"):
            result = load_en_internet_cache()
        assert result == frozenset()

    def test_words_are_lowercased(self, tmp_path):
        from updater import load_en_internet_cache
        f = tmp_path / "en_internet.txt"
        f.write_text("LOL\nOMG\n", encoding="utf-8")
        with patch("updater.EN_FILE", f):
            result = load_en_internet_cache()
        assert "lol" in result
        assert "LOL" not in result

    def test_empty_lines_skipped(self, tmp_path):
        from updater import load_en_internet_cache
        f = tmp_path / "en_internet.txt"
        f.write_text("wp\n\n  \ngg\n", encoding="utf-8")
        with patch("updater.EN_FILE", f):
            result = load_en_internet_cache()
        assert len(result) == 2


# ── UserTracker ───────────────────────────────────────────────────────────────

class TestUserTracker:
    def _make_tracker(self, tmp_path):
        """Create a fresh UserTracker backed by tmp_path."""
        from updater import UserTracker, DISMISS_THRESHOLD
        learn_file = tmp_path / "user_learned.json"
        with patch("updater.LEARN", learn_file), patch("updater.CACHE", tmp_path):
            t = UserTracker()
        return t, learn_file

    def test_initial_exclusions_empty(self, tmp_path):
        t, _ = self._make_tracker(tmp_path)
        assert t.en_exclusions == frozenset()
        assert t.th_exclusions == frozenset()

    def test_record_dismiss_increments_counter(self, tmp_path):
        t, learn_file = self._make_tracker(tmp_path)
        with patch("updater.LEARN", learn_file), patch("updater.CACHE", tmp_path):
            t.record_dismiss("df", "en")
            assert t._data["dismissed_en"]["df"] == 1
            t.record_dismiss("df", "en")
            assert t._data["dismissed_en"]["df"] == 2

    def test_dismiss_threshold_adds_to_exclusion(self, tmp_path):
        from updater import DISMISS_THRESHOLD
        t, learn_file = self._make_tracker(tmp_path)
        with patch("updater.LEARN", learn_file), patch("updater.CACHE", tmp_path):
            for _ in range(DISMISS_THRESHOLD):
                t.record_dismiss("df", "en")
        assert "df" in t.en_exclusions

    def test_dismiss_thai_mode_uses_th_exclusions(self, tmp_path):
        from updater import DISMISS_THRESHOLD
        t, learn_file = self._make_tracker(tmp_path)
        with patch("updater.LEARN", learn_file), patch("updater.CACHE", tmp_path):
            for _ in range(DISMISS_THRESHOLD):
                t.record_dismiss("กด", "th")
        assert "กด" in t.th_exclusions

    def test_record_accept_removes_from_exclusion(self, tmp_path):
        from updater import DISMISS_THRESHOLD
        t, learn_file = self._make_tracker(tmp_path)
        with patch("updater.LEARN", learn_file), patch("updater.CACHE", tmp_path):
            for _ in range(DISMISS_THRESHOLD):
                t.record_dismiss("df", "en")
            assert "df" in t.en_exclusions
            t.record_accept("df", "en")
        assert "df" not in t.en_exclusions

    def test_record_accept_resets_dismiss_counter(self, tmp_path):
        t, learn_file = self._make_tracker(tmp_path)
        with patch("updater.LEARN", learn_file), patch("updater.CACHE", tmp_path):
            t.record_dismiss("df", "en")
            assert t._data["dismissed_en"].get("df") == 1
            t.record_accept("df", "en")
        assert t._data["dismissed_en"].get("df") is None

    def test_no_duplicate_in_exclusion(self, tmp_path):
        from updater import DISMISS_THRESHOLD
        t, learn_file = self._make_tracker(tmp_path)
        with patch("updater.LEARN", learn_file), patch("updater.CACHE", tmp_path):
            for _ in range(DISMISS_THRESHOLD + 3):
                t.record_dismiss("df", "en")
        assert t._data["en_exclusions"].count("df") == 1

    def test_stats_returns_string(self, tmp_path):
        t, _ = self._make_tracker(tmp_path)
        s = t.stats()
        assert isinstance(s, str)
        assert "EN excluded" in s

    def test_data_persisted_to_file(self, tmp_path):
        from updater import DISMISS_THRESHOLD
        t, learn_file = self._make_tracker(tmp_path)
        with patch("updater.LEARN", learn_file), patch("updater.CACHE", tmp_path):
            for _ in range(DISMISS_THRESHOLD):
                t.record_dismiss("df", "en")
        data = json.loads(learn_file.read_text())
        assert "df" in data["en_exclusions"]


# ── run_background_update ────────────────────────────────────────────────────

class TestRunBackgroundUpdate:
    def test_spawns_daemon_thread(self):
        from updater import run_background_update
        with patch("updater._do_update") as mock_update:
            run_background_update()
            import time; time.sleep(0.05)
        mock_update.assert_called_once()

    def test_on_done_runs_after_a_refresh(self):
        # main reloads its import-time slang list through this hook.
        from updater import run_background_update
        done = threading.Event()
        with patch("updater._do_update", return_value=True):
            run_background_update(on_done=done.set)
            assert done.wait(1.0)

    def test_on_done_skipped_when_nothing_refreshed(self):
        from updater import run_background_update
        done = threading.Event()
        with patch("updater._do_update", return_value=False):
            run_background_update(on_done=done.set)
            assert not done.wait(0.1)

    def test_skips_if_recently_updated(self, tmp_path):
        import time
        from updater import _do_update
        meta_file = tmp_path / "meta.json"
        meta_file.write_text(
            json.dumps({"last_update": time.time() - 100}), encoding="utf-8"
        )
        with patch("updater.META", meta_file), \
             patch("updater._update_en_internet") as mock_en:
            assert _do_update(force=False) is False
        mock_en.assert_not_called()

    def test_force_bypasses_interval(self, tmp_path):
        import time
        from updater import _do_update
        meta_file = tmp_path / "meta.json"
        meta_file.write_text(
            json.dumps({"last_update": time.time() - 100}), encoding="utf-8"
        )
        with patch("updater.META", meta_file), \
             patch("updater.CACHE", tmp_path), \
             patch("updater._update_en_internet", return_value=10) as mock_en:
            assert _do_update(force=True) is True
        mock_en.assert_called_once()

    def test_failed_fetch_is_not_reported_as_success(self, tmp_path, caplog):
        # The old updater printed "✓ updated" even when nothing was fetched.
        from updater import _do_update
        meta_file = tmp_path / "meta.json"
        with patch("updater.META", meta_file), \
             patch("updater.CACHE", tmp_path), \
             patch("updater._update_en_internet", return_value=0), \
             caplog.at_level("INFO", logger="retype"):
            _do_update(force=True)
        out = caplog.text
        assert "failed" in out
        assert "✓" not in out
        assert "en_slang_count" not in json.loads(meta_file.read_text())

    def test_no_thai_download_is_attempted(self):
        # PyThaiNLP ships words_th inside the package; there is no downloadable
        # corpus of that name, so the updater must not pretend to fetch one.
        import updater
        assert not hasattr(updater, "_update_thai")


class TestLearnedLogIsPrivate:
    """[learned] log lines must never contain the word — it is user input."""

    def _tracker(self, tmp_path):
        from updater import UserTracker
        with patch("updater.LEARN", tmp_path / "l.json"), patch("updater.CACHE", tmp_path):
            return UserTracker()

    def test_exclusion_log_omits_word(self, tmp_path, caplog):
        from updater import DISMISS_THRESHOLD
        t = self._tracker(tmp_path)
        with patch("updater.LEARN", tmp_path / "l.json"), patch("updater.CACHE", tmp_path), \
             caplog.at_level("INFO", logger="retype"):
            for _ in range(DISMISS_THRESHOLD):
                t.record_dismiss("zqxw", "en")
        out = caplog.text
        assert "[learned]" in out
        assert "zqxw" not in out

    def test_accept_log_omits_word(self, tmp_path, caplog):
        from updater import DISMISS_THRESHOLD
        t = self._tracker(tmp_path)
        with patch("updater.LEARN", tmp_path / "l.json"), patch("updater.CACHE", tmp_path), \
             caplog.at_level("INFO", logger="retype"):
            for _ in range(DISMISS_THRESHOLD):
                t.record_dismiss("zqxw", "en")
            caplog.clear()
            t.record_accept("zqxw", "en")
        out = caplog.text
        assert "[learned]" in out
        assert "zqxw" not in out


class TestUnknownModesDoNotLearn:
    """An accent offer carries main.ACCENT_MODE and must never reach this
    store (v0.6.0 code review). "Anything that is not English is Thai" was
    true while there were two buckets; with three it meant the History
    window's "Never" on an accent row wrote a Latin word into the Thai
    exclusion list, where nothing can ever match it."""

    def _make_tracker(self, tmp_path):
        from updater import UserTracker
        learn_file = tmp_path / "user_learned.json"
        with patch("updater.LEARN", learn_file), patch("updater.CACHE", tmp_path):
            t = UserTracker()
        return t, learn_file

    def test_excluding_an_accent_row_writes_nothing(self, tmp_path):
        t, learn_file = self._make_tracker(tmp_path)
        with patch("updater.LEARN", learn_file), patch("updater.CACHE", tmp_path):
            t.exclude("etre", "accent")
        assert t.th_exclusions == frozenset()
        assert t.en_exclusions == frozenset()
        assert t.de_exclusions == frozenset()

    def test_dismissing_under_an_unknown_mode_records_nothing(self, tmp_path):
        from updater import DISMISS_THRESHOLD
        t, learn_file = self._make_tracker(tmp_path)
        with patch("updater.LEARN", learn_file), patch("updater.CACHE", tmp_path):
            for _ in range(DISMISS_THRESHOLD + 1):
                t.record_dismiss("etre", "accent")
        assert t.th_exclusions == frozenset()
        assert t._data["dismissed_th"] == {}

    def test_both_thai_spellings_still_learn(self, tmp_path):
        from updater import DISMISS_THRESHOLD
        t, learn_file = self._make_tracker(tmp_path)
        with patch("updater.LEARN", learn_file), patch("updater.CACHE", tmp_path):
            for _ in range(DISMISS_THRESHOLD):
                t.record_dismiss("กด", "thai")
            assert "กด" in t.th_exclusions
            t.record_accept("กด", "th")      # the other spelling, same bucket
        assert "กด" not in t.th_exclusions
