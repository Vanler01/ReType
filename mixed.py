"""
One word typed across two layouts.

"vำพหรนื" is "version": the v was typed while the English layout was on, the
rest after the layout had switched. The switch can happen anywhere — at the
start, in the middle, before the last letter — and more than once.

The method is to read the whole run as if it had all been typed in one
language: Thai characters map back to their keys, ASCII characters either are
what they are (typed on the English layout) or are what the Thai layout prints
for some key (Shift+M types "?"). Whatever spells a real word wins.

Pure module: no AppKit, no state, nothing from the tap callback.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

from keyboard_map import (
    EN_TO_THAI,
    FULL_TO_EN,
    THAI_TO_EN,
    is_common_thai_word,
    is_valid_thai_word,
)
from lexicon import is_english_word

EN, TH = "en", "th"

MIN_LENGTH = 4          # shorter mixed runs are too easy to hit by accident
MAX_CANDIDATES = 8      # ambiguous ASCII keys branch; keep the fan-out small
MAX_RUN = 40

#: Scoring. Evidence that the pieces spell a real word matters most; the
#: number of switches barely counts, because a person can switch anywhere.
BASE_PERSONAL = 1.2
BASE_DICTIONARY = 1.0
BASE_COMMON_BONUS = 0.3
LENGTH_WEIGHT = 0.5
SWITCH_PENALTY = 0.15
BOUNDARY_PENALTY = 0.5


def is_thai(ch: str) -> bool:
    return "฀" <= ch <= "๿"


def scripts(run: str) -> list[tuple[str, str]]:
    """The run split into same-script pieces: [(script, text), …]."""
    pieces: list[tuple[str, str]] = []
    for ch in run:
        script = TH if is_thai(ch) else EN
        if pieces and pieces[-1][0] == script:
            pieces[-1] = (script, pieces[-1][1] + ch)
        else:
            pieces.append((script, ch))
    return pieces


def switches(run: str) -> int:
    """How many times the script changes inside the run."""
    return max(0, len(scripts(run)) - 1)


def to_thai(run: str) -> str | None:
    """Read the whole run as Thai: ASCII keys become the Thai they would type."""
    out = []
    for ch in run:
        if is_thai(ch):
            out.append(ch)
        elif ch in EN_TO_THAI:
            out.append(EN_TO_THAI[ch])
        else:
            return None
    return "".join(out)


def to_english(run: str) -> list[str]:
    """Read the whole run as English keys.

    A Thai character has exactly one key. An ASCII character is ambiguous: it
    may have been typed on the English layout (itself) or be what the Thai
    layout prints for another key ("?" is Shift+M). Every combination is
    returned while there are few; beyond MAX_CANDIDATES they are sampled
    evenly across the whole set, so no character's reading is always dropped.
    """
    per_char: list[list[str]] = []
    for ch in run:
        if is_thai(ch):
            key = THAI_TO_EN.get(ch)
            if key is None:
                return []
            per_char.append([key])
            continue
        options = [ch]
        other = FULL_TO_EN.get(ch)
        if other and other != ch:
            options.append(other)
        per_char.append(options)

    total = 1
    for options in per_char:
        total *= len(options)
    if total <= MAX_CANDIDATES:
        picks = range(total)
    else:
        # Stride across every combination rather than taking the first few:
        # a prefix would always spell the earliest ambiguous character the
        # same way, so its other reading could never be found (code review).
        step = total // MAX_CANDIDATES
        picks = [i * step for i in range(MAX_CANDIDATES)]

    readings = []
    for index in picks:
        rest, chars = index, []
        for options in reversed(per_char):
            rest, choice = divmod(rest, len(options))
            chars.append(options[choice])
        readings.append("".join(reversed(chars)))
    return readings


@dataclass(frozen=True)
class Candidate:
    """A reading of the run, and how much it looks like what was meant."""
    text: str
    lang: str
    score: float


def _is_word(script: str, text: str, personal_latin: frozenset[str],
             personal_thai: frozenset[str]) -> bool:
    if script == EN:
        return is_english_word(text) or text.lower() in personal_latin
    return is_valid_thai_word(text) or text in personal_thai


def _boundary(run: str, personal_latin: frozenset[str],
              personal_thai: frozenset[str]) -> bool:
    """True when the switch sits between two words, not inside one.

    Both sides have to be words for that: "art" + a Thai run that reads as
    "ist" is two words stuck together, not "artist" mistyped. One side alone
    proves nothing — in "8รับ" (ครับ with the first key on the wrong layout)
    the Thai part is a word, but "8" is not, so the switch is inside the word.
    """
    pieces = scripts(run)
    for (left_script, left), (right_script, right) in pairwise(pieces):
        if (_is_word(left_script, left, personal_latin, personal_thai)
                and _is_word(right_script, right, personal_latin, personal_thai)):
            return True
    return False


def has_letterless_piece(run: str) -> bool:
    """True when some piece of the run is digits or punctuation only.

    "8รับ" is a digit next to a Thai word — a price, a list number, a serial —
    far more often than it is ครับ with one key on the wrong layout, and no
    word is typed across a layout switch without letters on both sides. Only
    a word the user added themselves outweighs this (Thai validator, v0.5.0).
    """
    return any(script == EN and not any(ch.isalpha() for ch in text)
               for script, text in scripts(run))


def candidates(run: str, personal_latin: frozenset[str] = frozenset(),
               personal_thai: frozenset[str] = frozenset()) -> list[Candidate]:
    """Every reading of `run` that spells a real word, best first."""
    if not (MIN_LENGTH <= len(run) <= MAX_RUN) or switches(run) == 0:
        return []
    own_words_only = has_letterless_piece(run)
    penalty = (SWITCH_PENALTY * (switches(run) - 1)
               + (BOUNDARY_PENALTY if _boundary(run, personal_latin, personal_thai)
                  else 0.0))
    length_bonus = LENGTH_WEIGHT * min(len(run), 8) / 8
    found: list[Candidate] = []

    for text in to_english(run):
        if text.lower() in personal_latin:
            base = BASE_PERSONAL
        elif own_words_only:
            continue
        elif is_english_word(text) and _plausible_case(text):
            base = BASE_DICTIONARY
        else:
            continue
        found.append(Candidate(text, EN, base + length_bonus - penalty))

    thai = to_thai(run)
    if thai is not None:
        if thai in personal_thai:
            found.append(Candidate(thai, TH, BASE_PERSONAL + length_bonus - penalty))
        elif own_words_only:
            pass
        elif is_valid_thai_word(thai):
            base = BASE_DICTIONARY + (BASE_COMMON_BONUS if is_common_thai_word(thai)
                                      else 0.0)
            found.append(Candidate(thai, TH, base + length_bonus - penalty))

    return sorted(found, key=lambda c: (-c.score, len(c.text)))


def _plausible_case(word: str) -> bool:
    """Casing a person types on purpose: folder, Folder, FOLDER."""
    return word.islower() or word.isupper() or (word[0].isupper()
                                                and word[1:].islower())


def plain_score(text: str) -> float:
    """What a single-script reading of the same length would score, so the
    two hypotheses can be compared on the same scale."""
    return BASE_DICTIONARY + LENGTH_WEIGHT * min(len(text), 8) / 8


def best(run: str, personal_latin: frozenset[str] = frozenset(),
         personal_thai: frozenset[str] = frozenset()) -> Candidate | None:
    """The most likely word the run was meant to be, or None."""
    found = candidates(run, personal_latin, personal_thai)
    return found[0] if found else None
