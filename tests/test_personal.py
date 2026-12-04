"""Tests for the personal dictionary: twins, conflicts, lookup, persistence.

Pure modules — no PyObjC mocking needed.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from personal import (  # noqa: E402
    LATIN, THAI, PersonalDict, check_twins, detect_lang, twins_for,
)


class TestDetectLang:
    @pytest.mark.parametrize("word", ["หมาล่า", "ขนม", "ไก่ๆ", "ฯลฯ"])
    def test_thai_script(self, word):
        assert detect_lang(word) == THAI

    @pytest.mark.parametrize("word", ["Maccy", "zed", "café", "B2B"])
    def test_latin_script(self, word):
        assert detect_lang(word) == LATIN


class TestTwins:
    def test_the_example_from_the_brief(self):
        # "Maccy" typed while the Thai layout is on: M is Shift+M → "?"
        assert twins_for("Maccy", LATIN)[0] == "?ฟแแั"

    def test_thai_loanword_not_in_any_corpus(self):
        # หมาล่า (from Chinese) typed on the English layout
        assert twins_for("หมาล่า", THAI) == ["s,k]jk"]

    def test_case_variants_are_all_mapped(self):
        twins = twins_for("Maccy", LATIN)
        assert twins == ["?ฟแแั", "ทฟแแั", "?ฤฉฉํ"]   # as typed, lower, UPPER

    def test_word_with_a_key_the_other_layout_lacks(self):
        # é is on no Kedmanee key, so there is no twin to match
        assert twins_for("café", LATIN) == []


class TestCheckTwins:
    def test_everyday_thai_twin_blocks(self):
        # "it" types as ระ, a common Thai word (TNC ≈ 4800)
        blocking, _ = check_twins(twins_for("it", LATIN), LATIN)
        assert "ระ" in blocking

    def test_less_common_thai_twin_only_warns(self):
        # "so" types as หน — a real word, but below the frequency gate
        blocking, warning = check_twins(twins_for("so", LATIN), LATIN)
        assert blocking == []
        assert "หน" in warning

    def test_invented_word_is_clean(self):
        assert check_twins(twins_for("Maccy", LATIN), LATIN) == ([], [])

    def test_thai_word_whose_twin_is_english(self):
        # The mirror case: a Thai word whose English-layout shape spells a real
        # English word would hijack that word, so it blocks too.
        blocking, _ = check_twins(["cat"], THAI)
        assert blocking == ["cat"]


class TestAddAndLookup:
    def _dict(self, tmp_path):
        return PersonalDict(tmp_path / "personal_dict.json")

    def test_add_then_suggest_from_the_twin(self, tmp_path):
        d = self._dict(tmp_path)
        assert d.add("Maccy").added is True
        # the user typed the Thai-layout shape; mode "thai" means those keys
        assert d.lookup("?ฟแแั", "thai") == "Maccy"
        assert d.lookup("ทฟแแั", "thai") == "Maccy"

    def test_thai_word_is_offered_from_english_keys(self, tmp_path):
        d = self._dict(tmp_path)
        d.add("หมาล่า")
        assert d.lookup("s,k]jk", "en") == "หมาล่า"

    def test_lookup_only_answers_the_other_direction(self, tmp_path):
        d = self._dict(tmp_path)
        d.add("Maccy")
        assert d.lookup("?ฟแแั", "en") is None

    def test_everyday_twin_needs_force(self, tmp_path):
        d = self._dict(tmp_path)
        result = d.add("it")
        assert result.added is False
        assert result.conflicts == ["ระ"]
        assert d.words() == []
        forced = d.add("it", force=True)
        assert forced.added is True
        assert d.lookup("ระ", "thai") == "it"

    def test_warned_word_is_still_added(self, tmp_path):
        d = self._dict(tmp_path)
        result = d.add("so")
        assert result.added is True
        assert "หน" in result.warnings

    def test_rejects_short_duplicate_and_unmappable(self, tmp_path):
        d = self._dict(tmp_path)
        assert d.add("a").added is False
        assert d.add("café").reason == "cannot be typed on the other layout"
        d.add("Maccy")
        assert d.add("Maccy").reason == "already added"

    def test_remove(self, tmp_path):
        d = self._dict(tmp_path)
        d.add("Maccy")
        assert d.remove("Maccy") is True
        assert d.lookup("?ฟแแั", "thai") is None
        assert d.remove("Maccy") is False


class TestPersistence:
    def test_survives_a_restart(self, tmp_path):
        path = tmp_path / "personal_dict.json"
        PersonalDict(path).add("Maccy")
        assert PersonalDict(path).lookup("?ฟแแั", "thai") == "Maccy"

    def test_file_is_private_and_atomic(self, tmp_path):
        path = tmp_path / "personal_dict.json"
        PersonalDict(path).add("Maccy")
        assert oct(path.stat().st_mode)[-3:] == "600"
        assert list(tmp_path.glob("*.tmp")) == []          # no leftovers
        assert json.loads(path.read_text())["version"] == 1

    def test_damaged_file_does_not_stop_the_daemon(self, tmp_path):
        path = tmp_path / "personal_dict.json"
        path.write_text("{ not json", encoding="utf-8")
        d = PersonalDict(path)
        assert d.words() == []
        assert d.add("Maccy").added is True

    def test_reload_picks_up_another_process(self, tmp_path):
        path = tmp_path / "personal_dict.json"
        daemon_side = PersonalDict(path)
        cli_side = PersonalDict(path)
        cli_side.add("Maccy")
        assert daemon_side.lookup("?ฟแแั", "thai") is None   # not seen yet
        assert daemon_side.reload_if_changed() is True
        assert daemon_side.lookup("?ฟแแั", "thai") == "Maccy"
        assert daemon_side.reload_if_changed() is False      # nothing new


class TestLogIsPrivate:
    """Adding a word must never put the word in the log."""

    def test_add_and_remove_log_no_word(self, tmp_path, caplog):
        d = PersonalDict(tmp_path / "personal_dict.json")
        with caplog.at_level("INFO", logger="retype"):
            d.add("Maccy")
            d.remove("Maccy")
        assert "personal dictionary" in caplog.text
        assert "Maccy" not in caplog.text
        assert "?ฟแแั" not in caplog.text


class TestDuplicates:
    def test_another_spelling_of_the_same_word_is_refused(self, tmp_path):
        # Case variants share their twins, so the second entry could never be
        # reached by lookup (code review, v0.4.0).
        d = PersonalDict(tmp_path / "personal_dict.json")
        assert d.add("Maccy").added is True
        assert d.add("MACCY").reason == "already added"
        assert d.add("maccy").reason == "already added"
        assert d.words() == ["Maccy"]
