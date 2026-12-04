#!/usr/bin/env python3
"""
Export what the Python daemon decides, for the Swift port to be held to.

    python3 tools/export_golden.py            # write golden/ and the Swift resources
    python3 tools/export_golden.py --check    # exit 1 if what is written is stale

Python is the specification (retype/CLAUDE.md, "Swift port"): a rule is
changed and measured here first, then ported. This script turns the rules into
data the Swift tests replay:

  golden/decide.jsonl   main._decide() over the benchmark's own word sets, in
                        every layout context (US, Thai, each foreign layout,
                        pairs on/off, languages on/off, personal words,
                        learned exclusions)
  golden/typing.jsonl   whole key sequences through main._callback (typebench):
                        what the document ends up holding, what was offered,
                        and every backspace/insert the daemon injected
  golden/phrase.jsonl   pairs._valid_thai_phrase() — the one place PyThaiNLP's
                        tokenizer decides anything
  golden/spell.jsonl    every NSSpellChecker answer the runs above asked for:
                        the Swift tests replay them, so they are deterministic,
                        and a Darwin-only test re-asks macOS to see they still hold
  swift/Sources/RetypeCore/Resources/
                        tables.json (every key table and constant),
                        thai_words.txt and tnc_freq.tsv (the PyThaiNLP corpora
                        exactly as keyboard_map loads them; CC0)

No user data is read: personal words, exclusions and the internet-slang cache
are the fixed sets below, never this machine's files (bench_fp._no_user_data).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_DIR))
sys.path.insert(0, str(_DIR / "tools"))

import AppKit  # noqa: E402,F401 — real NSSpellChecker, as in bench_fp.py

import bench_fp  # noqa: E402
import erase
import keyboard_map  # noqa: E402
import main as _main  # noqa: E402
import pairs  # noqa: E402
from lexicon import spell as _real_spell  # noqa: E402
from typebench import Typebench, _FakeDictionary, _FakeWatcher  # noqa: E402

GOLDEN = _DIR / "golden"
RESOURCES = _DIR / "swift" / "Sources" / "RetypeCore" / "Resources"
#: The Windows port bundles what macOS provides as a system file.
WIN_RESOURCES = _DIR / "windows" / "Retype.Core" / "Resources"
SEED = 20260926

US = "com.apple.keylayout.US"
THAI = "com.apple.keylayout.Thai"
LATIN_SOURCES = [layout.source for policy in pairs.LATIN_POLICIES.values()
                 for layout in policy.layouts]

#: Fixed "user data" for the contexts that need some.
PERSONAL = ["Maccy", "zalando", "และ", "Blanc"]
EXCLUDED = {"en": {"vs"}, "thai": {"ฟหก"}, "de": {"yeit"}, "fr": {"qvec"}, "it": set()}


def _stable_knows(word: str, lang: str) -> bool:
    """macOS's answer, asked three times, majority wins.

    The same question does not always get the same answer within one long
    run: "carta" and "gente" (Italian) or "musik" (German) asked as French
    came back True in one export and False in the next (2026-09-26) — the
    service seems to answer across the user's languages depending on its own
    state. Uncached asks, majority of three, make the export reproducible.
    """
    votes = 0
    for _ in range(3):
        _real_spell._known.pop((word, lang), None)
        _real_spell._known.pop((word.capitalize(), lang), None)
        votes += _real_spell.knows(word, lang)
    return votes >= 2


class RecordingSpeller:
    """The real spell checker, remembering every answer it gives."""

    def __init__(self) -> None:
        self.knows_answers: dict[tuple[str, str], bool] = {}
        self.accented_answers: dict[tuple[str, str], str | None] = {}

    def knows(self, word: str, lang: str) -> bool:
        key = (word, lang)
        if key not in self.knows_answers:
            self.knows_answers[key] = _stable_knows(word, lang)
        return self.knows_answers[key]

    def accented(self, word: str, lang: str) -> str | None:
        key = (word, lang)
        if key not in self.accented_answers:
            self.accented_answers[key] = _real_spell.accented(word, lang)
        return self.accented_answers[key]


SPELL = RecordingSpeller()


# ── Context ──────────────────────────────────────────────────────────────────

def _context(source: str | None, pairs_on: list[str], langs: list[str],
             last_foreign: str | None = None, personal: list[str] | None = None,
             excluded: bool = False) -> dict:
    return {"source": source, "pairs_on": pairs_on, "langs": langs,
            "last_foreign": last_foreign, "personal": personal or [],
            "excluded": excluded}


def _apply(ctx: dict) -> None:
    """Put main/pairs into `ctx` the way the daemon would be."""
    bench_fp._no_user_data()
    empty = frozenset()
    sets = {k: frozenset(v) if ctx["excluded"] else empty for k, v in EXCLUDED.items()}
    pairs.tracker = _main.tracker = MagicMock(
        en_exclusions=sets["en"], th_exclusions=sets["thai"], de_exclusions=sets["de"],
        fr_exclusions=sets["fr"], it_exclusions=sets["it"])
    pairs.personal = _main.personal = _FakeDictionary(ctx["personal"])
    pairs.spell = _main.spell = SPELL
    _main._LANGS = list(ctx["langs"])
    _main._ENABLED_PAIRS = list(ctx["pairs_on"])
    _main._last_foreign_source = ctx["last_foreign"]
    _main._watcher = _FakeWatcher(ctx["source"])
    _main._recompute_active_pair()


def _contexts() -> list[dict]:
    all_pairs = ["en-de", "en-fr", "en-it"]
    out = [
        _context(US, [], []),
        _context(US, [], ["fr", "de", "it"]),
        _context(US, all_pairs, ["de", "fr", "it"]),
        _context(US, all_pairs, ["de", "fr", "it"], last_foreign="com.apple.keylayout.Italian-Pro"),
        _context(THAI, all_pairs, ["de", "fr", "it"]),
        _context(US, [], [], personal=PERSONAL, excluded=True),
    ]
    for source in LATIN_SOURCES:
        pair = pairs.pair_for_source(source)
        out.append(_context(source, [pair.id], [pair.b.code]))
    return out


# ── Inputs ───────────────────────────────────────────────────────────────────

def _mode(tail: str) -> str:
    return "thai" if tail and _main._script_of(tail[0]) == "thai" else "en"


def _thai_keys(rng: random.Random, n: int) -> list[str]:
    freqs = bench_fp._freqs()
    words = sorted(bench_fp._thai_words())
    top = sorted(words, key=lambda w: (-freqs.get(w, 0), w))[:400]
    sample = rng.sample(words, n)
    return ["".join(keyboard_map.THAI_TO_EN[c] for c in w) for w in dict.fromkeys(top + sample)]


def _runs_for(ctx: dict, rng: random.Random) -> list[tuple[str, int]]:
    """(run, switch_idx) inputs worth deciding in `ctx`."""
    source = ctx["source"]
    layout = pairs.foreign_layout(source)
    english = bench_fp._english_sample()
    runs: list[tuple[str, int]] = []
    thai_keys = _thai_keys(rng, 600)
    if layout is not None:
        full = {"German": keyboard_map.GERMAN_FULL, "French": keyboard_map.FRENCH_FULL,
                "French-PC": keyboard_map.FRENCH_PC_FULL, "Italian": keyboard_map.ITALIAN_FULL,
                "Italian-Pro": keyboard_map.ITALIAN_PRO_FULL}[layout.name]
        runs += [("".join(full.get(c, c) for c in keys), 0) for keys in thai_keys]
        runs += [("".join(layout.to_foreign.get(c, c) for c in w), 0) for w in english[:300]]
        spec = bench_fp.LATIN_SPECS[pairs.pair_for_source(source).id]
        runs += [(w, 0) for w in spec.recall_words + spec.homographs]
    else:
        runs += [(keys, 0) for keys in thai_keys]
        runs += [("".join(keyboard_map.KEDMANEE_FULL.get(c, "") for c in w), 0)
                 for w in english[:600]]
        runs += [(t, 0) for t in bench_fp.short_pairs()[:300]]
        runs += [(t, 0) for t in bench_fp.EVERYDAY_TOKENS]
        runs += [(w, 0) for words in bench_fp.FOREIGN_WORDS.values() for w in words]
        runs += [(run, 0) for run in bench_fp._random_runs()[:300]]
        for spec in bench_fp.LATIN_SPECS.values():
            for pol_layout in pairs.LATIN_POLICIES[spec.pair_id].layouts:
                runs += [("".join(pol_layout.to_us.get(c, c) for c in w), 0)
                         for w in spec.recall_words]
            runs += [(w, 0) for w in spec.fp_names + spec.fp_punct + spec.homographs]
        for typed, word in bench_fp.mixed_runs(english[:400]):
            idx = next((i for i, ch in enumerate(typed)
                        if _main._script_of(ch) != _main._script_of(typed[0])), 0)
            runs.append((typed, idx))
        runs += [(p, 0) for p in PERSONAL]
        runs += [("".join(keyboard_map.KEDMANEE_FULL.get(c, c) for c in p), 0) for p in PERSONAL]
        runs += [("c]t", 0), ("vs", 0), ("ฟหก", 0), ("yeit", 0), ("qvec", 0),
                 ("0t;jkwx", 0), (";yoouh0t", 0)]
        runs += [(keys, 0) for keys, _ in bench_fp._short_phrases()[:600]]
    return list(dict.fromkeys(r for r in runs if r[0]))


def export_decide() -> list[dict]:
    rng = random.Random(SEED)
    rows = []
    for ctx in _contexts():
        _apply(ctx)
        for run, idx in _runs_for(ctx, rng):
            tail = run[idx:]
            decision = _main._decide(run, idx, _mode(tail))
            rows.append({"ctx": ctx, "run": run, "switch_idx": idx, "mode": _mode(tail),
                         "out": list(decision) if decision else None})
    return rows


# ── Typing scenarios ─────────────────────────────────────────────────────────

class _Trace:
    """Records every injection the daemon makes while a scenario is typed."""

    def __init__(self, bench: Typebench) -> None:
        self.ops: list[list] = []
        doc = bench.doc
        insert, backspace = doc.insert, doc.backspace

        def post_text(text: str) -> None:
            self.ops.append(["text", text])
            insert(text)

        def post_backspaces(n: int = 1) -> None:
            self.ops.append(["bs", n])
            backspace(n)

        _main._post_text = post_text
        _main._post_backspaces = post_backspaces


def _scenarios() -> list[tuple[dict, str, dict]]:
    """(context, keys typed, typebench options)."""
    base = _context(US, [], [])
    langs = _context(US, [], ["fr", "de"])
    latin = _context(US, ["en-de", "en-fr", "en-it"], ["de", "fr", "it"])
    out: list[tuple[dict, str, dict]] = []
    rng = random.Random(SEED + 1)
    words = _thai_keys(rng, 60)[:120]
    endings = ["  ", " \x1b ", " \b", " x", " \n", "\n"]
    for i, keys in enumerate(words):
        out.append((base, keys + endings[i % len(endings)], {}))
    thai_typed = ["ดนสกำพ", "ะำหะ", "ทำหหฟเำ", "ฟหก"]
    for i, t in enumerate(thai_typed):
        out.append((base, t + endings[i % len(endings)], {}))
    fixed = [
        (base, "8o  ", {}), (base, "c]t  ", {}), (base, "vs  ", {}),
        (base, "0t;jkwx  ", {}), (base, ";yoouh0t  ", {}),   # short phrases (v0.7.2)
        (base, ";yoouh0twxdbos,k]jk  ", {}),         # a whole Thai sentence
        (base, "ดนสกำพ  ", {"panel_open": True}),     # own window: left alone
        (base, "ดนสกำพ  ", {"secure": True}),         # password field
        (base, "fdก  ", {}), (base, "กf[r  ", {}),       # mixed scripts
        (base, "8o\b\b8o  ", {}), (base, "8o \x1b8o  ", {}),
        (langs, "c]t  ", {}), (langs, "bonjour  ", {}), (langs, "etre ", {}),
        (latin, "qvec  ", {}), (latin, "yeit  ", {}), (latin, "perch{  ", {}),
        (_context("com.apple.keylayout.French", ["en-fr"], ["fr"]), "c$t  ", {}),
        (_context("com.apple.keylayout.French", ["en-fr"], ["fr"]), "zhqt  ", {}),
        (_context("com.apple.keylayout.German", ["en-de"], ["de"]), "zes  ", {}),
        (_context(THAI, [], []), "ดนสกำพ  ", {}),
        (_context(US, [], [], personal=PERSONAL), "?ฟแแั  ", {}),
        # The other settings: Enter accepts, Backspace dismisses.
        (base, "8o \n", {"accept_key": "enter"}), (base, "8o  ", {"accept_key": "enter"}),
        (base, "ดนสกำพ \n", {"accept_key": "enter"}),
        (base, "8o \b", {"dismiss_bs": True}), (base, "8o \b\b", {"dismiss_bs": True}),
        (base, "ดนสกำพ \b ", {"dismiss_bs": True}),
    ]
    return out + fixed


def export_typing() -> list[dict]:
    rows = []
    saved_settings = _main._SETTINGS
    for ctx, keys, options in _scenarios():
        settings = {"accept_key": options.get("accept_key", "space"),
                    "dismiss_bs": options.get("dismiss_bs", False)}
        bench_options = {k: v for k, v in options.items() if k not in settings}
        # Pinned: never this machine's settings.json.
        _main._SETTINGS = SimpleNamespace(history_enabled=True, **settings)
        bench = Typebench(speller=SPELL, languages=ctx["langs"],
                          dictionary=ctx["personal"], **bench_options)
        try:
            bench.set_source(ctx["source"], pairs_on=ctx["pairs_on"],
                             last_foreign=ctx["last_foreign"])
            trace = _Trace(bench)
            bench.type(keys)
            rows.append({"ctx": ctx, "options": bench_options, "settings": settings,
                         "keys": keys, "text": bench.text, "popups": list(bench.popups),
                         "ops": trace.ops})
        finally:
            bench.close()
            _main._SETTINGS = saved_settings
    return rows


# ── Phrases ──────────────────────────────────────────────────────────────────

def export_phrase() -> list[dict]:
    rng = random.Random(SEED + 2)
    freqs = bench_fp._freqs()
    common = [w for w, f in sorted(freqs.items(), key=lambda kv: (-kv[1], kv[0]))
              if f >= keyboard_map.COMMON_WORD_MIN_FREQ and w in keyboard_map._THAI_CORPUS][:1500]
    corpus = sorted(keyboard_map._THAI_CORPUS)
    phrases = set()
    while len(phrases) < 2500:
        phrases.add("".join(rng.choice(common) for _ in range(rng.randrange(2, 5))))
    while len(phrases) < 3500:
        phrases.add("".join(rng.choice(corpus) for _ in range(rng.randrange(2, 4))))
    thai_letters = [c for c in keyboard_map.THAI_TO_EN]
    while len(phrases) < 4500:
        phrases.add("".join(rng.choice(thai_letters) for _ in range(rng.randrange(6, 16))))
    return [{"thai": p, "out": pairs._valid_thai_phrase(p)} for p in sorted(phrases)]


# ── Erase (v0.7.3) ───────────────────────────────────────────────────────────

def export_erase() -> list[dict]:
    """erase.cluster_count for the ports: what Zed's one-press-per-cluster costs.

    Measured cases first (2026-10-02, Zed), then corpus words and random runs
    of Thai keys (a mistyped word is often not a valid Thai spelling: ะ้).
    """
    rng = random.Random(SEED + 3)
    corpus = sorted(keyboard_map._THAI_CORPUS)
    thai_letters = [c for c in keyboard_map.THAI_TO_EN]
    texts = {"ยัะ้นื", "ดนสกำพ", "ที่นี่", "ห้อง", "python", "café ", "naïve"}
    while len(texts) < 1500:
        texts.add(rng.choice(corpus))
    while len(texts) < 3000:
        texts.add("".join(rng.choice(thai_letters) for _ in range(rng.randrange(2, 12))))
    return [{"text": t, "codepoints": len(t), "clusters": erase.cluster_count(t)}
            for t in sorted(texts)]


# ── Benchmark inputs ─────────────────────────────────────────────────────────

def export_bench() -> dict:
    """bench_fp.py's inputs and its numbers, for swift/retype-bench to match.

    Its word samples come from Python's own RNG, so they are exported rather
    than re-drawn; the numbers are measured against the live spell checker on
    both sides, so small differences there are macOS's, not the port's.
    """
    bench_fp._no_user_data()
    # Majority-of-three answers here too, or the exported numbers would move
    # between runs the way spell.jsonl did.
    stable = MagicMock(knows=_stable_knows, accented=_real_spell.accented)
    saved = pairs.spell, _main.spell
    pairs.spell = _main.spell = stable
    try:
        return _bench_rows()
    finally:
        pairs.spell, _main.spell = saved


def _bench_rows() -> dict:
    freqs = bench_fp._freqs()
    recall_th = []
    for word in bench_fp._thai_words():
        keys = "".join(keyboard_map.THAI_TO_EN[c] for c in word)
        if 2 <= len(keys) <= 10 and freqs.get(word, 0):
            recall_th.append([keys, word, freqs[word]])
    total_th = sum(freqs.get(w, 0) for w in bench_fp._thai_words()
                   if 2 <= len("".join(keyboard_map.THAI_TO_EN[c] for c in w)) <= 10)
    english = bench_fp._english_sample()
    result = bench_fp.measure()
    latin = {pid: bench_fp.measure_latin(pid) for pid in bench_fp.LATIN_SPECS}
    return {
        "recall_th": sorted(recall_th), "recall_th_total_weight": total_th,
        "english_sample": english,
        "short_pairs": bench_fp.short_pairs(),
        "everyday_tokens": bench_fp.EVERYDAY_TOKENS,
        "foreign_words": bench_fp.FOREIGN_WORDS,
        "random_runs": bench_fp._random_runs(),
        "latin_specs": {pid: {"recall_words": sp.recall_words, "homographs": sp.homographs,
                              "fp_names": sp.fp_names, "fp_punct": sp.fp_punct}
                        for pid, sp in bench_fp.LATIN_SPECS.items()},
        "python": {
            "recall_th": result.recall_th, "recall_th_langs": result.recall_th_langs,
            "recall_en": result.recall_en, "fp_short": result.fp_short,
            "fp_tokens": result.fp_tokens, "fp_foreign": result.fp_foreign,
            "recall_th_by_layout": result.recall_th_by_layout,
            "latin": {pid: {"recall": r.recall, "recall_en": r.recall_en,
                            "fp_collision": r.fp_collision, "fp_names": r.fp_names,
                            "fp_punct": r.fp_punct, "fp_random": r.fp_random}
                      for pid, r in latin.items()},
        },
    }


# ── Tables & corpora ─────────────────────────────────────────────────────────

def tables() -> dict:
    k = keyboard_map
    return {
        # Derived tables are exported as Python built them, not rebuilt in
        # Swift: reverse() keeps the first key per character, and that order
        # does not survive a JSON object.
        "EN_TO_THAI": k.EN_TO_THAI, "THAI_TO_EN": k.THAI_TO_EN,
        "KEDMANEE_FULL": k.KEDMANEE_FULL, "FULL_TO_EN": k.FULL_TO_EN,
        "FULL_TO_US": k._FULL_TO_US,
        "THAI_KEY_CHARS": {name: sorted(k.thai_key_chars(name)) for name in k._FULL_TO_US},
        "US_TO_GERMAN": k.US_TO_GERMAN,
        "FULL": {"German": k.GERMAN_FULL, "French": k.FRENCH_FULL,
                 "French-PC": k.FRENCH_PC_FULL, "Italian": k.ITALIAN_FULL,
                 "Italian-Pro": k.ITALIAN_PRO_FULL},
        "THAI_BAD_START": sorted(k._THAI_BAD_START),
        "THAI_NON_CONSONANT": sorted(k._THAI_NON_CONSONANT),
        "COMMON_WORD_MIN_FREQ": k.COMMON_WORD_MIN_FREQ,
        "CHAT_WORDS": sorted(k._CHAT_WORDS),
        "EN_INTERNET": sorted(pairs._EN_INTERNET),
        "PHRASE_MIN_LEN": pairs.PHRASE_MIN_LEN, "MAX_PHRASE_LEN": pairs.MAX_PHRASE_LEN,
        "DE_MIN_LEN": pairs.DE_MIN_LEN,
        "SHORT_ALLOW": {"de": sorted(pairs.DE_SHORT_ALLOW), "fr": sorted(pairs.FR_SHORT_ALLOW),
                        "it": sorted(pairs.IT_SHORT_ALLOW)},
        "SOURCES": {"en": sorted(pairs._EN_SOURCES), "th": sorted(pairs._TH_SOURCES)},
        "LATIN_PAIRS": [{"id": pid, "code": pol.code, "min_len": pol.min_len,
                         "extra_chars": sorted(pol.extra_chars),
                         "layouts": [{"source": l.source, "name": l.name,
                                      "to_foreign": l.to_foreign, "to_us": l.to_us}
                                     for l in pol.layouts]}
                        for pid, pol in pairs.LATIN_POLICIES.items()],
        "PAIR_ORDER": [p.id for p in pairs.PAIRS],
        "MIXED_MARGIN": _main.MIXED_MARGIN,
        "OUTPUT_WRITES_SPACES": pairs.OUTPUT_WRITES_SPACES,
    }


# ── Writing ──────────────────────────────────────────────────────────────────

def _jsonl(rows: list[dict]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)


def _warm_up() -> None:
    """Ask each language a few throwaway questions first: the one stale
    --check seen after majority-of-three (2026-09-26) came on the first run
    after the spelling service had sat idle."""
    for lang in ("fr", "de", "it"):
        for word in ("bonjour", "haus", "ciao", "carta", "musik"):
            _real_spell.knows(word, lang)
    _real_spell.forget()


def build() -> dict[Path, str]:
    """Every file this script writes, with its content."""
    _warm_up()
    bench = export_bench()      # first: its live-speller numbers must not see RecordingSpeller
    decide = export_decide()
    typing = export_typing()
    phrase = export_phrase()
    spell_rows = ([{"kind": "knows", "word": w, "lang": l, "out": a}
                   for (w, l), a in sorted(SPELL.knows_answers.items())]
                  + [{"kind": "accented", "word": w, "lang": l, "out": a}
                     for (w, l), a in sorted(SPELL.accented_answers.items())])
    freqs = keyboard_map._THAI_FREQ
    return {
        GOLDEN / "decide.jsonl": _jsonl(decide),
        GOLDEN / "typing.jsonl": _jsonl(typing),
        GOLDEN / "phrase.jsonl": _jsonl(phrase),
        GOLDEN / "erase.jsonl": _jsonl(export_erase()),
        GOLDEN / "spell.jsonl": _jsonl(spell_rows),
        GOLDEN / "bench.json": json.dumps(bench, ensure_ascii=False, sort_keys=True) + "\n",
        RESOURCES / "tables.json": json.dumps(tables(), ensure_ascii=False, sort_keys=True,
                                              indent=1) + "\n",
        RESOURCES / "thai_words.txt": "".join(w + "\n" for w in sorted(keyboard_map._THAI_CORPUS)),
        RESOURCES / "tnc_freq.tsv": "".join("%s\t%d\n" % (w, f) for w, f in sorted(freqs.items())),
        # /usr/share/dict/words as lexicon.english_words() reads it (lower-cased,
        # de-duplicated). Windows has no such file; Webster's 2nd is public domain.
        WIN_RESOURCES / "english_words.txt": "".join(
            w + "\n" for w in sorted(__import__("lexicon").english_words())),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                    help="exit 1 if the files on disk differ from a fresh export")
    args = ap.parse_args()
    files = build()
    stale = [p for p, text in files.items()
             if not p.exists() or p.read_text(encoding="utf-8") != text]
    if args.check:
        for p in stale:
            print("stale: %s" % p.relative_to(_DIR))
        sys.exit(1 if stale else 0)
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print("%-58s %7d lines" % (path.relative_to(_DIR), text.count("\n")))


if __name__ == "__main__":
    main()
