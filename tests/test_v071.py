"""Tests for v0.7.1: every Latin layout a pair — en-fr and en-it beside
en-de — several of them on at once, on by themselves when their layout is in
the input menu, and en-th reading Kedmanee keys typed on any of them.

Everything goes through typebench.set_source(), which drives main's real
_recompute_active_pair() (v0.7 lesson: a harness that set the resolver's
results directly let a resolver bug through every test).
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from typebench import FakeSpeller, Typebench

import pairs

US = "com.apple.keylayout.US"
ABC = "com.apple.keylayout.ABC"
THAI = "com.apple.keylayout.Thai"
DE = "com.apple.keylayout.German"
FR = "com.apple.keylayout.French"
IT_PRO = "com.apple.keylayout.Italian-Pro"


@pytest.fixture
def bench():
    created = []

    def make(**kwargs):
        b = Typebench(**kwargs)
        created.append(b)
        return b

    yield make
    for b in created:
        b.close()


def _main():
    import main
    return main


class TestPairsOn:
    """main._pairs_on: by hand, or by the layout being in the input menu."""

    def test_nothing_installed_nothing_on(self):
        assert _main()._pairs_on([], [], frozenset({ABC, THAI})) == []

    def test_an_installed_layout_turns_its_pair_on(self):
        assert _main()._pairs_on([], [], frozenset({ABC, THAI, FR})) == ["en-fr"]

    def test_either_italian_layout_counts(self):
        assert _main()._pairs_on([], [], frozenset({IT_PRO})) == ["en-it"]

    def test_turned_off_by_hand_stays_off(self):
        assert _main()._pairs_on([], ["en-fr"], frozenset({FR})) == []

    def test_turned_on_by_hand_needs_no_layout(self):
        assert _main()._pairs_on(["en-de"], [], frozenset()) == ["en-de"]

    def test_the_language_follows(self):
        m = _main()
        assert m._effective_langs([], m._pairs_on([], [], frozenset({FR, IT_PRO}))) == ["fr", "it"]


class TestResolver:
    def test_us_with_several_pairs_on_offers_them_all(self, bench):
        b = bench()
        b.set_source(US, pairs_on=["en-de", "en-fr", "en-it"])
        assert {p.id for p in _main()._active_pairs} == {"en-de", "en-fr", "en-it"}

    def test_the_layout_used_last_goes_first(self, bench):
        b = bench()
        b.set_source(US, pairs_on=["en-de", "en-fr"], last_foreign=FR)
        assert _main()._active_pairs[0] is pairs.EN_FR

    def test_switching_to_a_foreign_layout_remembers_it(self, bench):
        b = bench()
        b.set_source(FR, pairs_on=["en-de", "en-fr"])
        assert _main()._active_pairs == (pairs.EN_FR,)
        assert _main()._last_foreign_source == FR

    def test_thai_active_means_no_latin_pair(self, bench):
        b = bench()
        b.set_source(THAI, pairs_on=["en-de", "en-fr", "en-it"])
        assert _main()._active_pairs == ()

    def test_a_foreign_layout_is_read_even_with_its_pair_off(self, bench):
        b = bench()
        b.set_source(FR, pairs_on=[])
        assert _main()._active_pairs == ()
        assert _main()._active_layout.name == "French"


class TestEndToEnd:
    def test_french_on_us(self, bench):
        b = bench(speller=FakeSpeller(known={"avec"}))
        b.set_source(US, pairs_on=["en-fr"])
        assert b.type("qvec  ").text == "avec "

    def test_english_on_azerty(self, bench):
        b = bench()
        b.set_source(FR, pairs_on=["en-fr"])
        assert b.type("zhqt  ").text == "what "

    def test_italian_pro_accent_on_us(self, bench):
        b = bench(speller=FakeSpeller(known={"perché"}))
        b.set_source(US, pairs_on=["en-it"], last_foreign=IT_PRO)
        assert b.type("perch{  ").text == "perché "

    def test_every_pair_on_each_still_answers(self, bench):
        speller = FakeSpeller(known={"avec", "zeit", "pizza"})
        b = bench(speller=speller)
        b.set_source(US, pairs_on=["en-de", "en-fr", "en-it"])
        assert b.type("qvec  ").text == "avec "
        b = bench(speller=speller)
        b.set_source(US, pairs_on=["en-de", "en-fr", "en-it"])
        assert b.type("yeit  ").text == "zeit "

    def test_a_dismissal_learns_into_the_french_list(self, bench):
        b = bench(speller=FakeSpeller(known={"avec"}))
        b.set_source(US, pairs_on=["en-fr"])
        b.type("qvec ").type("\x1b")
        pairs.tracker.record_dismiss.assert_called_once_with("qvec", "fr")


class TestThaiOnAForeignLayout:
    """Kedmanee is laid out on US keys. On AZERTY the same keys type other
    characters — "c]t" (และ) arrives as "c$t" — and en-th read them as they
    came, so Thai typed on the wrong layout was lost there (v0.7.1)."""

    def test_and_on_azerty(self, bench):
        b = bench()
        b.set_source(FR, pairs_on=["en-fr"])
        assert b.type("c$t  ").text == "และ"

    def test_person_on_azerty_through_a_number_row_key(self, bench):
        # "8o" is คน; AZERTY's 8 key types "!".
        b = bench()
        b.set_source(FR, pairs_on=[])
        assert b.type("!o  ").text == "คน"

    def test_on_qwertz(self, bench):
        # QWERTZ types "+" at the "]" key (Kedmanee ล).
        import keyboard_map
        assert keyboard_map.to_us_keys("c+t", "German") == "c]t"
        b = bench()
        b.set_source(DE, pairs_on=["en-de"])
        assert b.type("c+t  ").text == "และ"

    def test_a_real_french_word_typed_on_azerty_is_not_thai(self, bench):
        # Intent is judged on what was typed: "avec" is French.
        b = bench(languages=["fr"], speller=FakeSpeller(known={"avec"}))
        b.set_source(FR, pairs_on=["en-fr"])
        assert b.type("avec  ").text == "avec  "


class TestShortPhrases:
    """v0.7.2: a phrase of common words was only tried past 10 keys, so the
    short ones people type all day came back as nothing (Blanc, 2026-09-27)."""

    @pytest.mark.parametrize("keys, phrase", [
        ("0t;jkwx", "จะว่าไป"),
        (";yoouh0t", "วันนี้จะ"),
    ])
    def test_offered_whole(self, bench, keys, phrase):
        b = bench()
        assert b.type(keys + "  ").text == phrase

    def test_a_four_key_run_is_still_left_alone(self):
        import main
        assert pairs.PHRASE_MIN_LEN == 5
