"""
Is this a real word?

One place to ask, so the daemon, the personal dictionary and the other
languages all agree. English comes from /usr/share/dict/words; Thai from the
PyThaiNLP corpus in keyboard_map; French, German and anything else macOS has a
dictionary for come from NSSpellChecker.

NSSpellChecker is asked about single words only, it runs locally, and nothing
is stored — but it is macOS's spelling service, so the word does leave this
process. That is why it is only consulted for languages the user turned on.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

WORDS_FILE = "/usr/share/dict/words"
MIN_ENGLISH_LEN = 3

#: Spell-check guesses to look through when restoring accents.
MAX_GUESSES = 5

#: Words remembered per session. A daemon runs for weeks; without a cap the
#: memo would grow with every new word ever typed.
MAX_CACHED = 4000

#: What is worth asking macOS about: letters (callers pass typed ASCII keys)
#: joined by the apostrophe or hyphen of "c'est" or "week-end"; see
#: SpellChecker.knows.
_SPELLABLE = re.compile(r"[^\W\d_]+(?:['\u2019-][^\W\d_]+)*")


@lru_cache(maxsize=1)
def english_words() -> frozenset[str]:
    """Lower-cased system word list, or an empty set when it is missing."""
    try:
        with open(WORDS_FILE, encoding="utf-8") as fh:
            return frozenset(w.strip().lower() for w in fh if w.strip())
    except OSError:
        return frozenset()


def is_english_word(word: str, min_len: int = MIN_ENGLISH_LEN) -> bool:
    """True for a dictionary word of at least `min_len` characters."""
    return len(word) >= min_len and word.lower() in english_words()


def unaccented(word: str) -> str:
    """The word with its accents removed: "être" → "etre"."""
    return "".join(ch for ch in unicodedata.normalize("NFD", word)
                   if not unicodedata.combining(ch))


class SpellChecker:
    """macOS's dictionaries for languages that have no word list here.

    Answers are memoised: the daemon asks from inside the event-tap callback,
    where nothing may be slow. Measured on 2026-09-21: 0.15 ms per uncached
    word, far below the tap's budget, and nothing at all once cached.
    """

    def __init__(self) -> None:
        self._known: dict[tuple[str, str], bool] = {}
        self._checker = None
        self._unavailable = False

    def _backend(self):
        if self._checker is None and not self._unavailable:
            try:
                from AppKit import NSSpellChecker
                checker = NSSpellChecker.sharedSpellChecker()
                # Under mocked AppKit (tests) this is not a real checker.
                if not hasattr(checker, "availableLanguages"):
                    raise AttributeError("no spell checker")
                self._checker = checker
            except Exception:
                self._unavailable = True
        return self._checker

    def selectable_languages(self) -> list[str]:
        """Languages the user may turn on — every one macOS has except English.

        English must keep coming from /usr/share/dict/words: the spell checker
        accepts "df" and "vs", which would silently kill Direction B.
        """
        return [code for code in self.languages() if code != "en"]

    def languages(self) -> list[str]:
        """Language codes macOS can spell-check, as plain codes ("fr", "de")."""
        checker = self._backend()
        if checker is None:
            return []
        try:
            return sorted({str(code).split("_")[0] for code in checker.availableLanguages()})
        except Exception:
            return []

    def knows(self, word: str, lang: str) -> bool:
        """True when `word` is spelled correctly in `lang`.

        An ALL-CAPS run is asked about in its capitalised spelling instead:
        macOS reads all capitals as an acronym and calls every one of them
        correctly spelled — "ZZZZZ" and "XQJKVW" are both "German" — so its
        answer there means nothing. Measured 2026-09-21: it made "QWERTY"
        look like a real German word and earned it a swap to "QWERTZ".
        A word genuinely written in capitals is unaffected, since German
        capitalises its nouns anyway ("ZEIT" is asked as "Zeit").

        Nor is anything but letters, an apostrophe or a hyphen: macOS splits
        a string at other punctuation and checks each piece, so "c]t" passes
        as "c" + "t" in French and German. Those keys are Thai letters on
        Kedmanee (] is ล), so "c]t" is และ typed on the wrong layout
        (reported 2026-09-26: และ needed adding to My Words by hand).
        """
        if not _SPELLABLE.fullmatch(word):
            return False
        if len(word) > 1 and word.isupper():
            word = word.capitalize()
        key = (word, lang)
        cached = self._known.get(key)
        if cached is not None:
            return cached
        checker = self._backend()
        answer = False
        if checker is not None and word:
            try:
                found = checker.checkSpellingOfString_startingAt_language_wrap_inSpellDocumentWithTag_wordCount_(
                    word, 0, lang, False, 0, None)
                answer = found[0].length == 0
            except Exception:
                answer = False
        if len(self._known) >= MAX_CACHED:
            self._known.clear()
        self._known[key] = answer
        return answer

    def accented(self, word: str, lang: str) -> str | None:
        """The same word with its accents put back ("etre" → "être"), or None.

        Only a word that is actually misspelled gets a suggestion, and only
        when a guess is the very same letters with accents added — "schon" is
        a German word of its own, so it is never turned into "schön", and
        "uber" never becomes "aber".
        """
        checker = self._backend()
        if (checker is None or not _SPELLABLE.fullmatch(word)
                or self.knows(word, lang)):
            return None
        # Guesses have the same acronym blindness knows() has: asked about
        # "GRUN", macOS answers GRUS/BRUN/GRAN and never GRÜN, while "Grun"
        # answers "Grün" straight away (checked against the real service,
        # 2026-09-21). So a shouted word is asked about in its capitalised
        # spelling and the answer is shouted back.
        shouted = len(word) > 1 and word.isupper()
        query = word.capitalize() if shouted else word
        try:
            guesses = checker.guessesForWordRange_inString_language_inSpellDocumentWithTag_(
                (0, len(query)), query, lang, 0) or []
        except Exception:
            return None
        matches = [str(guess) for guess in list(guesses)[:MAX_GUESSES]
                   if unaccented(str(guess)).lower() == query.lower()
                   and str(guess).lower() != query.lower()]
        if not matches:
            return None
        # Prefer the guess whose case matches what was typed (über over Über).
        best = matches[0]
        for guess in matches:
            if guess.islower() == query.islower():
                best = guess
                break
        return best.upper() if shouted else best

    def forget(self) -> None:
        """Drop the cache (tests, and a language being turned off)."""
        self._known.clear()


spell = SpellChecker()
