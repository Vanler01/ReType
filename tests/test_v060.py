"""Tests for v0.6.0: other Latin languages on the same QWERTY layout.

Two things: words in a language the user turned on must not be flagged, and a
word typed without its accents can have them put back ("etre" → "être").

macOS's own spelling service answers those questions in the daemon; here it is
replaced by a deterministic stand-in, because a test must not depend on which
dictionaries a machine happens to have. The real service was checked by hand
on 2026-09-21: etre→être, facade→façade, konnen→können, uber→über, while
"schon" and "cafe" are left alone because they are words in their own right.
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_MOCK_MODULES = [
    "Quartz", "AppKit", "CoreFoundation",
    "PyObjCTools", "PyObjCTools.AppHelper",
    "ApplicationServices", "Foundation",
]
for _m in _MOCK_MODULES:
    if _m not in sys.modules:
        sys.modules[_m] = MagicMock()

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

import main as _main_mod  # noqa: E402
import pairs
from lexicon import SpellChecker, unaccented  # noqa: E402
from typebench import FakeSpeller, Typebench  # noqa: E402

if not isinstance(_main_mod.Quartz, MagicMock):
    _main_mod.Quartz = MagicMock()


@pytest.fixture
def speller():
    return FakeSpeller(known={"bonjour", "schon", "cafe"},
                       accents={"etre": "être", "konnen": "können",
                                "facade": "façade", "francais": "français"})


@pytest.fixture
def bench(speller):
    created = []

    def make(**kwargs):
        kwargs.setdefault("speller", speller)
        b = Typebench(**kwargs)
        created.append(b)
        return b

    yield make
    # Close newest first: each bench restores what it replaced, so closing in
    # creation order would leave an earlier bench's fakes installed.
    for b in reversed(created):
        b.close()


# ── Accent restoration, end to end ───────────────────────────────────────────

class TestAccents:
    def test_french_word_gets_its_accents_back(self, bench):
        assert bench(languages=["fr"]).type("etre  ").text == "être "

    def test_german_word_gets_its_umlaut_back(self, bench):
        assert bench(languages=["de"]).type("konnen  ").text == "können "

    def test_cedilla(self, bench):
        assert bench(languages=["fr"]).type("francais  ").text == "français "

    def test_nothing_happens_without_the_language_turned_on(self, bench):
        assert bench(languages=[]).type("etre  ").text == "etre  "

    def test_a_word_of_its_own_is_left_alone(self, bench):
        # "schon" (already) is not "schön" (beautiful) — it is spelled right.
        assert bench(languages=["de"]).type("schon  ").text == "schon  "

    def test_dismiss_leaves_the_plain_spelling(self, bench):
        b = bench(languages=["fr"]).type("etre ")
        assert b.popup == "être"
        b.key("\x1b")
        assert b.text == "etre "

    def test_typing_on_closes_the_offer(self, bench):
        b = bench(languages=["fr"]).type("etre ")
        b.type("x")
        assert b.text == "etre x"

    def test_an_english_word_is_never_accented(self, bench):
        # Blanc 10 Oct 2026: typing "thai" in English offered "thaï" (French).
        # An English word is spelled right in English; French being on must not
        # rewrite it. "etre" is not English, so it still gets its accents.
        # "facade" is English too, so it stays (it used to become "façade").
        speller = FakeSpeller(accents={"thai": "thaï", "Thai": "Thaï", "THAI": "THAÏ",
                                       "facade": "façade", "etre": "être"})
        b = bench(languages=["fr", "de"], speller=speller)
        assert b.type("thai  Thai  THAI  facade  ").text == "thai  Thai  THAI  facade  "
        assert b.popup is None
        assert b.type("etre  ").text == "thai  Thai  THAI  facade  être "

    def test_short_words_are_not_worth_it(self, bench):
        speller = FakeSpeller(accents={"ete": "été"})
        assert bench(languages=["fr"], speller=speller).type("ete  ").text == "ete  "


# ── Foreign words are not mistakes ───────────────────────────────────────────

class TestForeignWords:
    def test_a_word_in_an_enabled_language_counts_as_intentional(self, monkeypatch):
        monkeypatch.setattr(pairs, "spell",
                            FakeSpeller(known={"bonjour"}))
        assert pairs._is_intentional_english("bonjour", langs=["fr"]) is True

    def test_without_the_language_it_is_not(self, monkeypatch):
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known={"bonjour"}))
        assert pairs._is_intentional_english("bonjour", langs=[]) is False

    def test_german_nouns_are_tried_capitalised(self, monkeypatch):
        # macOS only accepts "Zwiebel"; the user typed it lower-case.
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known={"Zwiebel"}))
        assert pairs._is_intentional_english("zwiebel", langs=["de"]) is True

    def test_a_common_thai_reading_outweighs_the_foreign_dictionary(self, monkeypatch):
        """macOS's French/German dictionaries accept a third of all two-letter
        runs, so on its own "macOS can spell it" passed nearly every Thai
        mistype off as an intentional foreign word: Direction B's recall fell
        from 96.6% to 56.6% the moment one language was turned on (measured
        2026-09-21, now bench_fp.py's recall_th_langs). A Thai reading that is
        a real *common* word is the stronger signal and wins."""
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known={"il"}))
        # "il" reads as "รส" (rót — taste), a common Thai word.
        assert pairs._is_intentional_english("il", langs=["fr"], thai="รส") is False
        # Without a Thai reading to weigh against, the dictionary still decides.
        assert pairs._is_intentional_english("il", langs=["fr"]) is True

    def test_a_rare_thai_reading_still_defers_to_the_dictionary(self, monkeypatch):
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known={"bonjour"}))
        assert pairs._is_intentional_english(
            "bonjour", langs=["fr"], thai="บนโสีรs") is True

    def test_an_english_word_never_needs_the_thai_reading(self, monkeypatch):
        # The English dictionary is decided before any of this: a real word
        # stays intentional whatever its keys read as in Thai.
        monkeypatch.setattr(pairs, "spell", FakeSpeller(known=set()))
        assert pairs._is_intentional_english("was", langs=[], thai="ปนื") is True


# ── The spell-checker wrapper ────────────────────────────────────────────────

class TestSpellChecker:
    def test_nothing_breaks_without_a_backend(self):
        checker = SpellChecker()
        checker._unavailable = True
        assert checker.knows("etre", "fr") is False
        assert checker.accented("etre", "fr") is None
        assert checker.languages() == []

    def test_answers_are_cached(self):
        calls = []

        class Backend:
            def availableLanguages(self):
                return ["fr"]

            def checkSpellingOfString_startingAt_language_wrap_inSpellDocumentWithTag_wordCount_(
                    self, word, start, lang, wrap, tag, count):
                calls.append(word)
                return (MagicMock(length=0), 1)

        checker = SpellChecker()
        checker._checker = Backend()
        assert checker.knows("bonjour", "fr") is True
        assert checker.knows("bonjour", "fr") is True
        assert calls == ["bonjour"]        # asked once, remembered after

    def test_accent_guess_must_be_the_same_letters(self):
        class Backend:
            def availableLanguages(self):
                return ["de"]

            def checkSpellingOfString_startingAt_language_wrap_inSpellDocumentWithTag_wordCount_(
                    self, word, start, lang, wrap, tag, count):
                return (MagicMock(length=len(word)), 1)   # always misspelled

            def guessesForWordRange_inString_language_inSpellDocumentWithTag_(
                    self, rng, word, lang, tag):
                return ["aber", "über", "Über"]           # first is unrelated

        checker = SpellChecker()
        checker._checker = Backend()
        # "aber" is skipped: it is a different word, not the same one accented.
        assert checker.accented("uber", "de") == "über"

    def test_case_is_kept(self):
        class Backend:
            def availableLanguages(self):
                return ["de"]

            def checkSpellingOfString_startingAt_language_wrap_inSpellDocumentWithTag_wordCount_(
                    self, word, start, lang, wrap, tag, count):
                return (MagicMock(length=len(word)), 1)

            def guessesForWordRange_inString_language_inSpellDocumentWithTag_(
                    self, rng, word, lang, tag):
                return ["Über", "über"]

        checker = SpellChecker()
        checker._checker = Backend()
        assert checker.accented("uber", "de") == "über"

    @pytest.mark.parametrize("accented,plain", [
        ("être", "etre"), ("façade", "facade"), ("können", "konnen"),
        ("naïve", "naive"), ("café", "cafe"),
    ])
    def test_accents_are_stripped_for_comparison(self, accented, plain):
        assert unaccented(accented) == plain


# ── Settings ─────────────────────────────────────────────────────────────────

class TestLanguageSetting:
    def test_languages_default_to_none_and_round_trip(self, tmp_path, monkeypatch):
        import settings as settings_mod
        monkeypatch.setattr(settings_mod, "_CACHE", tmp_path)
        monkeypatch.setattr(settings_mod, "_FILE", tmp_path / "settings.json")
        first = settings_mod.Settings()
        assert first.languages == []
        first.set_languages(["fr", "de", "fr"])
        assert settings_mod.Settings().languages == ["fr", "de"]   # no duplicates


# ── Review follow-ups ────────────────────────────────────────────────────────

class TestAccentsStayOutOfTheLearningStore:
    """An accent offer is not a Direction-B suggestion: refusing one must not
    teach the daemon to stop offering Thai for that word (code review)."""

    def test_dismissing_an_accent_records_nothing(self, bench, speller):
        b = bench(languages=["fr"])
        tracker = _main_mod.tracker
        b.type("etre ")
        assert b.popup == "être"
        b.key("\x1b")
        tracker.record_dismiss.assert_not_called()

    def test_accepting_an_accent_records_nothing(self, bench):
        b = bench(languages=["fr"])
        tracker = _main_mod.tracker
        b.type("etre  ")
        assert b.text == "être "
        tracker.record_accept.assert_not_called()

    def test_a_real_swap_still_records(self, bench):
        b = bench(languages=["fr"])
        tracker = _main_mod.tracker
        b.type("ดนสกำพ  ")
        tracker.record_accept.assert_called_once_with("ดนสกำพ", "thai")

    def test_the_history_still_shows_accents(self, bench):
        b = bench(languages=["fr"])
        history = _main_mod.history
        b.type("etre  ")
        typed, suggested, mode, action = history.record.call_args[0]
        assert (typed, suggested, mode) == ("etre", "être", _main_mod.ACCENT_MODE)


class TestEnglishIsNotSelectable:
    def test_english_is_excluded_from_the_choices(self):
        class Backend:
            def availableLanguages(self):
                return ["en", "en_GB", "fr", "de"]

        checker = SpellChecker()
        checker._checker = Backend()
        assert checker.languages() == ["de", "en", "fr"]
        assert checker.selectable_languages() == ["de", "fr"]


class TestAllCapsIsNotAnAcronymOracle:
    """macOS calls every ALL-CAPS run correctly spelled — it reads them as
    acronyms — so "ZZZZZ" and "XQJKVW" are both "German" (checked against the
    real service, 2026-09-21). Taken at face value that made "QWERTY" a real
    German word and earned it a swap to "QWERTZ". The capitalised spelling is
    asked about instead, which is how German writes a word anyway."""

    class _Backend:
        def __init__(self):
            self.asked = []

        def availableLanguages(self):
            return ["de"]

        def checkSpellingOfString_startingAt_language_wrap_inSpellDocumentWithTag_wordCount_(
                self, word, start, lang, wrap, tag, count):
            self.asked.append(word)
            # Stands in for macOS: any all-caps run passes, "Zeit" is real.
            correct = (len(word) > 1 and word.isupper()) or word == "Zeit"
            return (MagicMock(length=0 if correct else len(word)), 1)

    def test_an_all_caps_nonword_is_not_known(self):
        checker = SpellChecker()
        checker._checker = backend = self._Backend()
        assert checker.knows("QWERTZ", "de") is False
        assert backend.asked == ["Qwertz"]     # never asked about the capitals

    def test_a_real_word_in_capitals_is_still_known(self):
        checker = SpellChecker()
        checker._checker = self._Backend()
        assert checker.knows("ZEIT", "de") is True

    def test_ordinary_case_is_untouched(self):
        checker = SpellChecker()
        checker._checker = backend = self._Backend()
        assert checker.knows("zeit", "de") is False
        assert backend.asked == ["zeit"]

    def test_a_single_capital_letter_is_not_rewritten(self):
        checker = SpellChecker()
        checker._checker = backend = self._Backend()
        checker.knows("A", "de")
        assert backend.asked == ["A"]

    def test_accents_come_back_for_a_word_typed_in_capitals(self):
        """`accented()` has to ask the same way `knows()` does. Against the
        real service, "GRUN" is answered with GRUS/BRUN/GRAN and never GRÜN,
        while "Grun" answers "Grün" at once (2026-09-21) — so the shouted
        word was quietly losing its accents."""

        class Backend:
            def __init__(self):
                self.asked = []

            def availableLanguages(self):
                return ["de"]

            def checkSpellingOfString_startingAt_language_wrap_inSpellDocumentWithTag_wordCount_(
                    self, word, start, lang, wrap, tag, count):
                return (MagicMock(length=len(word)), 1)   # always misspelled

            def guessesForWordRange_inString_language_inSpellDocumentWithTag_(
                    self, rng, word, lang, tag):
                self.asked.append(word)
                # Stands in for macOS: capitals get the acronym treatment.
                return ["Grün", "Grund"] if word == "Grun" else ["GRUS", "BRUN"]

        checker = SpellChecker()
        checker._checker = backend = Backend()
        assert checker.accented("GRUN", "de") == "GRÜN"   # shouted back
        assert backend.asked == ["Grun"]

    def test_an_ordinary_word_still_keeps_its_own_case(self):
        class Backend:
            def availableLanguages(self):
                return ["de"]

            def checkSpellingOfString_startingAt_language_wrap_inSpellDocumentWithTag_wordCount_(
                    self, word, start, lang, wrap, tag, count):
                return (MagicMock(length=len(word)), 1)

            def guessesForWordRange_inString_language_inSpellDocumentWithTag_(
                    self, rng, word, lang, tag):
                return ["Grün", "grün"]

        checker = SpellChecker()
        checker._checker = Backend()
        assert checker.accented("grun", "de") == "grün"


class TestPunctuationIsNotAWord:
    """macOS splits a string at punctuation and checks the pieces, so "c]t"
    is "c" + "t" and passes in French and German (real service, 2026-09-26).
    Those keys are Thai letters on Kedmanee — "c]t" is และ — and with fr+de
    on, 9,592 of 34,366 Thai words typed through a symbol key were blocked
    as "intentional foreign words" (72.1% → 99.3% recall with this guard)."""

    class _Backend:
        def __init__(self):
            self.asked = []

        def availableLanguages(self):
            return ["fr", "de"]

        def checkSpellingOfString_startingAt_language_wrap_inSpellDocumentWithTag_wordCount_(
                self, word, start, lang, wrap, tag, count):
            self.asked.append(word)
            return (MagicMock(length=0), 1)    # like macOS here: everything passes

    @pytest.mark.parametrize("keys", ["c]t", "lv[w]j", "l;", "9k-;k'", "g,d.", "abc1"])
    def test_a_run_with_symbol_keys_is_never_a_foreign_word(self, keys):
        checker = SpellChecker()
        checker._checker = backend = self._Backend()
        assert checker.knows(keys, "fr") is False
        assert backend.asked == []                 # macOS is not even asked

    def test_no_accent_is_looked_up_for_a_run_with_symbol_keys(self):
        checker = SpellChecker()
        checker._checker = backend = self._Backend()
        backend.guessesForWordRange_inString_language_inSpellDocumentWithTag_ = MagicMock()
        assert checker.accented("c]t", "fr") is None
        backend.guessesForWordRange_inString_language_inSpellDocumentWithTag_.assert_not_called()

    @pytest.mark.parametrize("word", ["c'est", "aujourd\u2019hui", "week-end", "Grün"])
    def test_apostrophes_and_hyphens_still_reach_macos(self, word):
        checker = SpellChecker()
        checker._checker = backend = self._Backend()
        assert checker.knows(word, "fr") is True
        assert backend.asked == [word]


class TestCacheIsBounded:
    def test_the_memo_does_not_grow_without_end(self):
        from lexicon import MAX_CACHED

        class Backend:
            def availableLanguages(self):
                return ["fr"]

            def checkSpellingOfString_startingAt_language_wrap_inSpellDocumentWithTag_wordCount_(
                    self, word, start, lang, wrap, tag, count):
                return (MagicMock(length=0), 1)

        checker = SpellChecker()
        checker._checker = Backend()
        for i in range(MAX_CACHED + 10):
            checker.knows("word%d" % i, "fr")
        assert len(checker._known) <= MAX_CACHED


class TestLanguagesReloadWithoutRestart:
    def test_the_poll_picks_up_a_language_added_by_the_cli(self, monkeypatch):
        monkeypatch.setattr(_main_mod, "_LANGS", [])
        monkeypatch.setattr(_main_mod, "_settings_mtime", 0.0)
        monkeypatch.setattr(_main_mod, "settings_mtime", lambda: 123.0)
        monkeypatch.setattr(_main_mod, "Settings",
                            lambda: MagicMock(languages=["fr"]))
        monkeypatch.setattr(_main_mod.personal, "reload_if_changed", lambda: False)
        monkeypatch.setattr(_main_mod, "callLater", MagicMock())
        # This machine's own input menu must not decide the answer.
        monkeypatch.setattr(_main_mod.inputsource, "enabled_sources", lambda: frozenset())
        forgotten = MagicMock()
        monkeypatch.setattr(_main_mod.spell, "forget", forgotten)
        _main_mod._poll_external_changes()
        assert _main_mod._LANGS == ["fr"]
        forgotten.assert_called_once()       # stale answers are dropped

    def test_an_unchanged_file_is_not_re_read(self, monkeypatch):
        monkeypatch.setattr(_main_mod, "_settings_mtime", 123.0)
        monkeypatch.setattr(_main_mod, "settings_mtime", lambda: 123.0)
        monkeypatch.setattr(_main_mod.personal, "reload_if_changed", lambda: False)
        monkeypatch.setattr(_main_mod, "callLater", MagicMock())
        # This machine's own input menu must not decide the answer.
        monkeypatch.setattr(_main_mod.inputsource, "enabled_sources", lambda: frozenset())
        settings = MagicMock()
        monkeypatch.setattr(_main_mod, "Settings", settings)
        _main_mod._poll_external_changes()
        settings.assert_not_called()
