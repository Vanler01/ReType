"""Tests for pairs.en_de — the German QWERTZ↔English QWERTY policy (v0.7,
plan §2.6/§2.9). Uses typebench.FakeSpeller so this suite never depends on
this machine's own German dictionary (tools/bench_fp.py --all is what
measures against the real one, and is where the recall/false-positive
numbers this policy was tuned against actually live).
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
DE = "com.apple.keylayout.German"


@pytest.fixture(autouse=True)
def _isolated_pair_state(monkeypatch):
    """en_de.suggest reads pairs.spell/pairs.tracker directly (like en_th
    does — v0.7's own note in pairs.py), so both must be faked, never this
    machine's real ones. Every test below must go through `monkeypatch` to
    change these further (never plain `pairs.spell = ...`) — a raw
    reassignment isn't undone at teardown and leaks into whichever test file
    pytest happens to run next (caught in-session: a leaked `pairs.tracker`
    MagicMock without `th_exclusions` set made an unrelated en-th test in
    tests/test_v040.py fail, since `word in a_magicmock_attribute` is always
    truthy)."""
    monkeypatch.setattr(pairs, "tracker",
                        MagicMock(de_exclusions=frozenset()))
    monkeypatch.setattr(pairs, "spell", FakeSpeller(known={"zeit", "schon"}))


class TestSwappedMustDiffer:
    def test_no_swappable_char_offers_nothing(self):
        # "haus" has no y/z/umlaut/ß — nothing this pair can add.
        assert pairs.en_de.suggest("haus", DE) is None
        assert pairs.en_de.suggest("haus", US) is None


class TestEdgeCases:
    def test_empty_string(self):
        assert pairs.en_de.suggest("", DE) is None
        assert pairs.en_de.suggest("", US) is None

    def test_single_character(self):
        assert pairs.en_de.suggest("y", US) is None
        assert pairs.en_de.suggest("z", DE) is None

    def test_very_long_word_does_not_raise(self):
        long_word = "y" * 200
        assert pairs.en_de.suggest(long_word, US) is None


class TestMinLength:
    def test_short_word_below_floor_is_not_offered(self):
        # "yz" swaps to "zy" (2 chars) — not on the short allow-list.
        assert pairs.en_de.suggest("yz", US) is None

    def test_allow_list_recovers_common_short_words(self, monkeypatch):
        monkeypatch.setattr(pairs, "spell",
                            FakeSpeller(known={"zu", "zum", "zur", "für"}))
        assert pairs.en_de.suggest("yu", US) == "zu"
        assert pairs.en_de.suggest("yum", US) == "zum"
        assert pairs.en_de.suggest("yur", US) == "zur"
        assert pairs.en_de.suggest("f[r", US) == "für"


class TestMeantGerman:
    """US active; typed with QWERTZ muscle memory."""

    def test_recovers_a_known_german_word(self, monkeypatch):
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known={"zeit"}))
        assert pairs.en_de.suggest("yeit", US) == "zeit"

    def test_capitalised_noun_offers_the_capitalised_spelling(self, monkeypatch):
        # German nouns are capitalised; the swap of the typed case may not be
        # the actual dictionary entry, and the suggestion must be the one
        # that is (2026-09-21 fix — it used to echo the swap verbatim).
        # A case-sensitive fake: real NSSpellChecker knows "Mädchen" but not
        # the lowercase "mädchen" a bare swap of "m'dchen" would produce.
        monkeypatch.setattr(pairs, "spell", _CaseSensitiveSpeller({"Mädchen"}))
        assert pairs.en_de.suggest("m'dchen", US) == "Mädchen"

    def test_a_word_real_in_english_is_left_alone(self):
        # An English word containing y/z, typed on the US layout meaning
        # exactly this, must never be swapped — the dictionary check comes
        # before the swap is even attempted, so the (empty) FakeSpeller is
        # never consulted for these.
        assert pairs.en_de.suggest("holiday", US) is None
        assert pairs.en_de.suggest("crazy", US) is None

    def test_swap_not_recognised_by_spellchecker_offers_nothing(self, monkeypatch):
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known=set()))
        assert pairs.en_de.suggest("yzork", US) is None

    def test_learned_exclusion_blocks_it(self, monkeypatch):
        # tracker learns the TYPED word ("yeit"), not the suggestion
        # ("zeit") — main._accept/_dismiss pass _trigger_word_orig, which is
        # what the person actually typed (code review, 2026-09-21: this test
        # itself originally asserted the wrong key, matching a real bug that
        # was in pairs.py's own guard at the time).
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known={"zeit"}))
        monkeypatch.setattr(pairs, "tracker",
                            MagicMock(de_exclusions=frozenset({"yeit"})))
        assert pairs.en_de.suggest("yeit", US) is None


class TestMeantEnglish:
    """German active; typed with US-layout muscle memory."""

    def test_recovers_a_known_english_word(self):
        assert pairs.en_de.suggest("zes", DE) == "yes"

    def test_already_a_real_german_word_is_left_alone(self, monkeypatch):
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known={"zeit"}))
        assert pairs.en_de.suggest("zeit", DE) is None

    def test_already_a_real_english_word_is_left_alone(self):
        # The mirror of _meant_german's own first guard, and it was missing:
        # the German layout does not stop anyone typing English on it, so a
        # word already on screen must not lose to a swap of itself just
        # because both happen to be words. Measured over this repo's own
        # prose, 2026-09-21: "zed" was offered "yed", "plz" was offered
        # "ply".
        assert pairs.en_de.suggest("zed", DE) is None
        assert pairs.en_de.suggest("lazy", DE) is None

    def test_a_known_abbreviation_is_left_alone(self):
        assert pairs.en_de.suggest("plz", DE) is None

    def test_swap_not_a_real_english_word_offers_nothing(self):
        assert pairs.en_de.suggest("zqx", DE) is None

    def test_learned_exclusion_blocks_it(self, monkeypatch):
        # tracker learns the TYPED word ("zes"), not the suggestion ("yes").
        monkeypatch.setattr(pairs, "tracker",
                            MagicMock(de_exclusions=frozenset({"zes"})))
        assert pairs.en_de.suggest("zes", DE) is None


class _CaseSensitiveSpeller:
    """A FakeSpeller that only "knows" the exact case given — real enough to
    prove _meant_german returns the specific form the checker validated,
    not the typed case blindly reapplied."""

    def __init__(self, known_exact: set[str]) -> None:
        self._known = set(known_exact)

    def knows(self, word: str, lang: str) -> bool:
        return word in self._known

    def accented(self, word: str, lang: str) -> str | None:
        return None


class TestPersonalWordsAreLeftAlone:
    """`_is_intentional_english` (en-th's own gate, same module) treats a word
    the user saved with `retype --dict add` as intentional by definition. Both
    en-de guards said "already a real word, leave it alone" but left that one
    signal out, so a saved word was unprotected the moment the German layout
    was active and its swap happened to be a word (code review, 2026-09-21)."""

    @pytest.fixture(autouse=True)
    def _personal(self, monkeypatch):
        monkeypatch.setattr(pairs, "personal",
                            MagicMock(latin_words=frozenset({"zalando"}),
                                      thai_words=frozenset(),
                                      lookup=lambda word, mode: None))

    def test_german_active(self, monkeypatch):
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known=set()))
        assert pairs.en_de.suggest("zalando", DE) is None

    def test_us_active(self, monkeypatch):
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known={"yalando"}))
        assert pairs.en_de.suggest("zalando", US) is None

    def test_a_word_not_in_the_dictionary_is_still_offered(self, monkeypatch):
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known={"zeit"}))
        assert pairs.en_de.suggest("yeit", US) == "zeit"
