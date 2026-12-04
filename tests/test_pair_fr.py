"""Tests for pairs.en_fr — French AZERTY↔English QWERTY (v0.7.1), the same
shape as tests/test_pair_de.py. The key tables come from the installed
layouts (tests/test_keyboard_map.py checks them); this file checks the policy.
tools/bench_fp.py --all measures it against the real French dictionary.

AZERTY against US: a↔q, z↔w, the m key sits where US has ";", and the
unshifted number row types é è ç à (2, 7, 9, 0).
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
FR = "com.apple.keylayout.French"
FR_PC = "com.apple.keylayout.French-PC"


@pytest.fixture(autouse=True)
def _isolated_pair_state(monkeypatch):
    """Fake spell/tracker/personal through monkeypatch only — see the note in
    tests/test_pair_de.py on what a leaked reassignment does."""
    monkeypatch.setattr(pairs, "tracker", MagicMock(fr_exclusions=frozenset()))
    monkeypatch.setattr(pairs, "spell", FakeSpeller(known={
        "avec", "comme", "déjà", "qui", "ça", "mais", "été", "tête"}))
    monkeypatch.setattr(pairs, "personal",
                        MagicMock(latin_words=frozenset(), thai_words=frozenset(),
                                  lookup=lambda word, mode: None))


class TestRegistered:
    def test_both_french_layouts_belong_to_en_fr(self):
        assert pairs.pair_for_source(FR) is pairs.EN_FR
        assert pairs.pair_for_source(FR_PC) is pairs.EN_FR

    def test_off_unless_turned_on_or_installed(self):
        assert pairs.EN_FR.default_on is False


class TestMeantFrench:
    """US active; typed with AZERTY muscle memory."""

    def test_a_q_swap(self):
        assert pairs.en_fr.suggest("qvec", US) == "avec"

    def test_the_m_key(self):
        assert pairs.en_fr.suggest("co;;e", US) == "comme"

    def test_accents_from_the_number_row(self):
        assert pairs.en_fr.suggest("d2j0", US) == "déjà"
        assert pairs.en_fr.suggest("2t2", US) == "été"

    def test_short_everyday_words_are_allowed(self):
        assert pairs.en_fr.suggest("aui", US) == "qui"
        assert pairs.en_fr.suggest("9q", US) == "ça"

    def test_short_word_off_the_allow_list_is_not_offered(self, monkeypatch):
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known={"au"}))
        assert pairs.en_fr.suggest("qu", US) is None

    def test_a_number_is_never_a_french_word(self, monkeypatch):
        # "0" types "à" on AZERTY; a number typed on US must not become one.
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known={"à", "àà"}))
        assert pairs.en_fr.suggest("0", US) is None
        assert pairs.en_fr.suggest("2020", US) is None

    def test_a_real_english_word_is_left_alone(self):
        assert pairs.en_fr.suggest("quiz", US) is None
        assert pairs.en_fr.suggest("aqua", US) is None

    def test_swap_the_dictionary_does_not_know_offers_nothing(self):
        assert pairs.en_fr.suggest("qxqx", US) is None

    def test_learned_exclusion_blocks_it(self, monkeypatch):
        monkeypatch.setattr(pairs, "tracker", MagicMock(fr_exclusions=frozenset({"qvec"})))
        assert pairs.en_fr.suggest("qvec", US) is None

    def test_personal_word_is_left_alone(self, monkeypatch):
        monkeypatch.setattr(pairs, "personal",
                            MagicMock(latin_words=frozenset({"qvec"}), thai_words=frozenset(),
                                      lookup=lambda word, mode: None))
        assert pairs.en_fr.suggest("qvec", US) is None


class TestMeantEnglish:
    """AZERTY active; typed with US muscle memory."""

    def test_z_w_swap(self):
        assert pairs.en_fr.suggest("zhqt", FR) == "what"

    def test_q_a_swap(self):
        assert pairs.en_fr.suggest("qnd", FR) == "and"

    def test_french_pc_is_read_through_its_own_table(self):
        assert pairs.en_fr.suggest("zhqt", FR_PC) == "what"

    def test_a_real_french_word_is_left_alone(self):
        assert pairs.en_fr.suggest("avec", FR) is None

    def test_a_real_english_word_is_left_alone(self):
        assert pairs.en_fr.suggest("was", FR) is None

    def test_learned_exclusion_blocks_it(self, monkeypatch):
        monkeypatch.setattr(pairs, "tracker", MagicMock(fr_exclusions=frozenset({"zhqt"})))
        assert pairs.en_fr.suggest("zhqt", FR) is None


class TestEdgeCases:
    def test_empty_and_single(self):
        assert pairs.en_fr.suggest("", US) is None
        assert pairs.en_fr.suggest("", FR) is None
        assert pairs.en_fr.suggest("q", US) is None

    def test_very_long_word_does_not_raise(self):
        assert pairs.en_fr.suggest("q" * 200, US) is None
