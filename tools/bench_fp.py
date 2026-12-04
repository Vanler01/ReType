#!/usr/bin/env python3
"""
Measure how often the daemon helps, and how often it interrupts for nothing.

    python3 tools/bench_fp.py              # print the numbers
    python3 tools/bench_fp.py --check      # also fail if they got worse

Four numbers, all from word lists already on the machine (PyThaiNLP, the
system dictionary) plus a fixed list of everyday tech tokens. No text the user
typed is read, and nothing is committed as data:

  recall_th   Thai words mistyped on the EN layout that are offered back,
              weighted by Thai National Corpus frequency — how much of real
              Thai typing the daemon can rescue.
  recall_th_langs
              the same number with French and German turned on: what adding a
              language costs Direction B, which is nothing a user would ever
              be told about.
  recall_en   English words mistyped on the Thai layout that are offered back.
  fp_short    two-letter key pairs that are not English words — the class that
              actually misfired in real use ("vs" → อห) — wrongly offered, per 1000.
  fp_tokens   everyday non-dictionary tokens (tech, contractions, ordinals,
              initialisms) wrongly offered, per 1000.
  recall_mix  English words typed with the layout switching partway through —
              the v0.5.0 case — that are read back correctly.
  fp_mix      letter runs that are not words, typed across two layouts,
              wrongly offered, per 1000.
  fp_foreign  French and German words wrongly offered a Thai swap once those
              languages are turned on, per 1000.
  recall_acc  words typed without their accents that get them back
              ("etre" → "être"), against macOS's own dictionaries.

Measuring against dictionary words would be meaningless: those count as
intentional English by construction and can never produce a false positive.

Run it before and after any change to the suggestion rules; the thresholds in
LIMITS are the v0.4.0 numbers, and `--check` is what CI would run.
"""
from __future__ import annotations

import argparse
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import MagicMock

_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_DIR))

# Real PyObjC is used here, unlike in the tests: no event tap is created, and
# the accent numbers need macOS's own dictionaries to mean anything.
import main as _main  # noqa: E402
import pairs
from keyboard_map import EN_TO_THAI, KEDMANEE_FULL, THAI_TO_EN  # noqa: E402
from lexicon import english_words  # noqa: E402

SAMPLE_SEED = 20260920      # fixed, so the same words are measured every time
EN_SAMPLE = 4000

#: Everyday tokens that are not dictionary words but must never be swapped.
EVERYDAY_TOKENS = [
    # tech and model numbers
    "8k", "9k", "4k", "5k", "10k", "1080p", "720p", "mp3", "mp4", "i5", "i7",
    "i9", "g8", "b2b", "p2p", "utf8", "md5", "sha1", "x86", "x64", "ipv4",
    "5g", "4g", "3d", "2d", "usb", "ssd", "cpu", "gpu", "api", "url", "css",
    # chat and abbreviations
    "ok", "lol", "brb", "idk", "np", "gg", "vs", "etc", "eg", "ie", "pls",
    # contractions and possessives as typed
    "don't", "it's", "user's", "we've", "i'm", "won't", "he'd",
    # ordinals, times, sizes
    "1st", "4th", "30s", "24h", "7d", "100k", "0x", "v1", "v2",
    # names and places people type
    "blanc", "zed", "maccy", "claude", "github", "bangkok", "thai",
]

#: Everyday words in the other Latin languages, and words missing their
#: accents. Fixed lists — macOS's dictionaries cannot be enumerated — kept
#: long enough (2026-09-21) for fp_foreign to actually move: at ten words
#: each it read 0.00 whatever the rule underneath did, so it could not weigh
#: against recall_th the way the "intentional foreign word" check needs it to.
#: Written without accents, since a word with one is not typeable on the Thai
#: layout and false_positives() skips it anyway.
FOREIGN_WORDS = {
    "fr": """ri le la les un une du de et ou mais donc car je tu il elle nous
        vous ils ce cette ces mon ton son leur qui que quoi dont oui non peut
        bonjour merci pardon travail maison fromage voiture musique
        bibliotheque ordinateur fenetre porte chambre table chaise livre stylo
        papier pain lait ville pays monde gens enfant femme homme jour nuit
        annee heure semaine mois matin soir hier demain bon mauvais grand
        petit nouveau vieux jeune vite lent chaud froid beaucoup toujours
        jamais souvent avoir faire aller venir voir savoir pouvoir vouloir
        devoir prendre mettre dire parler manger boire dormir""".split(),  # noqa: SIM905
    "de": """der die das und ist nicht mit sich auch ein eine auf von dem den
        des aber oder wenn dann noch nur schon wie was wer warum weil dass man
        zu ob im am an es um ja na so wo er ihr wir bei aus nach vor
        haus danke arbeit wasser zwiebel fenster computer musik strasse
        bruder stadt land welt leute kind frau mann nacht jahr zeit stunde
        woche monat morgen abend heute gestern gut schlecht gross klein neu
        jung schnell langsam warm kalt viel wenig immer manchmal hier dort
        jetzt bitte hallo gern lieber sehr ganz etwas nichts alles jeder
        zimmer tisch stuhl buch stift brot milch haben sein werden machen
        gehen kommen sehen sagen geben nehmen finden denken glauben wissen
        leben spielen lernen essen trinken schlafen""".split(),  # noqa: SIM905
    "it": """il lo la gli le un una di da in con su per tra fra e ma o se che
        chi non si mi ti ci vi ne io tu lui lei noi voi loro questo quello mio
        tuo suo nostro ciao grazie prego buongiorno casa lavoro acqua pane
        latte vino cibo strada citta paese mondo gente bambino donna uomo
        giorno notte anno ora settimana mese mattina sera ieri domani oggi
        buono cattivo grande piccolo nuovo vecchio giovane veloce lento caldo
        freddo molto poco sempre mai spesso qui adesso subito tavolo sedia
        libro penna carta macchina musica finestra porta camera amico
        famiglia essere avere fare andare venire vedere sapere potere volere
        dovere prendere mettere dire parlare mangiare bere dormire""".split(),  # noqa: SIM905
}
ACCENT_CASES = {
    "fr": [("etre", "être"), ("facade", "façade"), ("naive", "naïve"),
           ("eleve", "élève"), ("theatre", "théâtre"), ("ecole", "école")],
    "de": [("konnen", "können"), ("fur", "für"), ("grun", "grün"),
           ("uber", "über"), ("mude", "müde")],
}

#: Measured on v0.4.0 (2026-09-20): recall_th 96.6%, recall_en 99.9%,
#: fp_short 76.6, fp_tokens 0.0. These are floors and ceilings with a little
#: slack, not aspirations — a change may improve them, it must not undo them.
#: fp_short is high by design: a two-letter run that is not an English word is
#: usually a genuine Thai mistype, and the frequency gate already cut it from
#: 150 pairs to a third of that.
#: recall_th_langs and fp_foreign are the two sides of one trade (2026-09-21):
#: 90% is the floor for what Direction B keeps once a language is on (93.1%
#: measured), and fp_foreign's ceiling is what that costs real French/German
#: words (17.32 per 1000 measured, against 25.97 with no language on at all —
#: it is still the better of the two). The list below deliberately includes
#: the four two-letter words known to lose (fr "il"/"ri", de "zu"/"ob"), so
#: the number says so out loud instead of flattering the rule.
#: recall_th_layouts (v0.7.1): the worst of the five foreign layouts, 93.1%
#: measured (German — Kedmanee's "=" key, ช, is a dead key there, so words
#: holding ช are out of reach); before v0.7.1 read the keys back through the
#: layout it was 21.8–51.9%.
LIMITS = {"recall_th": 0.95, "recall_th_langs": 0.90, "recall_en": 0.95,
          "fp_short": 80.0, "fp_tokens": 1.0,
          "recall_mix": 0.90, "fp_mix": 40.0, "fp_foreign": 20.0, "recall_acc": 0.70,
          "recall_th_layouts": 0.90,
          # v0.7.2 (2026-09-27): phrases from 5 keys — 99.2% / 2.0 measured.
          "recall_phrase": 0.95, "fp_typo": 3.0}


@dataclass
class Result:
    recall_th: float
    recall_th_langs: float
    recall_en: float
    fp_short: float
    fp_tokens: float
    recall_mix: float
    fp_mix: float
    fp_foreign: float
    recall_acc: float
    recall_th_by_layout: dict[str, float]
    recall_phrase: float
    fp_typo: float

    @property
    def recall_th_layouts(self) -> float:
        """The worst layout — what --check holds to the floor."""
        return min(self.recall_th_by_layout.values())

    def report(self) -> str:
        return ("recall_th  %.1f%% (TNC-weighted)  recall_en %.1f%%\n"
                "recall_th_langs %.1f%% (fr+de+it on)\n"
                "fp_short   %.2f per 1000          fp_tokens %.2f per 1000\n"
                "recall_mix %.1f%%                 fp_mix    %.2f per 1000\n"
                "fp_foreign %.2f per 1000          recall_acc %.1f%%"
                % (100 * self.recall_th, 100 * self.recall_en,
                   100 * self.recall_th_langs,
                   self.fp_short, self.fp_tokens,
                   100 * self.recall_mix, self.fp_mix,
                   self.fp_foreign, 100 * self.recall_acc)
                + "\nrecall_phrase %.1f%% (2–3 words, 4–10 keys)  fp_typo %.2f per 1000"
                % (100 * self.recall_phrase, self.fp_typo)
                + "\nrecall_th on " + "  ".join(
                    "%s %.1f%%" % (name, 100 * value)
                    for name, value in self.recall_th_by_layout.items()))


def _no_user_data() -> None:
    """Measure the shipped rules, not this machine's learned words.

    `_LANGS` belongs to that too: every number below was recorded with no
    extra language turned on, but `main._LANGS` is read from this machine's
    settings.json at import — so `retype --lang add de` quietly moved the
    baseline (recall_th read 56.1% instead of 96.6% on 2026-09-21, and the
    same run's fp_short read 0.00 instead of 76.63). The with-languages case
    is measured deliberately, by recall_thai_langs() below.
    """
    pairs.tracker = MagicMock(en_exclusions=frozenset(), th_exclusions=frozenset(),
                              de_exclusions=frozenset(), fr_exclusions=frozenset(),
                              it_exclusions=frozenset())
    pairs.personal = MagicMock(lookup=lambda word, mode: None,
                               thai_words=frozenset(), latin_words=frozenset())
    pairs._EN_CACHED = frozenset()
    _main._LANGS = []


def _thai_words() -> list[str]:
    from keyboard_map import _THAI_CORPUS
    return [w for w in _THAI_CORPUS if " " not in w and all(c in THAI_TO_EN for c in w)]


def _freqs() -> dict[str, int]:
    from keyboard_map import _THAI_FREQ
    return _THAI_FREQ


def recall_thai() -> float:
    """Thai words typed on the EN layout that come back, weighted by frequency."""
    freqs = _freqs()
    hit = total = 0
    for word in _thai_words():
        keys = "".join(THAI_TO_EN[c] for c in word)
        if not 2 <= len(keys) <= 10:
            continue
        weight = freqs.get(word, 0)
        total += weight
        if weight and _main._get_suggestion(keys, "en") == word:
            hit += weight
    return hit / total if total else 0.0


def recall_thai_langs() -> float:
    """recall_thai() again, with French and German turned on.

    The languages a user adds must not cost Direction B its reach: macOS's
    dictionaries for them accept enough short letter runs to pass almost any
    Thai mistype off as an intentional foreign word. This number is the one
    that caught that (56.1% against 96.6%, 2026-09-21) and the one that keeps
    it caught — it is the same measurement, one setting apart.
    """
    saved = _main._LANGS
    _main._LANGS = list(FOREIGN_WORDS)
    try:
        return recall_thai()
    finally:
        _main._LANGS = saved


def recall_thai_layouts(read_keys: bool = True) -> dict[str, float]:
    """recall_thai() with each foreign Latin layout active: the same Thai
    words, typed on the same keys, arrive as that layout's characters
    ("c]t" is "c$t" on AZERTY). v0.7.1 reads them back through the layout;
    `read_keys=False` measures what came before that."""
    import keyboard_map
    freqs = _freqs()
    out: dict[str, float] = {}
    saved = _main._active_layout
    try:
        for policy in pairs.LATIN_POLICIES.values():
            for layout in policy.layouts:
                _main._active_layout = layout if read_keys else None
                full = {"German": keyboard_map.GERMAN_FULL,
                        "French": keyboard_map.FRENCH_FULL,
                        "French-PC": keyboard_map.FRENCH_PC_FULL,
                        "Italian": keyboard_map.ITALIAN_FULL,
                        "Italian-Pro": keyboard_map.ITALIAN_PRO_FULL}[layout.name]
                hit = total = 0
                for word in _thai_words():
                    keys = "".join(THAI_TO_EN[c] for c in word)
                    if not 2 <= len(keys) <= 10:
                        continue
                    weight = freqs.get(word, 0)
                    total += weight
                    typed = "".join(full.get(c, c) for c in keys)
                    if weight and _main._get_suggestion(typed, "en") == word:
                        hit += weight
                out[layout.name] = hit / total if total else 0.0
    finally:
        _main._active_layout = saved
    return out


def _short_phrases() -> list[tuple[str, str]]:
    """(keys, phrase) for 3,000 runs of 2–3 common Thai words, 4–10 keys, that
    are not a dictionary word as a whole — "0t;jkwx" is จะว่าไป."""
    from keyboard_map import _THAI_CORPUS, COMMON_WORD_MIN_FREQ, is_valid_thai_word
    rng = random.Random(SAMPLE_SEED + 3)
    freqs = _freqs()
    common = [w for w, f in sorted(freqs.items(), key=lambda kv: (-kv[1], kv[0]))
              if f >= COMMON_WORD_MIN_FREQ and w in _THAI_CORPUS
              and all(c in THAI_TO_EN for c in w)][:800]
    out: dict[str, str] = {}
    while len(out) < 3000:
        phrase = "".join(rng.choice(common) for _ in range(rng.randrange(2, 4)))
        keys = "".join(THAI_TO_EN[c] for c in phrase)
        if 4 <= len(keys) <= 10 and not is_valid_thai_word(phrase):
            out[keys] = phrase
    return sorted(out.items())


def recall_phrase() -> float:
    """Short Thai phrases typed on the EN layout that come back whole."""
    rows = _short_phrases()
    return sum(_main._get_suggestion(k, "en") == p for k, p in rows) / len(rows)


def fp_typo() -> float:
    """Per 1000: random 4–10 letter runs (not English words) offered Thai."""
    rng = random.Random(SAMPLE_SEED + 4)
    words = english_words()
    runs: list[str] = []
    while len(runs) < 5000:
        run = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(rng.randrange(4, 11)))
        if run not in words:
            runs.append(run)
    return 1000 * sum(bool(_main._get_suggestion(r, "en")) for r in runs) / len(runs)


def _english_sample() -> list[str]:
    words = sorted(w for w in english_words() if 3 <= len(w) <= 10 and w.isalpha())
    return random.Random(SAMPLE_SEED).sample(words, min(EN_SAMPLE, len(words)))


def recall_english() -> float:
    """English words typed on the Thai layout that come back."""
    hit = total = 0
    for word in _english_sample():
        thai = "".join(KEDMANEE_FULL.get(c, "") for c in word)
        if len(thai) != len(word):
            continue
        total += 1
        hit += _main._get_suggestion(thai, "thai") == word
    return hit / total if total else 0.0


def false_positives(tokens: list[str]) -> float:
    """Per 1000 tokens: how many are wrongly offered a Thai word."""
    offered = counted = 0
    for token in tokens:
        if not all(c in EN_TO_THAI for c in token):
            continue
        counted += 1
        offered += bool(_main._get_suggestion(token, "en"))
    return 1000 * offered / counted if counted else 0.0


def short_pairs() -> list[str]:
    """Every two-key pair that is not an English word or known abbreviation —
    what a person hits by accident mid-sentence."""
    keys = [k for k in EN_TO_THAI if k.isalpha() and k.islower()]
    words = english_words()
    return ["%s%s" % (a, b) for a in keys for b in keys
            if "%s%s" % (a, b) not in words
            and "%s%s" % (a, b) not in pairs._EN_INTERNET]


def _switched(word: str, at: int) -> str:
    """`word` as it looks when the layout changed after `at` characters."""
    return word[:at] + "".join(KEDMANEE_FULL.get(c, "") for c in word[at:])


def mixed_runs(words: list[str]) -> list[tuple[str, str]]:
    """(run as typed, word meant) for words typed across a layout switch."""
    out = []
    rng = random.Random(SAMPLE_SEED)
    for word in words:
        if len(word) < 4:
            continue
        at = rng.randrange(1, len(word))            # switch anywhere inside
        run = _switched(word, at)
        if len(run) == len(word):                   # every key exists on both
            out.append((run, word))
    return out


def recall_mixed() -> float:
    """Words typed across a layout switch that are read back correctly."""
    import mixed
    hit = total = 0
    for run, word in mixed_runs(_english_sample()):
        total += 1
        candidate = mixed.best(run)
        hit += bool(candidate and candidate.text == word)
    return hit / total if total else 0.0


def fp_mixed() -> float:
    """Letter runs that are not words, typed across a switch: how many get a
    suggestion anyway, per 1000."""
    import mixed
    rng = random.Random(SAMPLE_SEED + 1)
    letters = [k for k in EN_TO_THAI if k.isalpha() and k.islower()]
    words = english_words()
    offered = counted = 0
    while counted < 2000:
        run = "".join(rng.choice(letters) for _ in range(rng.randrange(4, 9)))
        if run in words:
            continue
        typed = _switched(run, rng.randrange(1, len(run)))
        if len(typed) != len(run):
            continue
        counted += 1
        offered += bool(mixed.best(typed))
    return 1000 * offered / counted


def foreign_false_positives() -> float:
    """French and German words offered a Thai swap, per 1000, with those
    languages turned on."""
    saved = _main._LANGS
    _main._LANGS = list(FOREIGN_WORDS)
    try:
        words = [w for lang_words in FOREIGN_WORDS.values() for w in lang_words]
        return false_positives(words)
    finally:
        _main._LANGS = saved


def accent_recall() -> float:
    """Words typed without accents that macOS can put back."""
    from lexicon import spell
    hit = total = 0
    for lang, cases in ACCENT_CASES.items():
        for typed, expected in cases:
            total += 1
            hit += spell.accented(typed, lang) == expected
    return hit / total if total else 0.0


def measure() -> Result:
    _no_user_data()
    return Result(recall_th=recall_thai(), recall_th_langs=recall_thai_langs(),
                  recall_en=recall_english(),
                  fp_short=false_positives(short_pairs()),
                  fp_tokens=false_positives(EVERYDAY_TOKENS),
                  recall_mix=recall_mixed(), fp_mix=fp_mixed(),
                  fp_foreign=foreign_false_positives(), recall_acc=accent_recall(),
                  recall_th_by_layout=recall_thai_layouts(),
                  recall_phrase=recall_phrase(), fp_typo=fp_typo())


# ── en-de (v0.7, §2.8) ────────────────────────────────────────────────────────
# No German corpus is bundled on this machine (unlike Thai's PyThaiNLP corpus
# or English's /usr/share/dict/words). The plan's own idea — derive German
# words by swapping English-sample words and keeping the ones NSSpellChecker
# recognises — turned out unusable for recall specifically: reversing that
# same swap to build the "as typed" string for the recall test always
# reconstructs the literal originating English word (that is what a swap and
# its own inverse do), which _meant_german's very first guard then always
# refuses to touch, by design, since it is a real English word. Every
# generated case measured recall_de at a structural 0% regardless of the
# actual policy. DE_RECALL_WORDS below is a short hand-picked list of real
# German words instead — independent of the English list, so the round trip
# is a genuine test (judgment call, diverged from the plan's formula; flagged
# for Blanc — see PROGRESS.md).
#: Nouns capitalised (Zeit, Mädchen, …) as correct German orthography always
#: writes them — _meant_german itself now returns that capitalised form
#: (2026-09-21 fix: it used to echo back the typed case even when only the
#: capitalised spelling validated, so "m'dchen" offered "mädchen", not a
#: word). Non-nouns (zwei, für, …) stay lowercase.
DE_RECALL_WORDS = ["Zeit", "zwei", "müde", "grün", "schön", "für", "können",
                    "über", "Mädchen", "Spaß", "Zunge", "zurück", "Zwiebel",
                    "Wärme", "Größe"]

#: Words real in both languages as literally typed (no swap involved) — the
#: "already known, don't disturb" guard each direction starts with must
#: refuse these regardless of context.
DE_HOMOGRAPHS = ["hand", "wind", "gold", "start", "test", "person",
                  "hunger", "moment", "orange", "hotel"]

#: Tech/proper-noun tokens with a y or z — typed on the US layout meaning
#: exactly this, must never be offered a German swap (§2.8).
FP_DE_NAMES = ["yaml", "numpy", "zsh", "lazy", "crypto", "python",
               "analyze", "bayern"]

#: Contractions and a hyphenated compound — ' and - are also the US keys that
#: type ä and ß on German (§2.6's punctuation-key paragraph). This is what the
#: decision to keep or cut those two punctuation keys is measured against.
FP_DE_PUNCT = ["don't", "it's", "user's", "we've", "i'm", "won't", "he'd",
               "well-known", "long-term", "state-of-the-art"]

# ── en-fr / en-it (v0.7.1) — the same five measurements as en-de ─────────────
#: Real French words that at least one AZERTY key changes when typed with
#: AZERTY muscle memory on US (a/q, z/w, m, é è ç à on the number row).
FR_RECALL_WORDS = ["avec", "comme", "déjà", "été", "voilà", "quand", "quoi",
                   "mais", "maison", "femme", "homme", "très", "après", "français",
                   "garçon", "élève", "zéro", "semaine", "demain", "matin", "ça", "qui"]
FR_HOMOGRAPHS = ["table", "image", "question", "nation", "page", "place",
                 "message", "service", "normal", "simple"]
#: Tech tokens with a, q, w, z, m or a digit, typed on US meaning exactly this.
FP_FR_NAMES = ["aws", "sql", "qwerty", "zsh", "wasm", "npm", "jq", "gzip", "m1", "m2",
               "a4", "q3", "2fa", "w3c", "kafka", "maze", "zoom", "qa", "amd", "wav"]
#: Italian words that the QZERTY layout (w/z, m, è à é ì ò ù) changes, and
#: the accented ones Italian-Pro changes (è é ò ç à ù ì on punctuation keys).
IT_RECALL_WORDS = ["pizza", "grazie", "mangiare", "zucchero", "mamma", "amico",
                   "perché", "città", "più", "già", "caffè", "così", "ragazzo",
                   "piazza", "mezzo", "cioè", "università", "lunedì", "però", "può"]
IT_HOMOGRAPHS = ["radio", "piano", "opera", "villa", "gala", "panorama",
                 "stanza", "area", "idea", "zero"]
FP_IT_NAMES = ["zoom", "zsh", "wasm", "npm", "gzip", "maze", "aws", "wav", "zip",
               "mm", "webm", "wiz", "zed", "jazz", "fizz", "buzz", "quiz", "mozilla"]


@dataclass(frozen=True)
class LatinSpec:
    """What is measured for one Latin pair."""
    pair_id: str
    code: str
    recall_words: list[str]
    homographs: list[str]
    fp_names: list[str]
    fp_punct: list[str]


LATIN_SPECS = {
    "en-de": LatinSpec("en-de", "de", DE_RECALL_WORDS, DE_HOMOGRAPHS, FP_DE_NAMES, FP_DE_PUNCT),
    "en-fr": LatinSpec("en-fr", "fr", FR_RECALL_WORDS, FR_HOMOGRAPHS, FP_FR_NAMES, FP_DE_PUNCT),
    "en-it": LatinSpec("en-it", "it", IT_RECALL_WORDS, IT_HOMOGRAPHS, FP_IT_NAMES, FP_DE_PUNCT),
}

US = "com.apple.keylayout.US"

#: Measured 2026-09-21 (v0.7.0 first pass) for de, and 2026-09-26 (v0.7.1
#: first pass) for fr and it — see PROGRESS.md for the runs. Each recall is
#: per layout: French and French-PC, Italian and Italian-Pro are measured
#: apart, since they differ on the very keys that matter.
LATIN_LIMITS = {
    "de": {"recall": 0.85, "recall_en": 0.85,
           "fp_collision": 5.0, "fp_names": 5.0, "fp_punct": 5.0, "fp_random": 5.0},
    "fr": {"recall": 0.85, "recall_en": 0.85,
           "fp_collision": 5.0, "fp_names": 5.0, "fp_punct": 5.0, "fp_random": 5.0},
    "it": {"recall": 0.85, "recall_en": 0.85,
           "fp_collision": 5.0, "fp_names": 5.0, "fp_punct": 5.0, "fp_random": 5.0},
}


@dataclass
class LatinResult:
    code: str
    recall: dict[str, float]      # per layout name
    recall_en: dict[str, float]   # per layout name
    fp_collision: float
    fp_names: float
    fp_punct: float
    fp_random: float

    def report(self) -> str:
        lines = []
        for name in self.recall:
            lines.append("recall_%s[%s] %.1f%%   recall_en_%s[%s] %.1f%%"
                         % (self.code, name, 100 * self.recall[name],
                            self.code, name, 100 * self.recall_en[name]))
        lines.append("fp_%s_collision %.2f per 1000      fp_%s_names  %.2f per 1000"
                     % (self.code, self.fp_collision, self.code, self.fp_names))
        lines.append("fp_%s_punct     %.2f per 1000      fp_%s_random %.2f per 1000"
                     % (self.code, self.fp_punct, self.code, self.fp_random))
        return "\n".join(lines)

    def problems(self, limits: dict[str, float]) -> list[str]:
        out = []
        for name, value in self.recall.items():
            if value < limits["recall"]:
                out.append("recall_%s[%s] %.3f below %.3f" % (self.code, name, value,
                                                              limits["recall"]))
        for name, value in self.recall_en.items():
            if value < limits["recall_en"]:
                out.append("recall_en_%s[%s] %.3f below %.3f" % (self.code, name, value,
                                                                 limits["recall_en"]))
        for key in ("fp_collision", "fp_names", "fp_punct", "fp_random"):
            if getattr(self, key) > limits[key]:
                out.append("fp_%s_%s %.2f above %.2f" % (self.code, key[3:],
                                                        getattr(self, key), limits[key]))
        return out


def _latin_recall(spec: LatinSpec, layout) -> float:
    """Words of this language typed on US with `layout`'s muscle memory
    that come back correctly."""
    policy = pairs.LATIN_POLICIES[spec.pair_id]
    hit = total = 0
    for word in spec.recall_words:
        typed = "".join(layout.to_us.get(c, c) for c in word)
        if typed == word:
            continue      # this layout types the word the same as US
        total += 1
        hit += policy.suggest(typed, US, layout.source) == word
    return hit / total if total else 1.0


def _latin_recall_en(spec: LatinSpec, layout) -> float:
    """English words typed while `layout` is active, with US muscle memory."""
    policy = pairs.LATIN_POLICIES[spec.pair_id]
    hit = total = 0
    for word in _english_sample():
        if not 2 <= len(word) <= 12:
            continue
        typed = "".join(layout.to_foreign.get(c, c) for c in word)
        if typed == word:
            continue
        total += 1
        hit += policy.suggest(typed, layout.source) == word
    return hit / total if total else 1.0


def _latin_collision(spec: LatinSpec) -> float:
    """Words real in both languages, typed as themselves: no side may swap."""
    policy = pairs.LATIN_POLICIES[spec.pair_id]
    offered = checks = 0
    for word in spec.homographs:
        for source in [US, *(layout.source for layout in policy.layouts)]:
            checks += 1
            offered += bool(policy.suggest(word, source))
    return 1000 * offered / checks


def _latin_us_active(spec: LatinSpec, tokens: list[str]) -> float:
    """Per 1000: US-typed tokens wrongly offered a swap into this language,
    under every one of its layouts' muscle memory."""
    policy = pairs.LATIN_POLICIES[spec.pair_id]
    offered = counted = 0
    for token in tokens:
        for layout in policy.layouts:
            counted += 1
            offered += bool(policy.suggest(token, US, layout.source))
    return 1000 * offered / counted if counted else 0.0


def _random_runs() -> list[str]:
    """3,000 letter runs of 3–7 that are not English words — keys hit by
    accident, or a typo, on US. None of them should become a foreign word."""
    rng = random.Random(SAMPLE_SEED + 2)
    words = english_words()
    runs: list[str] = []
    while len(runs) < 3000:
        run = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz")
                      for _ in range(rng.randrange(3, 8)))
        if run not in words:
            runs.append(run)
    return runs


def measure_latin(pair_id: str) -> LatinResult:
    _no_user_data()
    spec = LATIN_SPECS[pair_id]
    policy = pairs.LATIN_POLICIES[pair_id]
    return LatinResult(
        code=spec.code,
        recall={layout.name: _latin_recall(spec, layout) for layout in policy.layouts},
        recall_en={layout.name: _latin_recall_en(spec, layout) for layout in policy.layouts},
        fp_collision=_latin_collision(spec),
        fp_names=_latin_us_active(spec, spec.fp_names),
        fp_punct=_latin_us_active(spec, spec.fp_punct),
        fp_random=_latin_us_active(spec, _random_runs()))


def _check(result, limits: dict, low_is_bad: tuple[str, ...]) -> list[str]:
    problems = []
    for name, limit in limits.items():
        value = getattr(result, name)
        if name in low_is_bad:
            if value < limit:
                problems.append("%s %.3f below %.3f" % (name, value, limit))
        elif value > limit:
            problems.append("%s %.2f above %.2f" % (name, value, limit))
    return problems


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                    help="exit non-zero if a number is worse than LIMITS")
    ap.add_argument("--pair", choices=["en-th", *LATIN_SPECS], default="en-th",
                     help="which pair to measure (default: en-th)")
    ap.add_argument("--all", action="store_true", help="measure every pair")
    args = ap.parse_args()

    problems: list[str] = []
    if args.all or args.pair == "en-th":
        result = measure()
        print("en-th:")
        print(result.report())
        if args.check:
            problems += _check(result, LIMITS,
                                low_is_bad=("recall_th", "recall_th_langs", "recall_en",
                                            "recall_mix", "recall_acc", "recall_th_layouts",
                                            "recall_phrase"))
    for pair_id in LATIN_SPECS:
        if not (args.all or args.pair == pair_id):
            continue
        if args.all:
            print()
        print("%s:" % pair_id)
        latin = measure_latin(pair_id)
        print(latin.report())
        if args.check:
            problems += latin.problems(LATIN_LIMITS[latin.code])

    if not args.check:
        return
    if problems:
        print("\nWORSE: " + "; ".join(problems))
        sys.exit(1)
    print("\nwithin limits")


if __name__ == "__main__":
    main()
