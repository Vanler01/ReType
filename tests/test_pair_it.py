"""Tests for pairs.en_it — Italian↔English QWERTY (v0.7.1), the same shape as
tests/test_pair_de.py. One pair, two very different layouts:

- "Italian" (QZERTY): w↔z, the m key where US has ";", è à é on the number
  row (6, 9, 0), ì ò ù on "[", "/", "'";
- "Italian-Pro": letters exactly as US; è é ò ç à ù ì on the punctuation keys.

On US the muscle memory is read through whichever of the two the user last
switched away from (`preferred_source`).
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from typebench import FakeSpeller

import pairs

US = "com.apple.keylayout.US"
IT = "com.apple.keylayout.Italian"
IT_PRO = "com.apple.keylayout.Italian-Pro"


@pytest.fixture(autouse=True)
def _isolated_pair_state(monkeypatch):
    monkeypatch.setattr(pairs, "tracker", MagicMock(it_exclusions=frozenset()))
    monkeypatch.setattr(pairs, "spell", FakeSpeller(known={
        "pizza", "grazie", "mangiare", "perché", "città", "più", "zero"}))
    monkeypatch.setattr(pairs, "personal",
                        MagicMock(latin_words=frozenset(), thai_words=frozenset(),
                                  lookup=lambda word, mode: None))


class TestRegistered:
    def test_both_italian_layouts_belong_to_en_it(self):
        assert pairs.pair_for_source(IT) is pairs.EN_IT
        assert pairs.pair_for_source(IT_PRO) is pairs.EN_IT


class TestMeantItalianQzerty:
    """US active, last foreign layout "Italian" (QZERTY)."""

    def test_w_z_swap(self):
        assert pairs.en_it.suggest("piwwa", US, IT) == "pizza"
        assert pairs.en_it.suggest("grawie", US, IT) == "grazie"

    def test_the_m_key(self):
        assert pairs.en_it.suggest(";angiare", US, IT) == "mangiare"

    def test_accent_keys_of_the_other_layout_do_nothing(self):
        # "{" is é only on Italian-Pro.
        assert pairs.en_it.suggest("perch{", US, IT) is None


class TestMeantItalianPro:
    """US active, last foreign layout "Italian-Pro"."""

    def test_accents_on_punctuation_keys(self):
        assert pairs.en_it.suggest("perch{", US, IT_PRO) == "perché"
        assert pairs.en_it.suggest("citt'", US, IT_PRO) == "città"

    def test_short_everyday_word_is_allowed(self):
        assert pairs.en_it.suggest("pi\\", US, IT_PRO) == "più"

    def test_letters_are_not_swapped(self):
        assert pairs.en_it.suggest("piwwa", US, IT_PRO) is None


class TestNoPreference:
    def test_first_layout_is_used_without_history(self):
        assert pairs.en_it.suggest("piwwa", US) == "pizza"


class TestMeantEnglish:
    def test_qzerty_active_recovers_an_english_word(self, monkeypatch):
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known=set()))
        assert pairs.en_it.suggest("wero", IT) == "zero"

    def test_a_real_italian_word_is_left_alone(self):
        assert pairs.en_it.suggest("pizza", IT) is None
        assert pairs.en_it.suggest("città", IT_PRO) is None

    def test_learned_exclusion_blocks_it(self, monkeypatch):
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known=set()))
        monkeypatch.setattr(pairs, "tracker", MagicMock(it_exclusions=frozenset({"wero"})))
        assert pairs.en_it.suggest("wero", IT) is None


class TestEnglishOnUsIsLeftAlone:
    def test_real_english_words(self):
        assert pairs.en_it.suggest("wow", US, IT) is None
        assert pairs.en_it.suggest("zoo", US, IT) is None
