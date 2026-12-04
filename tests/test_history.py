"""Tests for the swap history store: recording, cap, search, persistence."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from history import (  # noqa: E402
    ACCEPTED, DISMISSED, History, filter_entries, row_text, trim,
)


def _entry(typed="ดนสกำพ", suggested="folder", action=ACCEPTED, ts=1758300000):
    return {"ts": ts, "typed": typed, "suggested": suggested,
            "mode": "thai", "action": action}


class TestPureHelpers:
    def test_trim_keeps_the_newest(self):
        entries = [_entry(typed=str(i)) for i in range(10)]
        assert [e["typed"] for e in trim(entries, 3)] == ["0", "1", "2"]

    def test_filter_matches_either_side(self):
        entries = [_entry(), _entry(typed="8o", suggested="คน")]
        assert len(filter_entries(entries, "folder")) == 1
        assert len(filter_entries(entries, "คน")) == 1
        assert len(filter_entries(entries, "")) == 2
        assert filter_entries(entries, "zzz") == []

    def test_filter_ignores_case_and_spaces(self):
        assert len(filter_entries([_entry(suggested="Folder")], "  FOLD ".strip())) == 1

    def test_row_text_shows_direction_and_outcome(self):
        left, when = row_text(_entry())
        assert left == "ดนสกำพ  →  folder"
        assert ":" in when
        left_dismissed, _ = row_text(_entry(action=DISMISSED))
        assert "✕" in left_dismissed


class TestRecording:
    def test_record_puts_the_newest_first(self, tmp_path):
        h = History(tmp_path / "history.json")
        h.record("ดนสกำพ", "folder", "thai", ACCEPTED)
        h.record("8o", "คน", "en", ACCEPTED)
        assert [e["typed"] for e in h.entries] == ["8o", "ดนสกำพ"]
        assert h.entries[0]["ts"] >= 1758300000

    def test_dismissals_are_kept_too(self, tmp_path):
        h = History(tmp_path / "history.json")
        h.record("vs", "อห", "en", DISMISSED)
        assert h.entries[0]["action"] == DISMISSED

    def test_empty_words_are_ignored(self, tmp_path):
        h = History(tmp_path / "history.json")
        h.record("", "folder", "thai", ACCEPTED)
        h.record("ดนสกำพ", "", "thai", ACCEPTED)
        assert h.entries == []

    def test_cap_drops_the_oldest(self, tmp_path):
        h = History(tmp_path / "history.json", limit=5)
        for i in range(12):
            h.record("w%d" % i, "s%d" % i, "en", ACCEPTED)
        assert len(h.entries) == 5
        assert h.entries[0]["typed"] == "w11"

    def test_recording_does_not_touch_the_disk(self, tmp_path):
        # The tap callback records; only flush() may write.
        path = tmp_path / "history.json"
        h = History(path)
        h.record("ดนสกำพ", "folder", "thai", ACCEPTED)
        assert not path.exists()
        assert h.flush() is True
        assert path.exists()

    def test_flush_is_a_no_op_when_nothing_changed(self, tmp_path):
        h = History(tmp_path / "history.json")
        h.record("ดนสกำพ", "folder", "thai", ACCEPTED)
        h.flush()
        assert h.flush() is False


class TestPersistence:
    def test_survives_a_restart(self, tmp_path):
        path = tmp_path / "history.json"
        h = History(path)
        h.record("ดนสกำพ", "folder", "thai", ACCEPTED)
        h.flush()
        assert History(path).entries[0]["suggested"] == "folder"

    def test_file_is_private(self, tmp_path):
        path = tmp_path / "history.json"
        h = History(path)
        h.record("ดนสกำพ", "folder", "thai", ACCEPTED)
        h.flush()
        assert oct(path.stat().st_mode)[-3:] == "600"
        assert json.loads(path.read_text())["version"] == 1

    def test_clear_empties_the_file(self, tmp_path):
        path = tmp_path / "history.json"
        h = History(path)
        h.record("ดนสกำพ", "folder", "thai", ACCEPTED)
        h.flush()
        h.clear()
        assert h.entries == []
        assert json.loads(path.read_text())["entries"] == []

    def test_damaged_file_starts_empty(self, tmp_path):
        path = tmp_path / "history.json"
        path.write_text("{oops", encoding="utf-8")
        assert History(path).entries == []

    def test_old_file_is_capped_on_load(self, tmp_path):
        path = tmp_path / "history.json"
        path.write_text(json.dumps({"version": 1,
                                    "entries": [_entry(typed=str(i)) for i in range(50)]}),
                        encoding="utf-8")
        assert len(History(path, limit=10).entries) == 10


class TestLogIsPrivate:
    def test_clear_logs_no_word(self, tmp_path, caplog):
        h = History(tmp_path / "history.json")
        h.record("zqxw", "ผสกา", "en", ACCEPTED)
        with caplog.at_level("INFO", logger="en-th"):
            h.flush()
            h.clear()
        assert "zqxw" not in caplog.text
        assert "ผสกา" not in caplog.text

    def test_write_failure_is_survivable(self, tmp_path, caplog, monkeypatch):
        h = History(tmp_path / "history.json")
        h.record("ดนสกำพ", "folder", "thai", ACCEPTED)
        import history as history_mod
        monkeypatch.setattr(history_mod, "write_json",
                            lambda *a, **k: (_ for _ in ()).throw(OSError("full")))
        with caplog.at_level("WARNING", logger="en-th"):
            assert h.flush() is False
        assert "history" in caplog.text
        assert "ดนสกำพ" not in caplog.text


class TestTimestamps:
    def test_recorded_time_is_now(self, tmp_path):
        h = History(tmp_path / "history.json")
        before = int(time.time())
        h.record("ดนสกำพ", "folder", "thai", ACCEPTED)
        assert before <= h.entries[0]["ts"] <= int(time.time())
