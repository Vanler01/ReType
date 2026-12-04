"""
pairs.py — the EN↔TH pair's suggestion policy, and the framework a second
pair (German QWERTZ, v0.7) plugs into without touching this one's numbers.

`Side`/`Pair` describe a pair generically (v0.7 plan §2.5). `en_th` holds the
exact Direction A/B policy that shipped through v0.6.5 — moved out of
main.py's `_get_suggestion` unchanged, so main.py's own copy can shrink to a
dispatcher: try `en_th` first, fall through to a second pair only when this
one has nothing to say. The keyboard table itself stays in keyboard_map.py;
this module only refers to it.

`_LANGS` (which extra Latin languages the user turned on) is not owned here:
main.py also uses it for accent-restoration, unrelated to any pair's
suggestion policy, so main.py keeps the one copy and passes it in.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from keyboard_map import (
    EN_TO_THAI,
    FRENCH_PC_TO_US,
    FRENCH_TO_US,
    GERMAN_TO_US,
    ITALIAN_PRO_TO_US,
    ITALIAN_TO_US,
    US_TO_FRENCH,
    US_TO_FRENCH_PC,
    US_TO_GERMAN,
    US_TO_ITALIAN,
    US_TO_ITALIAN_PRO,
    english_to_thai,
    is_all_en_mappable,
    is_all_mappable,
    is_common_thai_word,
    is_valid_thai_word,
    thai_to_english,
)
from lexicon import english_words, spell
from personal import personal
from updater import load_en_internet_cache, tracker


@dataclass(frozen=True)
class Side:
    code: str                    # "en" | "th" | "de" — central vocabulary
    sources: frozenset[str]      # TIS input-source ids
    writes_spaces: bool          # Thai False, Latin True
    min_len: int


@dataclass(frozen=True)
class Pair:
    id: str                      # "en-th" | "en-de"
    a: Side
    b: Side
    table: dict[str, str]
    policy: Callable[..., str | None]
    mixed: bool                  # cross-script words usable for this pair?
    default_on: bool


# ── en-th policy (v0.6.0 logic — moved from main._get_suggestion, unchanged) ──

_WORDS: frozenset[str] = english_words()

_EN_INTERNET: frozenset[str] = frozenset([
    # Gaming / chat abbreviations not in standard dictionaries
    "wp","gg","gl","ez","ff","nt","ty","gj","gg","ez",
    "dm","pm","rt","np","rn","irl","afk","brb","ttyl",
    "omg","wtf","lol","lmao","rofl","smh","ikr","nvm",
    "thx","plz","pls","hbu","wbu","hmu","tbh","ngl",
    "idk","imo","fyi","btw","asap","eta","faq","tbd",
    "aka","diy","atm","imo","imho","tl","dr","tldr",
    # Number + unit tokens: with the number row mapped, "8k" is ค+า = คา.
    "1k","2k","4k","5k","8k","9k","10k","2d","3d","4g","5g","mp3","mp4","720p","1080p",
    # Letter + digit tokens that land on common Thai words: i5 → รถ, g8 → เค.
    "i3","i5","i7","i9","g8",
])

_EN_CACHED: frozenset[str] = load_en_internet_cache()


def _is_real_english_word(word: str) -> bool:
    """Direction A output check: must be ≥3 chars and in the dictionary."""
    return len(word) >= 3 and word.lower() in _WORDS


def _is_intentional_english(word: str, langs: list[str], thai: str = "") -> bool:
    """Direction B input check: is the typed Latin text likely intentional?

    Dictionary words at any length, the built-in and cached abbreviations, the
    user's own words, and — for languages they turned on — anything macOS can
    spell. German capitalises its nouns, so both spellings are tried.

    `thai` is what the same keys read as Thai, and it is the counterweight to
    that last signal. macOS's French and German dictionaries accept a third of
    all two-letter runs (fr 202/676, de 177/676, measured 2026-09-21) and a
    good share of longer ones, so "macOS can spell it" is a far weaker claim
    than a dictionary hit — on its own it silently cost Direction B most of
    its reach the moment any language was turned on: Thai recall 96.6% → 56.6%
    with French alone, 56.1% with French and German. A Thai reading that is a
    real *common* word (the same TNC bar a two-key suggestion must already
    clear) is the stronger of the two signals and wins; everything else still
    defers to the foreign dictionary. Restores 93.1% with both languages on,
    while flagging fewer real French/German words than having them off at all
    (17.32 vs 25.97 per 1000, bench_fp.py's own 231-word list).

    Four two-letter words are the known cost, all of them cases where a real
    foreign word and a common Thai word are typed with the same two keys:
    fr "il" → รส, fr "ri" → พร, de "ob" → นิ, de "zu" → ผี. Making the
    counterweight skip two-key runs removes all four, and costs 12 points of
    Thai recall (93.1% → 81.0%) doing it — two-key Thai words are ordinary
    typing, so the four stay, and the usual remedy applies to them: two
    dismissals and UserTracker never offers that word again."""
    w = word.lower()
    if (w in _WORDS or w in _EN_INTERNET or w in _EN_CACHED
            or w in personal.latin_words):
        return True
    if not any(spell.knows(word, lang) or spell.knows(word.capitalize(), lang)
               for lang in langs):
        return False
    return not (thai and is_valid_thai_word(thai) and is_common_thai_word(thai))


def _plausible_english_case(word: str) -> bool:
    """Direction A output check: only casing a person types on purpose —
    "folder", "Folder" or "FOLDER". The Shift layer now maps Thai characters to
    capitals, so a stray mixed-case result ("fOlDer") means a Thai word, not a
    mistyped English one."""
    return word.islower() or word.isupper() or (word[0].isupper() and word[1:].islower())


def _has_letter_key(word: str) -> bool:
    """Direction B input check: at least one A–Z key. A run of number-row keys
    ("2024", "85") is a number, even though 8 → ค and 5 → ถ on Kedmanee."""
    return any("a" <= c.lower() <= "z" for c in word)


#: Shortest run of keys worth reading as several Thai words run together.
#: Until v0.7.1 only runs longer than 10 keys were tried, so everyday short
#: phrases never were: "0t;jkwx" (จะว่าไป, 7 keys) and ";yoouh0t" (วันนี้จะ,
#: 8) came back as nothing (Blanc, 2026-09-27). Measured on 3,000 phrases of
#: 2–3 common words (4–10 keys) and 5,000 random typos: recall 0% → 99.2%,
#: typo false positives 0.8 → 2.0 per 1000, foreign-word false positives
#: unchanged; from 4 keys, 99.8% for 3.6 per 1000 — not worth it.
PHRASE_MIN_LEN = 5

#: A whole short sentence typed on the wrong layout, not just one bigger
#: word: long enough for real casual typing, short enough to bound the
#: tokenizer's cost and keep the search space small (v0.7, Blanc typed
#: "วันนี้จะไปกินหมาล่า" — 19 characters — with none of it recognised
#: because the old cap stopped at 10).
MAX_PHRASE_LEN = 40


def _valid_thai_phrase(thai: str) -> str | None:
    """`thai` is not one dictionary word — is it several, run together?

    A run of English keys meant as a whole Thai phrase transliterates to one
    long string with no word boundaries (Thai is not written with spaces
    between words). pythainlp's tokenizer proposes where those boundaries
    are; the phrase is trusted back only if every piece is independently a
    real word — the same bar a lone two-character word must already clear —
    since a tokenizer can slice unrelated text into short pieces that
    happen to be words on their own.
    """
    from pythainlp.tokenize import word_tokenize
    pieces = word_tokenize(thai, keep_whitespace=False)
    if len(pieces) < 2:
        return None
    for piece in pieces:
        if not is_valid_thai_word(piece):
            return None
        if len(piece) == 2 and not is_common_thai_word(piece):
            return None
    return thai


class _EnThPolicy:
    """Namespace for the EN↔TH pair's suggestion policy."""

    @staticmethod
    def suggest(word: str, mode: str, langs: list[str],
                typed: str | None = None) -> str | None:
        """`word` is the keys as US would type them; `typed` is what actually
        reached the screen when another Latin layout was active ("c$t" on
        AZERTY for the keys "c]t"), and is what the user's intent, their
        exclusions and the foreign dictionaries are judged on (v0.7.1)."""
        typed = typed or word
        # The user's own words come first: "?ฟแแั" is not mappable Thai and
        # "Maccy" is in no dictionary, so every gate below would reject them.
        own = personal.lookup(word, mode)
        if own:
            return own

        if mode == "thai" and word in personal.thai_words:
            return None   # their own Thai word, typed as intended

        if mode == "thai" and is_all_mappable(word):
            if is_valid_thai_word(word):
                return None
            if word in tracker.th_exclusions:
                return None
            eng = thai_to_english(word)
            if (eng and eng.isalpha() and _plausible_english_case(eng)
                    and _is_real_english_word(eng)):
                return eng

        if mode == "en" and 2 <= len(word) <= MAX_PHRASE_LEN and is_all_en_mappable(word):
            if typed in tracker.en_exclusions:
                return None
            if not _has_letter_key(word):
                return None
            # The Thai reading is worked out first so the "intentional" check
            # can weigh it against a foreign dictionary's much weaker answer.
            thai = english_to_thai(word)
            if thai and not _is_intentional_english(typed, langs, thai):
                if is_valid_thai_word(thai):
                    # Two keys hit a real Thai word far too often by
                    # accident ("vs" → อห); only a common word is worth
                    # interrupting for.
                    if len(word) == 2 and not is_common_thai_word(thai):
                        return None
                    return thai
                if len(word) >= PHRASE_MIN_LEN:
                    phrase = _valid_thai_phrase(thai)
                    if phrase:
                        return phrase

        return None


en_th = _EnThPolicy()

# ── en-de policy (v0.7) ───────────────────────────────────────────────────────
# Unlike en-th, both sides are Latin script, so the buffer's script bucket
# ("en" — mixed.is_thai() says no) cannot say which direction to try; that is
# what _active_source is for (§2.6 of the v0.7 plan). Fires only when en_th
# has already answered None (§2.3) and the active input source belongs to
# this pair (main._decide).

#: No frequency data exists for this pair (unlike en-th's TNC-weighted 2-key
#: gate), so length substitutes: below this, a swap is more often noise than
#: signal. A short allow-list recovers the everyday German words that would
#: otherwise be blocked by it — the way en_th's _CHAT_WORDS-equivalent
#: allow-list recovers "ปะ"/"งง"/"ฮะ" under its own 2-key gate. The plan
#: (§2.6) names "zu"/"zum"/"zur"; "für" (bench_fp.py's recall_de sample,
#: 2026-09-21) is just as common and was missing purely because it is one
#: character short of the floor — added here for the same reason, not a
#: change of criteria.
DE_MIN_LEN = 4
DE_SHORT_ALLOW = frozenset({"zu", "zum", "zur", "für"})

#: Characters the German table adds that main.EN_TO_THAI's key set does not
#: cover — without these, a German-active buffer drops them and the word is
#: never seen whole (v0.7 plan §2.6, "dead key" paragraph: main.py's
#: existing `n == 0` check already keeps the two actual dead keys — "="
#: and keycode 10 — out on their own, so only the letters that DO send
#: Unicode need adding here). Eight in practice, not the nine keys in
#: US_TO_GERMAN: lowercase "z" is already an EN_TO_THAI key (ASCII), but
#: uppercase "Z" is not — Shift+Z types Kedmanee's "(" (an ASCII punctuation
#: mark, deliberately excluded from EN_TO_THAI, keyboard_map.py's own
#: comment on that table) — so "Z" genuinely needs to be here too, for
#: capitalised German nouns like "Zeit" (code review, 2026-09-21: this
#: comment previously undercounted it as five, ü/ö/ä/ß + capitals only).
DE_EXTRA_CHARS: frozenset[str] = frozenset(US_TO_GERMAN.values()) - frozenset(EN_TO_THAI)




@dataclass(frozen=True)
class Layout:
    """One foreign input source a Latin pair covers, with its key tables."""
    source: str                  # TIS id, "com.apple.keylayout.French"
    name: str                    # keyboard_map full-image name, "French"
    to_foreign: dict[str, str]   # US key → what this layout types there
    to_us: dict[str, str]        # the reverse


class _LatinPolicy:
    """A Latin↔Latin pair's suggestion policy: English QWERTY against one
    foreign layout (German since v0.7; French and Italian since v0.7.1, the
    German rules unchanged and parameterised).

    Both sides are Latin script, so the buffer's script bucket ("en") cannot
    say which way to swap; the active input source does. On a layout of this
    pair the user may have typed English with US muscle memory
    (`_meant_english`); on US/ABC they may have typed this language with its
    own layout's muscle memory (`_meant_foreign`). Fires only after en_th
    answered None (§2.3 of the v0.7 plan) — main._decide."""

    def __init__(self, code: str, layouts: tuple[Layout, ...], min_len: int,
                 short_allow: frozenset[str]) -> None:
        self.code = code
        self.layouts = layouts
        self._by_source = {layout.source: layout for layout in layouts}
        self.sources = frozenset(self._by_source)
        self.min_len = min_len
        self.short_allow = short_allow
        #: Characters these layouts type that main's buffer gate would
        #: otherwise drop — see DE_EXTRA_CHARS below for why each one counts.
        self.extra_chars = frozenset(
            c for layout in layouts for c in layout.to_foreign.values()) - frozenset(EN_TO_THAI)

    def layout_for(self, source: str | None) -> Layout | None:
        """This pair's layout for `source`, or None if it is not one of them."""
        return self._by_source.get(source) if source else None

    def suggest(self, word: str, active_source: str | None,
                preferred_source: str | None = None) -> str | None:
        """The swap for `word` typed while `active_source` is on, or None.
        `preferred_source` picks which of this pair's layouts the muscle
        memory comes from when US/ABC is active (French vs French-PC,
        Italian vs Italian-Pro) — the one the user last switched away from."""
        layout = self.layout_for(active_source)
        if layout is not None:
            return self._meant_english(word, layout)
        return self._meant_foreign(word, self.layout_for(preferred_source) or self.layouts[0])

    def _excluded(self, word: str) -> bool:
        # tracker learns the TYPED word (main._accept/_dismiss pass
        # _trigger_word_orig, which is what the person actually typed, not
        # the suggestion) — checking the swap instead meant this could never
        # match anything ever recorded (code-reviewer, 2026-09-21: dismissing
        # "yeit" twice populated de_exclusions with "yeit", but the guard was
        # checking whether "zeit" was excluded).
        return word in getattr(tracker, "%s_exclusions" % self.code)

    def _meant_english(self, word: str, layout: Layout) -> str | None:
        """This pair's layout active; typed with US muscle memory
        ("zes" → "yes" on German, "zhat" → "what" on AZERTY)."""
        if spell.knows(word, self.code) or spell.knows(word.capitalize(), self.code):
            return None   # already a real word of this language, typed as intended
        # …and already a real English word (or a known abbreviation) is just
        # as much "typed as intended" — a foreign layout does not stop anyone
        # typing English on it. Without this, the mirror of _meant_foreign's
        # own first guard, what is already on screen loses to a swap of it
        # whenever both are words: "zed" (the editor Blanc uses) was offered
        # "yed", and "plz" was offered "ply" (measured over this repo's own
        # prose, 2026-09-21).
        wl = word.lower()
        if (wl in _WORDS or wl in _EN_INTERNET or wl in _EN_CACHED
                or wl in personal.latin_words):
            return None
        swapped = "".join(layout.to_us.get(c, c) for c in word)
        if swapped == word:
            return None   # no key this pair swaps — nothing to offer
        if self._excluded(word):
            return None
        # English's own dictionary is a strong, curated signal (unlike
        # NSSpellChecker's answers, which accept many compounds — §2.8's
        # fp_de_names is exactly this risk on the other side), so the English
        # direction keeps _is_real_english_word's existing 3-char floor
        # instead of min_len: "zes" → "yes" must recover (v0.7 plan §2.9's own
        # test list), and dictionary membership is already the
        # false-positive guard a length floor would otherwise be for.
        if not (_is_real_english_word(swapped) and _plausible_english_case(swapped)):
            return None
        return swapped

    def _meant_foreign(self, word: str, layout: Layout) -> str | None:
        """US active; typed with this layout's muscle memory
        ("yu" → "zu" for QWERTZ, "qvec" → "avec" for AZERTY)."""
        wl = word.lower()
        if (wl in _WORDS or wl in _EN_INTERNET or wl in _EN_CACHED
                or wl in personal.latin_words):
            return None   # already a real word (or common abbreviation) as typed
        if not any(c.isalpha() for c in word):
            # AZERTY types à é è ç on the number row, so "0" alone would read
            # as "à" and every number would be offered a French word.
            return None
        swapped = "".join(layout.to_foreign.get(c, c) for c in word)
        if swapped == word:
            return None
        if len(swapped) < self.min_len and swapped.lower() not in self.short_allow:
            return None
        if self._excluded(word):
            return None
        if not _plausible_english_case(swapped):
            return None
        # German capitalises every noun, so the word actually in the
        # dictionary may not be the case the swap produced verbatim — return
        # whichever form the spell checker recognises, not the typed case
        # blindly reapplied ("m'dchen" must offer "Mädchen", not "mädchen",
        # which is not a word). _plausible_english_case above already turned
        # away anything typed in an implausible shape to begin with.
        if spell.knows(swapped, self.code):
            return swapped
        capitalized = swapped.capitalize()
        if spell.knows(capitalized, self.code):
            return capitalized
        return None


#: Everyday French and Italian words below the length floor, recovered the
#: same way DE_SHORT_ALLOW recovers "zu": each one needs a swapped key (a/q,
#: z/w, m, or an accent on the number row / punctuation keys), and is common
#: enough that blocking it costs more than the rare false alarm.
FR_SHORT_ALLOW = frozenset({"la", "ma", "ta", "sa", "va", "ça", "qui", "que", "moi",
                            "mon", "mes", "mai", "été", "où"})
IT_SHORT_ALLOW = frozenset({"ma", "mi", "me", "mai", "più", "già", "può", "così", "né",
                            "sì", "cioè"})

# ── Registry ────────────────────────────────────────────────────────────────
# TIS input-source ids confirmed on this machine, 2026-09-21 (§2.2 of the v0.7
# plan). "US" is included alongside "ABC" since not every Mac's English layout
# reports the same id.
_EN_SOURCES = frozenset({"com.apple.keylayout.US", "com.apple.keylayout.ABC"})
_TH_SOURCES = frozenset({"com.apple.keylayout.Thai"})
DE_SOURCES = frozenset({"com.apple.keylayout.German"})

en_de = _LatinPolicy("de", (Layout("com.apple.keylayout.German", "German",
                                   US_TO_GERMAN, GERMAN_TO_US),),
                     DE_MIN_LEN, DE_SHORT_ALLOW)
en_fr = _LatinPolicy("fr", (Layout("com.apple.keylayout.French", "French",
                                   US_TO_FRENCH, FRENCH_TO_US),
                            Layout("com.apple.keylayout.French-PC", "French-PC",
                                   US_TO_FRENCH_PC, FRENCH_PC_TO_US)),
                     DE_MIN_LEN, FR_SHORT_ALLOW)
en_it = _LatinPolicy("it", (Layout("com.apple.keylayout.Italian", "Italian",
                                   US_TO_ITALIAN, ITALIAN_TO_US),
                            Layout("com.apple.keylayout.Italian-Pro", "Italian-Pro",
                                   US_TO_ITALIAN_PRO, ITALIAN_PRO_TO_US)),
                     DE_MIN_LEN, IT_SHORT_ALLOW)

EN_TH = Pair(
    id="en-th",
    a=Side(code="en", sources=_EN_SOURCES, writes_spaces=True, min_len=2),
    b=Side(code="th", sources=_TH_SOURCES, writes_spaces=False, min_len=2),
    table=EN_TO_THAI,
    policy=en_th.suggest,
    mixed=True,
    default_on=True,
)

EN_DE = Pair(
    id="en-de",
    a=Side(code="en", sources=_EN_SOURCES, writes_spaces=True, min_len=DE_MIN_LEN),
    b=Side(code="de", sources=DE_SOURCES, writes_spaces=True, min_len=DE_MIN_LEN),
    table=US_TO_GERMAN,
    policy=en_de.suggest,
    # Cross-script words (v0.5.0) stamp each buffer character as Thai or
    # Latin script; en-de is Latin↔Latin, so every character in a run looks
    # like the same script and mixed.candidates() cannot tell where the
    # layout actually switched (v0.7 plan §2.7) — v0.8 territory.
    mixed=False,
    # Expected to fail fp_de_names until measured (§2.8: NSSpellChecker's
    # German answers accept many compounds) — off until a real number says
    # otherwise. Turn on with: retype --pair enable en-de
    default_on=False,
)

EN_FR = Pair(
    id="en-fr",
    a=Side(code="en", sources=_EN_SOURCES, writes_spaces=True, min_len=DE_MIN_LEN),
    b=Side(code="fr", sources=en_fr.sources, writes_spaces=True, min_len=DE_MIN_LEN),
    table=US_TO_FRENCH,
    policy=en_fr.suggest,
    mixed=False,         # Latin↔Latin, as EN_DE
    default_on=False,    # on by hand, or by having the layout (main._pair_enabled)
)

EN_IT = Pair(
    id="en-it",
    a=Side(code="en", sources=_EN_SOURCES, writes_spaces=True, min_len=DE_MIN_LEN),
    b=Side(code="it", sources=en_it.sources, writes_spaces=True, min_len=DE_MIN_LEN),
    table=US_TO_ITALIAN,
    policy=en_it.suggest,
    mixed=False,
    default_on=False,
)

#: Each Latin pair's policy object, by pair id.
LATIN_POLICIES: dict[str, _LatinPolicy] = {"en-de": en_de, "en-fr": en_fr, "en-it": en_it}

#: Active pairs, in priority order — a source id present in more than one pair
#: (the English side is shared with every future Latin pair) resolves to the
#: first match.
PAIRS: list[Pair] = [EN_TH, EN_DE, EN_FR, EN_IT]


def foreign_layout(source_id: str | None) -> Layout | None:
    """The Latin layout `source_id` is (German, French, Italian…), whether or
    not its pair is on — en-th reads keys through it either way."""
    for policy in LATIN_POLICIES.values():
        layout = policy.layout_for(source_id)
        if layout is not None:
            return layout
    return None


def pair_for_source(source_id: str | None) -> Pair | None:
    """Which pair (if any) has `source_id` on either side."""
    if source_id is None:
        return None
    for pair in PAIRS:
        if source_id in pair.a.sources or source_id in pair.b.sources:
            return pair
    return None


#: Whether the text a suggestion produces is written with spaces between
#: words, keyed by the main.py script-detection mode that triggered it — not
#: the mode's own input script, but what it *suggests*. Thai input ("thai")
#: suggests English (spaced); English-keys-meant-Thai input ("en") suggests
#: Thai (not spaced). Every language works differently here (a future German
#: or French pair suggests its own Latin script back, still spaced), so
#: main.py's accept step must always look this up rather than assume "add a
#: space" — that assumption is what put a space in the middle of a Thai
#: sentence typed on the wrong layout (Blanc, 2026-09-21).
#: "de" is en-de's own record-mode tag (main._decide), distinct from the "en"
#: script bucket both of en-de's directions type in — needed so a dismissed
#: German-pair suggestion learns into tracker.de_exclusions, never en_th's
#: en_exclusions (main.py's _accept/_dismiss look this dict up by the same
#: tag they pass to UserTracker).
OUTPUT_WRITES_SPACES: dict[str, bool] = {
    "thai": EN_TH.a.writes_spaces,   # → English
    "en": EN_TH.b.writes_spaces,     # → Thai
    "de": True,                      # → English or German, both spaced
    "fr": True,                      # → English or French
    "it": True,                      # → English or Italian
}
