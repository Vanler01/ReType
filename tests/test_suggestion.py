"""
Tests for _get_suggestion() logic extracted from main.py.

All PyObjC / macOS APIs are mocked at sys.modules level before
any import of main — CGEventTap is NEVER called in tests.

v0.7: _get_suggestion() is now a dispatcher (main.py) that calls
pairs.en_th.suggest() — the v0.6.0 logic, moved unchanged. Every assertion
below is untouched; only the patch targets moved from `_main_mod` to `pairs`,
since that is where the state and helpers being faked out now actually live.
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

# ── Mock all macOS/PyObjC modules before importing main ───────────────────────
_MOCK_MODULES = [
    "Quartz", "AppKit", "CoreFoundation",
    "PyObjCTools", "PyObjCTools.AppHelper",
    "ApplicationServices", "Foundation",
]
for _m in _MOCK_MODULES:
    if _m not in sys.modules:
        sys.modules[_m] = MagicMock()

sys.path.insert(0, str(Path(__file__).parent.parent))

import importlib
import main as _main_mod
import pairs

# Extract the pure-logic function (no CGEventTap, no NSPanel)
_get_suggestion = _main_mod._get_suggestion


# ── Helpers ───────────────────────────────────────────────────────────────────

def _patch_words(words: set):
    """Patch the English word set used by _is_real_english_word."""
    return patch.object(pairs, "_WORDS", frozenset(w.lower() for w in words))


def _patch_exclusions(en=(), th=()):
    tracker_mock = MagicMock()
    tracker_mock.en_exclusions = frozenset(en)
    tracker_mock.th_exclusions = frozenset(th)
    return patch.object(pairs, "tracker", tracker_mock)


# ── Direction A: Thai → English ────────────────────────────────────────────────

class TestGetSuggestionThaiMode:
    def test_suggests_english_for_thai_input(self):
        # ดนสกำพ → folder
        with _patch_words({"folder"}), _patch_exclusions():
            result = _get_suggestion("ดนสกำพ", "thai")
        assert result == "folder"

    def test_no_suggestion_if_valid_thai_word(self):
        # If the Thai input is a real Thai word, do NOT suggest
        with _patch_words({"some"}), _patch_exclusions(), \
             patch.object(pairs, "is_valid_thai_word", return_value=True):
            result = _get_suggestion("กิน", "thai")
        assert result is None

    def test_no_suggestion_if_not_real_english(self):
        with _patch_words(set()), _patch_exclusions():
            result = _get_suggestion("ดนสกำพ", "thai")
        assert result is None

    def test_no_suggestion_if_in_th_exclusion(self):
        with _patch_words({"folder"}), _patch_exclusions(th=["ดนสกำพ"]):
            result = _get_suggestion("ดนสกำพ", "thai")
        assert result is None

    def test_no_suggestion_if_result_has_non_alpha(self):
        # If mapped English has non-alpha chars (punctuation), skip
        # e.g. string that maps to "fo;der" — not isalpha()
        with _patch_words({"fo;der"}), _patch_exclusions():
            result = _get_suggestion("ดนสกำพ", "thai")  # real word, just dict check
        # folder is in words but "folder" from ดนสกำพ is alpha — this just checks logic
        # Let's test with a word that maps to something with non-alpha
        # ";" in EN_TO_THAI maps to ว — so any Thai string containing ว
        # would map to a string with ";"
        result2 = _get_suggestion("กว", "thai")  # maps to "d;"
        assert result2 is None   # d; is not alpha

    def test_no_suggestion_for_unmappable_thai(self):
        with _patch_words({"something"}), _patch_exclusions():
            result = _get_suggestion("ษ", "thai")
        assert result is None

    def test_short_english_below_3_chars_not_suggested(self):
        # _is_real_english_word requires len >= 3
        with _patch_words({"df"}), _patch_exclusions():
            result = _get_suggestion("ดด", "thai")  # maps to "ff" — not a real word anyway
        assert result is None


# ── Direction B: English → Thai ────────────────────────────────────────────────

class TestGetSuggestionEnMode:
    def test_suggests_thai_for_en_input(self):
        # "df" → กด (a real Thai word); patch _EN_CACHED in case it loaded from file
        with _patch_words(set()), _patch_exclusions(), \
             patch.object(pairs, "_EN_CACHED", frozenset()), \
             patch.object(pairs, "is_valid_thai_word", return_value=True):
            result = _get_suggestion("df", "en")
        assert result == "กด"

    def test_no_suggestion_if_intentional_english(self):
        # "do" is in the English dictionary
        with _patch_words({"do"}), _patch_exclusions():
            result = _get_suggestion("do", "en")
        assert result is None

    def test_no_suggestion_if_internet_slang(self):
        # "lol" is in _EN_INTERNET
        with _patch_words(set()), _patch_exclusions():
            result = _get_suggestion("lol", "en")
        assert result is None

    def test_no_suggestion_if_in_en_exclusion(self):
        with _patch_words(set()), _patch_exclusions(en=["df"]), \
             patch.object(pairs, "is_valid_thai_word", return_value=True):
            result = _get_suggestion("df", "en")
        assert result is None

    def test_no_suggestion_if_thai_result_invalid(self):
        with _patch_words(set()), _patch_exclusions(), \
             patch.object(pairs, "is_valid_thai_word", return_value=False):
            result = _get_suggestion("df", "en")
        assert result is None

    def test_no_suggestion_over_the_phrase_length_cap(self):
        # v0.7: the upper bound moved from 10 to pairs.MAX_PHRASE_LEN (40),
        # so a whole short sentence typed on the wrong layout can be
        # corrected in one go (tests/test_v070.py) — but it is still bounded.
        with _patch_words(set()), _patch_exclusions(), \
             patch.object(pairs, "is_valid_thai_word", return_value=True):
            too_long = "a" * (pairs.MAX_PHRASE_LEN + 1)
            result = _get_suggestion(too_long, "en")
        assert result is None

    def test_no_suggestion_for_single_char(self):
        with _patch_words(set()), _patch_exclusions(), \
             patch.object(pairs, "is_valid_thai_word", return_value=True):
            result = _get_suggestion("d", "en")  # len 1 < 2
        assert result is None

    def test_no_suggestion_for_unknown_mode(self):
        with _patch_words({"folder"}), _patch_exclusions():
            result = _get_suggestion("df", "unknown")
        assert result is None

    def test_cached_internet_words_treated_as_intentional(self):
        cached = frozenset(["wp"])
        with _patch_words(set()), _patch_exclusions(), \
             patch.object(pairs, "_EN_CACHED", cached):
            result = _get_suggestion("wp", "en")
        assert result is None


# ── v0.2.0: number row, Shift layer, case, two-key gate ───────────────────────

class TestV020DirectionB:
    """Direction B with the number row and Shift layer. Uses the real
    PyThaiNLP corpus + TNC frequencies, like the running daemon."""

    @staticmethod
    def _no_cached_slang():
        # The machine's Wiktionary cache holds "df" (and more) — keep it out.
        return patch.object(pairs, "_EN_CACHED", frozenset())

    def test_number_row_word_is_suggested(self):
        with _patch_words(set()), _patch_exclusions(), self._no_cached_slang():
            assert _get_suggestion("8o", "en") == "คน"        # 8 → ค
            assert _get_suggestion("-v[86I", "en") == "ขอบคุณ"

    def test_shift_layer_word_is_suggested(self):
        with _patch_words(set()), _patch_exclusions(), self._no_cached_slang():
            assert _get_suggestion("gxHo", "en") == "เป็น"    # H → ็
            assert _get_suggestion("Tok8ki", "en") == "ธนาคาร"  # T → ธ

    def test_pure_number_row_input_is_a_number(self):
        # "85" would be ค+ถ; a run with no letter key is a number, never Thai.
        with _patch_words(set()), _patch_exclusions(), \
             patch.object(pairs, "is_valid_thai_word", return_value=True):
            for digits in ("85", "0000", "1990", "-="):
                assert _get_suggestion(digits, "en") is None, digits

    def test_rare_two_key_word_is_not_suggested(self):
        # vs → อห is in the corpus but rare; users dismissed it in real use.
        with _patch_words(set()), _patch_exclusions(), self._no_cached_slang():
            assert _get_suggestion("vs", "en") is None
            assert _get_suggestion("ll", "en") is None

    def test_common_two_key_word_is_suggested(self):
        with _patch_words(set()), _patch_exclusions(), self._no_cached_slang():
            assert _get_suggestion("df", "en") == "กด"
            assert _get_suggestion("0t", "en") == "จะ"

    def test_three_keys_are_not_frequency_gated(self):
        with _patch_words(set()), _patch_exclusions(), \
             patch.object(pairs, "is_common_thai_word", return_value=False):
            assert _get_suggestion("8iy[", "en") == "ครับ"

    def test_capitalised_english_is_intentional(self):
        # With Shift mapped, "Hello" is all-mappable; it must still count as
        # intentional English, not a Thai mistype.
        with _patch_words({"hello", "the"}), _patch_exclusions():
            assert _get_suggestion("Hello", "en") is None
            assert _get_suggestion("The", "en") is None


class TestV020DirectionA:
    def test_capitalised_english_typed_in_thai_is_suggested(self):
        # "Folder" on the Thai layout: Shift+F → โ
        with _patch_words({"folder"}), _patch_exclusions(), \
             patch.object(pairs, "is_valid_thai_word", return_value=False):
            assert _get_suggestion("โนสกำพ", "thai") == "Folder"

    def test_all_caps_is_suggested(self):
        # "HELLO" typed with Shift held on the Thai layout
        with _patch_words({"hello"}), _patch_exclusions(), \
             patch.object(pairs, "is_valid_thai_word", return_value=False):
            assert _get_suggestion("็ฎศศฯ", "thai") == "HELLO"

    def test_mixed_case_result_is_not_english(self):
        # ฯ → O mid-word gives "fOlder": a Thai word, not a mistyped English one.
        with _patch_words({"folder"}), _patch_exclusions(), \
             patch.object(pairs, "is_valid_thai_word", return_value=False):
            assert _get_suggestion("ดฯสกำพ", "thai") is None


class TestV020TechTokens:
    """With the number row mapped, number+unit tokens must stay English."""

    def test_number_unit_tokens_are_intentional(self):
        with _patch_words(set()), _patch_exclusions(), \
             patch.object(pairs, "_EN_CACHED", frozenset()):
            for tok in ("8k", "9k", "4k", "5g", "mp4", "1080p", "i5", "i7", "g8"):
                assert _get_suggestion(tok, "en") is None, tok
