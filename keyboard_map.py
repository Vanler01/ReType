"""
Thai Kedmanee keyboard layout ↔ QWERTY — bidirectional word-swap.

Direction A: Thai chars accidentally typed → map to English word
Direction B: English chars accidentally typed → map to Thai word

Thai word validation uses PyThaiNLP corpus (62k words) when available,
falling back to a structural consonant/vowel check otherwise.
"""
import unicodedata


# ── Layout table ─────────────────────────────────────────────────────────────

EN_TO_THAI: dict[str, str] = {
    "q": "ๆ", "w": "ไ", "e": "ำ", "r": "พ", "t": "ะ",
    "y": "ั",  "u": "ี",  "i": "ร", "o": "น", "p": "ย",
    "[": "บ", "]": "ล", "\\": "ฃ",
    "a": "ฟ", "s": "ห", "d": "ก", "f": "ด", "g": "เ",
    "h": "้",  "j": "่",  "k": "า", "l": "ส", ";": "ว",
    "'": "ง",
    "z": "ผ", "x": "ป", "c": "แ", "v": "อ", "b": "ิ",
    "n": "ื",  "m": "ท", ",": "ม", ".": "ใ", "/": "ฝ",
    # Number row. Only keys that type a Thai character: 2 → "/" and 3 → "_"
    # are ASCII on this layout, so they stay out.
    "1": "ๅ", "4": "ภ", "5": "ถ", "6": "ุ", "7": "ึ",
    "8": "ค", "9": "ต", "0": "จ", "-": "ข", "=": "ช",
    # Shift layer — the key character is what macOS delivers with Shift held.
    # Shifted keys that type ASCII, Thai digits (๐–๙) or ฿ are left out.
    "^": "ู",
    "E": "ฎ", "R": "ฑ", "T": "ธ", "Y": "ํ", "U": "๊",
    "I": "ณ", "O": "ฯ", "P": "ญ", "{": "ฐ", "|": "ฅ",
    "A": "ฤ", "S": "ฆ", "D": "ฏ", "F": "โ", "G": "ฌ",
    "H": "็", "J": "๋", "K": "ษ", "L": "ศ", ":": "ซ",
    "C": "ฉ", "V": "ฮ", "B": "ฺ", "N": "์", "<": "ฒ",
    ">": "ฬ", "?": "ฦ",
}
# Every pair above was checked on 2026-09-19 against the installed macOS "Thai"
# (Kedmanee) input source with UCKeyTranslate, unshifted and shifted.

def reverse(table: dict[str, str]) -> tuple[dict[str, str], list[tuple[str, str, str]]]:
    """Invert a key→char table, reporting collisions instead of raising.

    A layout with dead keys can send the same character for two different
    keys — Kedmanee Thai has none today, but a Latin layout added later
    (v0.7's German QWERTZ) can. An `assert` at import time would take the
    whole daemon down over one bad key; `main` logs the collisions once
    instead. The first key seen for a character wins the reverse mapping.
    Each collision is reported as (char, kept_key, lost_key).
    """
    reversed_table: dict[str, str] = {}
    collisions: list[tuple[str, str, str]] = []
    for key, char in table.items():
        if char in reversed_table:
            collisions.append((char, reversed_table[char], key))
        else:
            reversed_table[char] = key
    return reversed_table, collisions


THAI_TO_EN, EN_TO_THAI_COLLISIONS = reverse(EN_TO_THAI)


# ── Full layout image ─────────────────────────────────────────────────────────
# Every printable QWERTY key → what the Thai layout types, including the keys
# whose Thai output is ASCII (Shift+M → "?"), a Thai digit (Shift+Q → "๐") or a
# currency sign (Shift+7 → "฿"). EN_TO_THAI above is the subset that types a
# Thai letter or mark, and stays the source of truth for both directions.
#
# Generated from the installed macOS "Thai" input source with
# `python3 tools/dump_layout.py --python`; tests/test_keyboard_map.py re-runs
# that comparison whenever the layout is installed.
#
# Used to compute the layout image of a word the user adds to their personal
# dictionary ("Maccy" → "?ฟแแั"). FULL_TO_EN is its reverse: unlike THAI_TO_EN
# it is ambiguous for plain text — several outputs are ASCII punctuation that is
# also its own US key — so decode with it only where a dictionary check follows.
KEDMANEE_FULL: dict[str, str] = {
    '`': '-', '~': '%', '1': 'ๅ', '!': '+', '2': '/', '@': '๑', '3': '_', '#': '๒', '4': 'ภ',
    '$': '๓', '5': 'ถ', '%': '๔', '6': 'ุ', '^': 'ู', '7': 'ึ', '&': '฿', '8': 'ค', '*': '๕',
    '9': 'ต', '(': '๖', '0': 'จ', ')': '๗', '-': 'ข', '_': '๘', '=': 'ช', '+': '๙', 'q': 'ๆ',
    'Q': '๐', 'w': 'ไ', 'W': '"', 'e': 'ำ', 'E': 'ฎ', 'r': 'พ', 'R': 'ฑ', 't': 'ะ', 'T': 'ธ',
    'y': 'ั', 'Y': 'ํ', 'u': 'ี', 'U': '๊', 'i': 'ร', 'I': 'ณ', 'o': 'น', 'O': 'ฯ', 'p': 'ย',
    'P': 'ญ', '[': 'บ', '{': 'ฐ', ']': 'ล', '}': ',', '\\': 'ฃ', '|': 'ฅ', 'a': 'ฟ', 'A': 'ฤ',
    's': 'ห', 'S': 'ฆ', 'd': 'ก', 'D': 'ฏ', 'f': 'ด', 'F': 'โ', 'g': 'เ', 'G': 'ฌ', 'h': '้',
    'H': '็', 'j': '่', 'J': '๋', 'k': 'า', 'K': 'ษ', 'l': 'ส', 'L': 'ศ', ';': 'ว', ':': 'ซ',
    "'": 'ง', '"': '.', 'z': 'ผ', 'Z': '(', 'x': 'ป', 'X': ')', 'c': 'แ', 'C': 'ฉ', 'v': 'อ',
    'V': 'ฮ', 'b': 'ิ', 'B': 'ฺ', 'n': 'ื', 'N': '์', 'm': 'ท', 'M': '?', ',': 'ม', '<': 'ฒ',
    '.': 'ใ', '>': 'ฬ', '/': 'ฝ', '?': 'ฦ',
}

FULL_TO_EN, FULL_TO_EN_COLLISIONS = reverse(KEDMANEE_FULL)


# ── German QWERTZ ↔ US QWERTY (v0.7) ─────────────────────────────────────────
# German and US share 84 of 94 keys; of the 10 that differ, one pair (the ISO
# key) is punctuation and one (the "=" key) is a dead accent key on German —
# neither types a character on its own, so pairs.reverse() already leaves them
# out of a full dump. The 11 below are the ones that actually matter for a
# swap: every key that differs AND produces a letter — y and z swap in BOTH
# directions (this table is keyed by "what the US layout types at this key",
# so both the y-key and the z-key need their own entry; a v0.7.0-step-3
# version of this table had only "y"→"z", found missing its "z"→"y" other
# half while wiring pairs.en_de's policy against it — recall_de's own test
# words never happened to need it, which is why bench_fp.py didn't catch it
# either, 2026-09-21).
#
# Generated from the installed macOS "German" input source with
# `python3 tools/dump_layout.py --source com.apple.keylayout.German --python`
# (present on this system even though German is not an enabled input source —
# TISCreateInputSourceList(showAll=True) sees every installed layout).
# Checked on this machine, 2026-09-21.
US_TO_GERMAN: dict[str, str] = {
    "y": "z", "Y": "Z", "z": "y", "Z": "Y",
    "[": "ü", "{": "Ü",
    ";": "ö", ":": "Ö",
    "'": "ä", '"': "Ä",
    "-": "ß",
}
GERMAN_TO_US, GERMAN_TO_US_COLLISIONS = reverse(US_TO_GERMAN)

# ── Other Latin layouts: full images + their letter swaps (v0.7.1) ───────────
# Every printable key → what the layout types, keyed by what US types at that
# key (the same shape as KEDMANEE_FULL). Generated on this machine,
# 2026-09-26, with
#   python3 tools/dump_layout.py --source com.apple.keylayout.<Name> --python
# and re-checked by tests/test_keyboard_map.py whenever the layout is
# installed. Dead keys (French ^ and ¨, German ´) type nothing on their own,
# so they are absent — a word typed through one is out of reach, as for
# German since v0.7.0.
#
# Two uses:
# - latin_swaps() of a full image is a pair's own table: the keys that differ
#   AND put a letter on at least one side. That rule, applied to GERMAN_FULL,
#   gives exactly the hand-checked US_TO_GERMAN above.
# - to_us_keys() turns what was typed on one of these layouts back into the US
#   keys pressed, so en-th can still read Kedmanee from it: "c]t" pressed on
#   AZERTY arrives as "c$t", and is still และ.

GERMAN_FULL: dict[str, str] = {
    '`': '<', '~': '>', '1': '1', '!': '!', '2': '2', '@': '"', '3': '3', '#': '§', '4': '4',
    '$': '$', '5': '5', '%': '%', '6': '6', '^': '&', '7': '7', '&': '/', '8': '8', '*': '(',
    '9': '9', '(': ')', '0': '0', ')': '=', '-': 'ß', '_': '?', 'q': 'q', 'Q': 'Q', 'w': 'w',
    'W': 'W', 'e': 'e', 'E': 'E', 'r': 'r', 'R': 'R', 't': 't', 'T': 'T', 'y': 'z', 'Y': 'Z',
    'u': 'u', 'U': 'U', 'i': 'i', 'I': 'I', 'o': 'o', 'O': 'O', 'p': 'p', 'P': 'P', '[': 'ü',
    '{': 'Ü', ']': '+', '}': '*', '\\': '#', '|': "'", 'a': 'a', 'A': 'A', 's': 's', 'S': 'S',
    'd': 'd', 'D': 'D', 'f': 'f', 'F': 'F', 'g': 'g', 'G': 'G', 'h': 'h', 'H': 'H', 'j': 'j',
    'J': 'J', 'k': 'k', 'K': 'K', 'l': 'l', 'L': 'L', ';': 'ö', ':': 'Ö', "'": 'ä', '"': 'Ä',
    'z': 'y', 'Z': 'Y', 'x': 'x', 'X': 'X', 'c': 'c', 'C': 'C', 'v': 'v', 'V': 'V', 'b': 'b',
    'B': 'B', 'n': 'n', 'N': 'N', 'm': 'm', 'M': 'M', ',': ',', '<': ';', '.': '.', '>': ':',
    '/': '-', '?': '_', '±': '°',
}

FRENCH_FULL: dict[str, str] = {
    '`': '<', '~': '>', '1': '&', '!': '1', '2': 'é', '@': '2', '3': '"', '#': '3', '4': "'",
    '$': '4', '5': '(', '%': '5', '6': '§', '^': '6', '7': 'è', '&': '7', '8': '!', '*': '8',
    '9': 'ç', '(': '9', '0': 'à', ')': '0', '-': ')', '_': '°', '=': '-', '+': '_', 'q': 'a',
    'Q': 'A', 'w': 'z', 'W': 'Z', 'e': 'e', 'E': 'E', 'r': 'r', 'R': 'R', 't': 't', 'T': 'T',
    'y': 'y', 'Y': 'Y', 'u': 'u', 'U': 'U', 'i': 'i', 'I': 'I', 'o': 'o', 'O': 'O', 'p': 'p',
    'P': 'P', ']': '$', '}': '*', '|': '£', 'a': 'q', 'A': 'Q', 's': 's', 'S': 'S', 'd': 'd',
    'D': 'D', 'f': 'f', 'F': 'F', 'g': 'g', 'G': 'G', 'h': 'h', 'H': 'H', 'j': 'j', 'J': 'J',
    'k': 'k', 'K': 'K', 'l': 'l', 'L': 'L', ';': 'm', ':': 'M', "'": 'ù', '"': '%', 'z': 'w',
    'Z': 'W', 'x': 'x', 'X': 'X', 'c': 'c', 'C': 'C', 'v': 'v', 'V': 'V', 'b': 'b', 'B': 'B',
    'n': 'n', 'N': 'N', 'm': ',', 'M': '?', ',': ';', '<': '.', '.': ':', '>': '/', '/': '=',
    '?': '+', '§': '@', '±': '#',
}

FRENCH_PC_FULL: dict[str, str] = {
    '`': '<', '~': '>', '1': '&', '!': '1', '2': 'é', '@': '2', '3': '"', '#': '3', '4': "'",
    '$': '4', '5': '(', '%': '5', '6': '-', '^': '6', '7': 'è', '&': '7', '8': '_', '*': '8',
    '9': 'ç', '(': '9', '0': 'à', ')': '0', '-': ')', '_': '°', '=': '=', '+': '+', 'q': 'a',
    'Q': 'A', 'w': 'z', 'W': 'Z', 'e': 'e', 'E': 'E', 'r': 'r', 'R': 'R', 't': 't', 'T': 'T',
    'y': 'y', 'Y': 'Y', 'u': 'u', 'U': 'U', 'i': 'i', 'I': 'I', 'o': 'o', 'O': 'O', 'p': 'p',
    'P': 'P', ']': '$', '}': '£', '\\': '*', '|': 'μ', 'a': 'q', 'A': 'Q', 's': 's', 'S': 'S',
    'd': 'd', 'D': 'D', 'f': 'f', 'F': 'F', 'g': 'g', 'G': 'G', 'h': 'h', 'H': 'H', 'j': 'j',
    'J': 'J', 'k': 'k', 'K': 'K', 'l': 'l', 'L': 'L', ';': 'm', ':': 'M', "'": 'ù', '"': '%',
    'z': 'w', 'Z': 'W', 'x': 'x', 'X': 'X', 'c': 'c', 'C': 'C', 'v': 'v', 'V': 'V', 'b': 'b',
    'B': 'B', 'n': 'n', 'N': 'N', 'm': ',', 'M': '?', ',': ';', '<': '.', '.': ':', '>': '/',
    '/': '!', '?': '§', '§': '²', '±': '>',
}

ITALIAN_FULL: dict[str, str] = {
    '`': '<', '~': '>', '1': '&', '!': '1', '2': '"', '@': '2', '3': "'", '#': '3', '4': '(',
    '$': '4', '5': 'ç', '%': '5', '6': 'è', '^': '6', '7': ')', '&': '7', '8': '£', '*': '8',
    '9': 'à', '(': '9', '0': 'é', ')': '0', '-': '-', '_': '_', '=': '=', '+': '+', 'q': 'q',
    'Q': 'Q', 'w': 'z', 'W': 'Z', 'e': 'e', 'E': 'E', 'r': 'r', 'R': 'R', 't': 't', 'T': 'T',
    'y': 'y', 'Y': 'Y', 'u': 'u', 'U': 'U', 'i': 'i', 'I': 'I', 'o': 'o', 'O': 'O', 'p': 'p',
    'P': 'P', '[': 'ì', ']': '$', '}': '*', '\\': '§', '|': '°', 'a': 'a', 'A': 'A', 's': 's',
    'S': 'S', 'd': 'd', 'D': 'D', 'f': 'f', 'F': 'F', 'g': 'g', 'G': 'G', 'h': 'h', 'H': 'H',
    'j': 'j', 'J': 'J', 'k': 'k', 'K': 'K', 'l': 'l', 'L': 'L', ';': 'm', ':': 'M', "'": 'ù',
    '"': '%', 'z': 'w', 'Z': 'W', 'x': 'x', 'X': 'X', 'c': 'c', 'C': 'C', 'v': 'v', 'V': 'V',
    'b': 'b', 'B': 'B', 'n': 'n', 'N': 'N', 'm': ',', 'M': '?', ',': ';', '<': '.', '.': ':',
    '>': '/', '/': 'ò', '?': '!', '§': '@', '±': '#',
}

ITALIAN_PRO_FULL: dict[str, str] = {
    '`': '<', '~': '>', '1': '1', '!': '!', '2': '2', '@': '"', '3': '3', '#': '£', '4': '4',
    '$': '$', '5': '5', '%': '%', '6': '6', '^': '&', '7': '7', '&': '/', '8': '8', '*': '(',
    '9': '9', '(': ')', '0': '0', ')': '=', '-': "'", '_': '?', '=': 'ì', '+': '^', 'q': 'q',
    'Q': 'Q', 'w': 'w', 'W': 'W', 'e': 'e', 'E': 'E', 'r': 'r', 'R': 'R', 't': 't', 'T': 'T',
    'y': 'y', 'Y': 'Y', 'u': 'u', 'U': 'U', 'i': 'i', 'I': 'I', 'o': 'o', 'O': 'O', 'p': 'p',
    'P': 'P', '[': 'è', '{': 'é', ']': '+', '}': '*', '\\': 'ù', '|': '§', 'a': 'a', 'A': 'A',
    's': 's', 'S': 'S', 'd': 'd', 'D': 'D', 'f': 'f', 'F': 'F', 'g': 'g', 'G': 'G', 'h': 'h',
    'H': 'H', 'j': 'j', 'J': 'J', 'k': 'k', 'K': 'K', 'l': 'l', 'L': 'L', ';': 'ò', ':': 'ç',
    "'": 'à', '"': '°', 'z': 'z', 'Z': 'Z', 'x': 'x', 'X': 'X', 'c': 'c', 'C': 'C', 'v': 'v',
    'V': 'V', 'b': 'b', 'B': 'B', 'n': 'n', 'N': 'N', 'm': 'm', 'M': 'M', ',': ',', '<': ';',
    '.': '.', '>': ':', '/': '-', '?': '_', '§': '\\', '±': '|',
}


def _latin_letter(ch: str) -> bool:
    """A letter a Latin-script word can hold — "μ" (French-PC Shift+\\) is not."""
    return ch.isascii() and ch.isalpha() or (
        ch.isalpha() and unicodedata.name(ch, "").startswith("LATIN"))


def latin_swaps(full: dict[str, str]) -> dict[str, str]:
    """The keys of a full layout image that a Latin pair swaps: every key
    that types something else than on US, with a letter on either side."""
    return {k: v for k, v in full.items()
            if k != v and (_latin_letter(k) or _latin_letter(v))}


US_TO_FRENCH = latin_swaps(FRENCH_FULL)
US_TO_FRENCH_PC = latin_swaps(FRENCH_PC_FULL)
US_TO_ITALIAN = latin_swaps(ITALIAN_FULL)
US_TO_ITALIAN_PRO = latin_swaps(ITALIAN_PRO_FULL)
FRENCH_TO_US, FRENCH_TO_US_COLLISIONS = reverse(US_TO_FRENCH)
FRENCH_PC_TO_US, FRENCH_PC_TO_US_COLLISIONS = reverse(US_TO_FRENCH_PC)
ITALIAN_TO_US, ITALIAN_TO_US_COLLISIONS = reverse(US_TO_ITALIAN)
ITALIAN_PRO_TO_US, ITALIAN_PRO_TO_US_COLLISIONS = reverse(US_TO_ITALIAN_PRO)

#: Full reverse images, for to_us_keys(). Collisions here are ordinary — two
#: keys may type the same punctuation — and the first key wins, as in reverse().
_FULL_TO_US: dict[str, dict[str, str]] = {
    name: reverse(full)[0] for name, full in (
        ("German", GERMAN_FULL), ("French", FRENCH_FULL), ("French-PC", FRENCH_PC_FULL),
        ("Italian", ITALIAN_FULL), ("Italian-Pro", ITALIAN_PRO_FULL))
}


def thai_key_chars(layout: str) -> frozenset[str]:
    """What `layout` types at the keys Kedmanee puts a Thai letter on, beyond
    the ASCII keys EN_TO_THAI already covers ("$" at AZERTY's "]" key) — the
    characters main's buffer must keep so en-th can read a word typed there."""
    full = {"German": GERMAN_FULL, "French": FRENCH_FULL, "French-PC": FRENCH_PC_FULL,
            "Italian": ITALIAN_FULL, "Italian-Pro": ITALIAN_PRO_FULL}.get(layout, {})
    return frozenset(v for k, v in full.items() if k in EN_TO_THAI) - frozenset(EN_TO_THAI)


def to_us_keys(text: str, layout: str) -> str:
    """The US keys that type `text` on `layout` ("French", "Italian-Pro", …).
    A character the layout cannot type is kept as it is."""
    table = _FULL_TO_US.get(layout)
    if table is None:
        return text
    return "".join(table.get(c, c) for c in text)

# ── Thai corpus ───────────────────────────────────────────────────────────────

def _load_thai_corpus() -> frozenset[str]:
    try:
        from pythainlp.corpus.common import thai_words
        return frozenset(thai_words())
    except Exception:
        return frozenset()

_THAI_CORPUS = _load_thai_corpus()
_HAS_CORPUS  = bool(_THAI_CORPUS)

# Structural fallback: chars that CANNOT start a Thai word.
# ๆ (maiyamok, repetition mark) belongs here too — it repeats the preceding
# word and can never begin one. It is reachable via the layout (q → ๆ), so a
# word like "ๆก" previously slipped through the fallback as valid (BUG-3).
# Leading vowels เแโใไ are intentionally NOT bad-starts (เป็น, ไป, …).
# ฯ (paiyannoi) marks an abbreviation and ๅ (lakkhangyao) only follows ฤ/ฦ —
# neither can begin a word, and both became reachable with the number row and
# Shift layer. ฤ/ฦ are whole syllables: they may start a word (ฤดู) but must
# not count toward a run of bare consonants.
_THAI_BAD_START = frozenset([
    'ะ', 'ั', 'า', 'ำ', 'ิ', 'ี', 'ึ', 'ื', 'ุ', 'ู', 'ฺ',
    '็', '่', '้', '๊', '๋', '์', 'ํ',
    'ๆ', 'ฯ', 'ๅ',
])
_THAI_NON_CONSONANT = _THAI_BAD_START | frozenset('เแโใไๅฤฦ')

# ── Word frequency (Thai National Corpus, bundled with PyThaiNLP) ────────────

def _load_thai_freqs() -> dict[str, int]:
    try:
        from pythainlp.corpus import tnc
        return dict(tnc.word_freqs())
    except (ImportError, OSError, ValueError):
        return {}

_THAI_FREQ = _load_thai_freqs()

# A two-key input lands on some Thai word far too often by accident ("vs" →
# อห), so two-character suggestions need a common word. TNC is written Thai and
# under-counts chat particles, which are allowed explicitly.
COMMON_WORD_MIN_FREQ = 2000
_CHAT_WORDS = frozenset(["ปะ", "งง", "ฮะ"])

# ── Direction A: Thai → English ───────────────────────────────────────────────

def is_all_mappable(word: str) -> bool:
    return bool(word) and all(ch in THAI_TO_EN for ch in word)


def thai_to_english(word: str) -> str | None:
    result = []
    for ch in word:
        k = THAI_TO_EN.get(ch)
        if k is None:
            return None
        result.append(k)
    return "".join(result)

# ── Direction B: English → Thai ───────────────────────────────────────────────

def is_all_en_mappable(word: str) -> bool:
    return bool(word) and all(ch in EN_TO_THAI for ch in word)


def english_to_thai(word: str) -> str | None:
    result = []
    for ch in word:
        t = EN_TO_THAI.get(ch)
        if t is None:
            return None
        result.append(t)
    return "".join(result)


def is_valid_thai_word(word: str) -> bool:
    """
    True when `word` is a real Thai word.
    Uses PyThaiNLP corpus when available; otherwise falls back to
    a structural check (starts with consonant, ≤2 consecutive consonants).
    """
    if not word or len(word) < 2:
        return False

    if _HAS_CORPUS:
        return word in _THAI_CORPUS

    # Structural fallback ──────────────────────────────────────────────────
    if word[0] in _THAI_BAD_START:
        return False
    if len(word) >= 3:
        consec = 0
        for ch in word:
            if ch in _THAI_NON_CONSONANT:
                consec = 0
            else:
                consec += 1
                if consec > 2:
                    return False
    return True


def is_common_thai_word(word: str) -> bool:
    """True when `word` is common enough to suggest from only two keys.

    Without frequency data (PyThaiNLP absent) every valid word counts as
    common, so behaviour falls back to what it was before the frequency gate.
    """
    if word in _CHAT_WORDS:
        return True
    if not _THAI_FREQ:
        return True
    return _THAI_FREQ.get(word, 0) >= COMMON_WORD_MIN_FREQ
