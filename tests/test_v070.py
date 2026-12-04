"""Tests for v0.7.0's two fixes from the same report (Blanc, 2026-09-21):
typing a Thai sentence on the wrong (US) layout.

1. Accepting a suggestion no longer always adds a trailing space. Correcting
   each word one at a time used to leave "วันนี้ จะ ไป กิน หมาล่า" instead
   of the continuous "วันนี้จะไปกินหมาล่า" a Thai sentence actually looks
   like, because main._accept() always appended " " — a leftover assumption
   that the Space pressed to confirm also ends the word, true for English,
   wrong for Thai. The fix reads pairs.OUTPUT_WRITES_SPACES, sourced from
   pairs.py's own Side.writes_spaces — the same mechanism a future German or
   French pair uses (their output is spaced Latin text), not a Thai-specific
   case bolted onto main.py.

2. Direction B's word-length cap (2-10 characters) meant a whole short
   sentence — being one continuous run with no natural word breaks, unlike
   English — could never be corrected as itself, only word by word if Blanc
   remembered to press Space between pieces. pairs._valid_thai_phrase() now
   segments a longer run with pythainlp's tokenizer and accepts it if every
   piece is independently a real word (same bar a lone two-character word
   already had to clear). Checked against ~4000 concatenated English word
   pairs/triples and common chat phrases (scratchpad, not part of this
   suite): zero false positives.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from typebench import FakeSpeller, Typebench

import pairs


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


class TestOutputWritesSpaces:
    def test_thai_output_is_spaced_false(self):
        assert pairs.OUTPUT_WRITES_SPACES["en"] is False    # Direction B → Thai

    def test_english_output_is_spaced_true(self):
        assert pairs.OUTPUT_WRITES_SPACES["thai"] is True   # Direction A → English

    def test_sourced_from_the_pair_definition_not_hardcoded(self):
        # If a pair's Side ever changes writes_spaces, the lookup must follow
        # it — this is what makes it reusable for German/French later,
        # instead of main.py special-casing "th" by name.
        assert pairs.OUTPUT_WRITES_SPACES["thai"] is pairs.EN_TH.a.writes_spaces
        assert pairs.OUTPUT_WRITES_SPACES["en"] is pairs.EN_TH.b.writes_spaces


class TestAcceptSpacing:
    def test_direction_b_result_has_no_trailing_space(self, bench):
        # "8o" → คน (English keys meant Thai) — Thai never gets a space.
        assert bench().type("8o  ").text == "คน"

    def test_direction_a_result_still_gets_a_trailing_space(self, bench):
        # "ดนสกำพ" → folder (Thai keys meant English) — unaffected by this fix.
        assert bench().type("ดนสกำพ  ").text == "folder "

    def test_a_whole_sentence_typed_on_the_wrong_layout_stays_unspaced(self, bench):
        # The exact case Blanc hit: ";yoouh0twxdbos,k]jk" is
        # "วันนี้จะไปกินหมาล่า" typed key-by-key on US instead of Thai, five
        # words accepted one at a time (each needs its own Space to trigger
        # and confirm) — the result must read as one continuous sentence.
        b = bench()
        for chunk in (";yoouh", "0t", "wx", "dbo", "s,k]jk"):
            b.type(chunk).type("  ")
        assert b.text == "วันนี้จะไปกินหมาล่า"

    def test_accent_restoration_still_gets_a_trailing_space(self, bench):
        # ACCENT_MODE always restores a Latin word — unaffected.
        speller = FakeSpeller(accents={"etre": "être"})
        assert bench(languages=["fr"], speller=speller).type("etre  ").text == "être "

    def test_mixed_script_result_that_is_thai_has_no_trailing_space(self, bench):
        # mixed.best() can resolve to a Thai result too (main.py:436): the
        # same rule must apply there, not just the single-script path.
        class _FakeCandidate:
            text = "กด"
            lang = "th"          # candidate.text is Thai (mixed.py: EN, TH = "en", "th")
            score = 10.0

        import main as _main
        saved = _main.mixed.best
        _main.mixed.best = lambda *a, **k: _FakeCandidate()
        try:
            # Any run with a mid-word layout switch takes the mixed path;
            # the exact source text does not matter since best() is faked.
            assert bench().type("aดf  ").text == "กด"
        finally:
            _main.mixed.best = saved


class TestPhraseLength:
    def test_whole_sentence_corrected_in_one_shot(self, bench):
        # The exact report: typed continuously, ONE trigger+accept cycle —
        # not the five separate ones TestAcceptSpacing above needed before
        # this fix landed alongside the trailing-space one.
        assert (bench().type(";yoouh0twxdbos,k]jk  ").text
                == "วันนี้จะไปกินหมาล่า")

    def test_a_second_real_sentence(self, bench):
        # "ขอบคุณมากครับ" (thank you very much) — a different phrase, to
        # check this generalises rather than being tuned to one example.
        assert bench().type("-v[86I,kd8iy[  ").text == "ขอบคุณมากครับ"

    def test_still_capped_at_max_phrase_len(self, bench):
        too_long = "a" * (pairs.MAX_PHRASE_LEN + 1)
        assert pairs.en_th.suggest(too_long, "en", []) is None

    def test_concatenated_english_words_are_not_flagged(self):
        # The false-positive risk this feature adds: two or three real
        # English words typed with no space between them must not turn into
        # a spurious Thai phrase just because pythainlp can segment
        # something out of the transliteration.
        for phrase in ("seeyoulater", "howareyou", "letmeknow",
                        "dontworryaboutit", "thankyousomuch"):
            assert pairs.en_th.suggest(phrase, "en", []) is None, phrase

    def test_one_invalid_segment_rejects_the_whole_phrase(self, monkeypatch):
        # word_tokenize can propose a segmentation where most pieces are
        # real words and one is not — that must not partially pass.
        # _valid_thai_phrase() imports word_tokenize from this module at
        # call time, so patching it here reaches that lookup.
        import pythainlp.tokenize as _tok
        monkeypatch.setattr(_tok, "word_tokenize",
                            lambda text, **kw: ["วัน", "นี้", "xyz"])
        assert pairs._valid_thai_phrase("วันนี้xyz") is None

    def test_a_lone_word_is_not_treated_as_a_phrase(self):
        # word_tokenize() on a single real word returns one piece — the
        # len(pieces) < 2 guard means this path never fires for it (the
        # plain is_valid_thai_word() check above it already handles words
        # up to SINGLE_WORD_MAX; this only matters past that length).
        assert pairs._valid_thai_phrase("หมาล่า") is None
