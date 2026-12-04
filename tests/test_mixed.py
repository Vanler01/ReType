"""Tests for mixed.py — one word typed across two layouts.

Pure module: no PyObjC, no daemon state.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import mixed  # noqa: E402


class TestSplitting:
    def test_runs_are_grouped_by_script(self):
        assert mixed.scripts("veพหion") == [("en", "ve"), ("th", "พห"), ("en", "ion")]

    def test_switch_count(self):
        assert mixed.switches("version") == 0
        assert mixed.switches("vำพหรนื") == 1
        assert mixed.switches("veพหion") == 2


class TestDecoding:
    def test_thai_characters_become_their_keys(self):
        assert "version" in mixed.to_english("vำพหรนื")

    def test_ascii_is_ambiguous_and_both_readings_are_kept(self):
        # "?" is Shift+M on the Thai layout, and also its own key in English.
        readings = mixed.to_english("?ฟแแั")
        assert "Maccy" in readings
        assert "?accy" in readings

    def test_reading_the_whole_run_as_thai(self):
        assert mixed.to_thai("8o") == "คน"
        assert mixed.to_thai("คo") == "คน"          # already half Thai

    def test_unmappable_character_has_no_thai_reading(self):
        assert mixed.to_thai("café") is None

    def test_branching_is_capped(self):
        # Every one of these is ambiguous; the fan-out must stay bounded.
        assert len(mixed.to_english("?" * 12)) <= mixed.MAX_CANDIDATES


class TestBest:
    @pytest.mark.parametrize("run", ["vำพหรนื", "อำพหรนn", "veพหion"])
    def test_version_typed_across_the_switch(self, run):
        # Start, end, middle — the switch can be anywhere.
        assert mixed.best(run).text == "version"

    def test_personal_word_wins_over_nothing(self):
        assert mixed.best("?ฟแแั", personal_latin=frozenset(["maccy"])).text == "Maccy"

    def test_unknown_personal_word_is_not_offered(self):
        assert mixed.best("?ฟแแั") is None

    def test_a_word_boundary_is_not_a_mid_word_switch(self):
        # "hello" is a word, so this is two words glued, not one mistyped.
        assert mixed.best("helloดนสกำพ") is None

    def test_thai_word_split_across_layouts(self):
        # สวัสดี with only the first key typed on the English layout
        assert mixed.best("lวัสดี").text == "สวัสดี"

    def test_nonsense_is_left_alone(self):
        assert mixed.best("xqzไทย") is None

    def test_too_short_is_left_alone(self):
        assert mixed.best("vำ") is None

    def test_single_script_is_not_our_business(self):
        assert mixed.best("ดนสกำพ") is None
        assert mixed.best("folder") is None


class TestScoring:
    def test_longer_matches_score_higher(self):
        # "risk" (4) versus "version" (7), both read across one switch.
        assert mixed.best("rรหา").score < mixed.best("vำพหรนื").score

    def test_a_common_thai_word_scores_above_the_plain_reading(self):
        # เรียน is far above the frequency gate, so it earns the bonus.
        assert mixed.best("gรียน").score > mixed.plain_score("เรียน")

    def test_two_words_stuck_together_are_not_merged(self):
        # Both sides are words in their own right: "art" and "รห" would have
        # to become "artist" for a merge, and that is not what was typed.
        assert mixed.candidates("artรห") == []

    def test_plain_score_is_comparable(self):
        # The daemon compares a mixed reading against a plain one of the same
        # length; a mixed reading of a dictionary word should be in the same
        # range, not wildly above.
        candidate = mixed.best("vำพหรนื")
        assert abs(candidate.score - mixed.plain_score("version")) < 0.6



class TestDigitsAndPunctuation:
    """A digit or symbol beside Thai is usually just that — a price, a list
    number — not a word with one key on the wrong layout."""

    def test_digit_next_to_thai_is_left_alone(self):
        assert mixed.best("8รับ") is None        # would otherwise read as ครับ
        assert mixed.best("100บาท") is None

    def test_symbol_next_to_thai_is_left_alone(self):
        assert mixed.best("-อบคุณ") is None      # would otherwise read as ขอบคุณ

    def test_a_letter_in_the_piece_makes_it_a_word_again(self):
        assert mixed.best("8iับ").text == "ครับ"

    def test_the_users_own_word_still_wins(self):
        # "?ฟแแั" is Maccy typed on the Thai layout; they asked for this one.
        assert mixed.best("?ฟแแั", personal_latin=frozenset(["maccy"])).text == "Maccy"
