"""Tests for keyboard_map.py — Kedmanee mapping + validation logic."""
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from keyboard_map import (
    EN_TO_THAI, THAI_TO_EN, KEDMANEE_FULL,
    is_all_mappable, thai_to_english,
    is_all_en_mappable, english_to_thai,
    is_valid_thai_word,
)


# ── Mapping table ──────────────────────────────────────────────────────────────

class TestMappingTable:
    def test_en_to_thai_has_all_rows(self):
        expected_keys = set("qwertyuiopasdfghjkl;'zxcvbnm,./[]\\")
        assert expected_keys.issubset(set(EN_TO_THAI.keys()))

    def test_thai_to_en_is_inverse(self):
        for en, th in EN_TO_THAI.items():
            assert THAI_TO_EN[th] == en

    def test_known_mappings(self):
        assert EN_TO_THAI["d"] == "ก"
        assert EN_TO_THAI["f"] == "ด"
        assert EN_TO_THAI["k"] == "า"
        assert EN_TO_THAI["g"] == "เ"
        assert THAI_TO_EN["ก"] == "d"
        assert THAI_TO_EN["ด"] == "f"

    def test_no_duplicate_thai_values(self):
        values = list(EN_TO_THAI.values())
        assert len(values) == len(set(values))

    def test_number_row(self):
        # Verified against the installed macOS "Thai" layout (UCKeyTranslate).
        assert {k: EN_TO_THAI[k] for k in "14567890-="} == {
            "1": "ๅ", "4": "ภ", "5": "ถ", "6": "ุ", "7": "ึ",
            "8": "ค", "9": "ต", "0": "จ", "-": "ข", "=": "ช",
        }

    def test_shift_layer(self):
        expected = {
            "^": "ู", "E": "ฎ", "R": "ฑ", "T": "ธ", "Y": "ํ", "U": "๊",
            "I": "ณ", "O": "ฯ", "P": "ญ", "{": "ฐ", "|": "ฅ",
            "A": "ฤ", "S": "ฆ", "D": "ฏ", "F": "โ", "G": "ฌ",
            "H": "็", "J": "๋", "K": "ษ", "L": "ศ", ":": "ซ",
            "C": "ฉ", "V": "ฮ", "B": "ฺ", "N": "์", "<": "ฒ", ">": "ฬ", "?": "ฦ",
        }
        assert {k: EN_TO_THAI[k] for k in expected} == expected

    def test_common_words_now_reachable(self):
        # Unreachable before v0.2.0: they need the number row or Shift.
        for keys, thai in [("8o", "คน"), ("0t", "จะ"), ("-v", "ขอ"), ("8iy[", "ครับ"),
                           ("gxHo", "เป็น"), ("-v[86I", "ขอบคุณ")]:
            assert english_to_thai(keys) == thai, keys
            assert is_valid_thai_word(thai), thai

    def test_shifted_word_round_trips(self):
        assert english_to_thai("Tok8ki") == "ธนาคาร"
        assert thai_to_english("ธนาคาร") == "Tok8ki"


# ── Direction A: Thai → English ────────────────────────────────────────────────

class TestIsAllMappable:
    def test_all_thai_mappable(self):
        assert is_all_mappable("กด") is True

    def test_empty_string_is_false(self):
        assert is_all_mappable("") is False

    def test_unmappable_thai_char(self):
        # ก is mappable (d), but ไก่ has ก and ่ and ไ — ไ is not in THAI_TO_EN
        assert is_all_mappable("ก") is True
        # Thai digits and ฿ sit on the Shift layer but are deliberately unmapped
        assert is_all_mappable("๑") is False
        assert is_all_mappable("฿") is False

    def test_mixed_language_is_false(self):
        assert is_all_mappable("กa") is False


class TestThaiToEnglish:
    def test_known_word(self):
        # "กด" → d+f = "df"
        assert thai_to_english("กด") == "df"

    def test_folder_mapping(self):
        # ดนสกำพ → folder
        result = thai_to_english("ดนสกำพ")
        assert result == "folder"

    def test_unmappable_returns_none(self):
        assert thai_to_english("๑") is None

    def test_empty_string_returns_none(self):
        assert thai_to_english("") == ""

    def test_single_char(self):
        assert thai_to_english("ก") == "d"


# ── Direction B: English → Thai ────────────────────────────────────────────────

class TestIsAllEnMappable:
    def test_all_en_mappable(self):
        assert is_all_en_mappable("df") is True

    def test_empty_string_is_false(self):
        assert is_all_en_mappable("") is False

    def test_unmappable_char(self):
        # 2 and 3 type "/" and "_" on Kedmanee — not Thai, so not mapped
        assert is_all_en_mappable("2") is False
        assert is_all_en_mappable("3") is False

    def test_shift_keys_typing_ascii_are_not_in_map(self):
        # Shift+W types '"', Shift+M types "?" (the ? key itself is ฦ)
        assert is_all_en_mappable("W") is False
        assert is_all_en_mappable("M") is False
        assert is_all_en_mappable("@") is False


class TestEnglishToThai:
    def test_known_mapping(self):
        # df → กด
        assert english_to_thai("df") == "กด"

    def test_unmappable_returns_none(self):
        assert english_to_thai("2") is None

    def test_single_char(self):
        assert english_to_thai("d") == "ก"

    def test_empty_string(self):
        assert english_to_thai("") == ""

    def test_punctuation_mappable(self):
        # ";" maps to "ว"
        assert english_to_thai(";") == "ว"


# ── Thai word validation ───────────────────────────────────────────────────────

class TestIsValidThaiWord:
    def test_short_word_invalid(self):
        assert is_valid_thai_word("") is False
        assert is_valid_thai_word("ก") is False

    def test_structural_bad_start(self):
        # Vowel tone mark cannot start a Thai word
        assert is_valid_thai_word("้กา") is False
        assert is_valid_thai_word("ะกา") is False

    def test_structural_too_many_consonants(self):
        # Four consecutive consonants are structurally invalid
        from keyboard_map import _HAS_CORPUS
        if not _HAS_CORPUS:
            # structural-only: กดสน has 4 consecutive consonants
            assert is_valid_thai_word("กดสน") is False

    def test_common_thai_words(self):
        # These should pass either corpus or structural check
        # กดา: not a real word but starts with consonant — no assertion here
        # Use a word almost certainly in corpus if loaded
        from keyboard_map import _HAS_CORPUS
        if _HAS_CORPUS:
            assert is_valid_thai_word("กิน") is True   # "to eat"
            assert is_valid_thai_word("บ้าน") is True  # "house"

    def test_maiyamok_cannot_start_word_in_fallback(self):
        # ๆ repeats the preceding word; it can never begin one. It is reachable
        # via the layout (q → ๆ), so it must be rejected by the fallback (BUG-3).
        from unittest.mock import patch
        import keyboard_map as km
        with patch.object(km, "_HAS_CORPUS", False):
            assert km.is_valid_thai_word("ๆก") is False
            assert km.is_valid_thai_word("ๆกา") is False

    def test_leading_vowels_still_start_words_in_fallback(self):
        # Regression guard: leading vowels must remain valid word starts.
        from unittest.mock import patch
        import keyboard_map as km
        with patch.object(km, "_HAS_CORPUS", False):
            assert km.is_valid_thai_word("ไป") is True   # "go"
            assert km.is_valid_thai_word("เก") is True


# ── Structural fallback with the new characters ───────────────────────────────

class TestFallbackNewChars:
    """PyThaiNLP absent: the start-character gate covers ฯ ๅ ู, and ฤ/ฦ do
    not count as bare consonants (validator review, 2026-09-19)."""

    @pytest.fixture(autouse=True)
    def _no_corpus(self, monkeypatch):
        import keyboard_map
        monkeypatch.setattr(keyboard_map, "_HAS_CORPUS", False)

    @pytest.mark.parametrize("word", ["ฯก", "ๅก", "ูก"])
    def test_cannot_start_a_word(self, word):
        assert is_valid_thai_word(word) is False

    def test_rue_can_start_a_word(self):
        assert is_valid_thai_word("ฤดู") is True

    def test_rue_breaks_a_consonant_run(self):
        # ก ฤ ด ก: without ฤ as a syllable this is a 4-consonant run.
        assert is_valid_thai_word("กฤดก") is True


# ── Common-word gate for two-key suggestions ─────────────────────────────────

class TestIsCommonThaiWord:
    def test_very_common_word(self):
        from keyboard_map import is_common_thai_word
        assert is_common_thai_word("คน") is True
        assert is_common_thai_word("กด") is True   # the project's own example

    def test_rare_word_is_not_common(self):
        from keyboard_map import is_common_thai_word
        assert is_common_thai_word("อห") is False   # "vs", dismissed in real use

    def test_chat_particles_allowed_despite_written_corpus(self):
        from keyboard_map import is_common_thai_word
        for w in ("ปะ", "งง", "ฮะ"):
            assert is_common_thai_word(w) is True, w

    def test_without_frequency_data_everything_is_common(self, monkeypatch):
        import keyboard_map
        monkeypatch.setattr(keyboard_map, "_THAI_FREQ", {})
        assert keyboard_map.is_common_thai_word("อห") is True


# ── Tables actually match the installed layouts ──────────────────────────────
# keyboard_map.py's own module docstring and tools/dump_layout.py's have both
# claimed since before v0.7 that this file re-runs that comparison — it never
# did (v0.7 plan §2.2, "เอกสารเคลมเกินจริง"). This is that comparison, made
# real instead of deleting the claim: it is what stands between a macOS
# layout update and these tables silently going wrong.

import platform  # noqa: E402


@pytest.mark.skipif(platform.system() != "Darwin", reason="needs real macOS layouts")
class TestTablesMatchInstalledLayouts:
    def test_kedmanee_full_matches_the_installed_thai_layout(self):
        sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
        from dump_layout import dump
        assert dump("com.apple.keylayout.Thai") == KEDMANEE_FULL

    def test_us_to_german_matches_the_installed_german_layout(self):
        # US_TO_GERMAN is a subset of the full image: only the keys that
        # differ from US AND produce a letter (keyboard_map.py's own
        # comment on the table) — dead keys and ASCII punctuation-only
        # differences are deliberately left out.
        sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
        from dump_layout import dump
        from keyboard_map import US_TO_GERMAN
        full = dump("com.apple.keylayout.German")
        differing_letters = {us: de for us, de in full.items()
                             if de != us and de.isalpha()}
        assert differing_letters == US_TO_GERMAN

    @pytest.mark.parametrize("source, table", [
        ("German", "GERMAN_FULL"), ("French", "FRENCH_FULL"),
        ("French-PC", "FRENCH_PC_FULL"), ("Italian", "ITALIAN_FULL"),
        ("Italian-Pro", "ITALIAN_PRO_FULL"),
    ])
    def test_latin_full_images_match_the_installed_layouts(self, source, table):
        # v0.7.1: the images the Latin pairs and en-th's key reading are
        # derived from, compared key for key with what macOS types today.
        sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
        from dump_layout import dump
        import keyboard_map
        assert dump("com.apple.keylayout." + source) == getattr(keyboard_map, table)


class TestLatinSwaps:
    """latin_swaps() is the one rule every Latin pair's table comes from."""

    def test_it_reproduces_the_hand_checked_german_table(self):
        import keyboard_map
        assert keyboard_map.latin_swaps(keyboard_map.GERMAN_FULL) == keyboard_map.US_TO_GERMAN

    def test_a_non_latin_letter_is_not_a_swap(self):
        # French-PC's Shift+\ types "μ"; no French word holds it.
        import keyboard_map
        assert "|" not in keyboard_map.US_TO_FRENCH_PC

    def test_azerty(self):
        import keyboard_map
        swaps = keyboard_map.US_TO_FRENCH
        assert (swaps["q"], swaps["a"], swaps["w"], swaps["z"]) == ("a", "q", "z", "w")
        assert (swaps[";"], swaps["m"], swaps["2"], swaps["0"]) == ("m", ",", "é", "à")

    def test_italian_pro_swaps_no_letters(self):
        import keyboard_map
        assert all(not k.isalpha() for k in keyboard_map.US_TO_ITALIAN_PRO)


class TestToUsKeys:
    def test_azerty_brings_back_the_kedmanee_keys(self):
        import keyboard_map
        assert keyboard_map.to_us_keys("c$t", "French") == "c]t"

    def test_an_unknown_layout_changes_nothing(self):
        import keyboard_map
        assert keyboard_map.to_us_keys("c$t", "Dvorak") == "c$t"
