"""Tests for v0.7's German pair wired into main.py itself — the buffer gate,
_decide()'s fallback to pairs.en_de, and tracker/history recording under its
own "de" tag (plan §2.4/§2.6/§2.9). pairs.en_de's own policy numbers are
tests/test_pair_de.py's job, not this file's — this one is about main.py
actually reaching that policy when the active pair says to.
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock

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


class TestBufferAcceptsGermanExtraChars:
    def test_umlaut_survives_into_the_suggestion(self, bench):
        # Without the buffer gate reading _active_extra_chars, "ü" would hit
        # main._callback's else-branch and clear the buffer mid-word — the
        # exact bug this v0.7 wiring fixes.
        speller = FakeSpeller(known={"für"})
        b = bench(pair="en-de:en", speller=speller)
        assert b.type("f[r  ").text == "für "

    def test_umlaut_ignored_when_en_de_is_not_the_active_pair(self, bench):
        # Same characters, but nothing says en-de is active (the default,
        # matching every pre-v0.7 test) — "ü" is not a Kedmanee/ASCII key, so
        # the buffer breaks on it exactly as it always has.
        b = bench()
        assert b.type("f[r  ").text == "f[r  "


class TestDecideFallsThroughToEnDe:
    def test_meant_german_offered_when_en_th_has_nothing_to_say(self, bench):
        speller = FakeSpeller(known={"zeit"})
        b = bench(pair="en-de:en", speller=speller)
        assert b.type("yeit  ").text == "zeit "

    def test_meant_english_offered_when_german_is_active(self, bench):
        b = bench(pair="en-de:de")
        assert b.type("zes  ").text == "yes "

    def test_en_th_still_wins_when_it_has_an_answer(self, bench):
        # en-de must only ever be tried after en_th returns None (§2.3) —
        # "8o" is a real Direction-B Thai hit regardless of which pair is
        # also active.
        b = bench(pair="en-de:en")
        assert b.type("8o  ").text == "คน"

    def test_not_offered_at_all_when_en_de_is_not_active(self, bench):
        # Same keys as the first test, but no pair set (plain en-th, the
        # default) — nothing recognises "yeit" as anything.
        b = bench()
        assert b.type("yeit  ").text == "yeit  "


class TestRecordModeIsDeNotEn:
    def test_dismissing_a_german_pair_suggestion_learns_into_de_exclusions(self, bench):
        speller = FakeSpeller(known={"zeit"})
        b = bench(pair="en-de:en", speller=speller)
        b.type("yeit ")             # Space opens the popup ("zeit" offered)
        b.type("\x1b")              # Esc dismisses it
        pairs.tracker.record_dismiss.assert_called_once_with("yeit", "de")

    def test_accepting_records_de_not_en(self, bench):
        speller = FakeSpeller(known={"zeit"})
        b = bench(pair="en-de:en", speller=speller)
        b.type("yeit  ")
        pairs.tracker.record_accept.assert_called_once_with("yeit", "de")


class TestMixedIsSkippedForEnDe:
    def test_thai_run_glued_to_a_german_run_does_not_reach_mixed_best(self, bench, monkeypatch):
        # Pair.mixed=False (§2.7): once en-de has answered, a Thai→Latin
        # switch mid-buffer must not hand the whole run to mixed.best(),
        # which knows nothing about the German table.
        import main as _main
        called = []
        monkeypatch.setattr(_main.mixed, "best", lambda *a, **k: called.append(1) or None)
        b = bench(pair="en-de:en", speller=FakeSpeller(known={"für"}))
        b.type("ก").type("f[r  ")   # a Thai char glued straight to a German run
        assert called == []

    def test_mixed_still_runs_on_us_when_en_de_has_no_answer(self, bench, monkeypatch):
        # v0.7.0 skipped mixed.best() whenever en-de was the active pair —
        # on US/ABC that is always, once en-de is on — so turning it on
        # quietly switched off every word typed across a Thai/English switch
        # (v0.7.1). Only an actual en-de answer should stand in its way.
        import main as _main
        called = []
        monkeypatch.setattr(_main.mixed, "best", lambda *a, **k: called.append(1) or None)
        b = bench(pair="en-de:en", speller=FakeSpeller(known=set()))
        b.type("ก").type("f[r  ")
        assert called == [1]


class _FakeWatcher:
    """A stand-in for inputsource.Watcher with a settable .current — enough
    to drive main._recompute_active_pair() through its real logic, unlike
    Typebench.set_pair() (used by every test above), which pokes
    _main._active_pair directly and so cannot catch a bug in how
    _recompute_active_pair() derives it (code-reviewer, 2026-09-21: this is
    exactly how CRITICAL finding #1 — en-de's _meant_german direction being
    permanently unreachable — slipped past every test in this file)."""

    def __init__(self, current: str | None) -> None:
        self.current = current

    def refresh(self) -> None:
        pass


class TestRealActivePairResolution:
    """main._recompute_active_pair() is what the real daemon calls (from the
    5s poll, a notification, tap-disable recovery, and pause/resume) — every
    other test in this file goes through Typebench.set_pair()'s alias
    shortcut instead, which sets _main._active_pair directly and would stay
    green even if this function were broken. These drive the real thing."""

    @pytest.fixture(autouse=True)
    def _cleanup(self):
        import main as _main
        saved = (_main._watcher, _main._active_source, _main._active_pairs,
                 _main._active_extra_chars, _main._ENABLED_PAIRS)
        yield
        (_main._watcher, _main._active_source, _main._active_pairs,
         _main._active_extra_chars, _main._ENABLED_PAIRS) = saved

    def test_us_active_and_en_de_enabled_resolves_to_en_de(self):
        # The shared English source: pairs.pair_for_source() alone would
        # always answer EN_TH here (en-th is registered first and claims the
        # same source) — _recompute_active_pair() must not just delegate to
        # it, or "US active, QWERTZ muscle memory" can never be offered.
        import main as _main
        _main._watcher = _FakeWatcher("com.apple.keylayout.US")
        _main._ENABLED_PAIRS = ["en-de"]
        _main._recompute_active_pair()
        assert _main._active_pairs == (pairs.EN_DE,)

    def test_us_active_and_en_de_not_enabled_resolves_to_nothing(self):
        import main as _main
        _main._watcher = _FakeWatcher("com.apple.keylayout.US")
        _main._ENABLED_PAIRS = []
        _main._recompute_active_pair()
        assert _main._active_pairs == ()

    def test_german_active_and_en_de_enabled_resolves_to_en_de(self):
        import main as _main
        _main._watcher = _FakeWatcher("com.apple.keylayout.German")
        _main._ENABLED_PAIRS = ["en-de"]
        _main._recompute_active_pair()
        assert _main._active_pairs == (pairs.EN_DE,)
        # German's own letters, plus what German types at Kedmanee's letter
        # keys — en-th reads a Thai word typed there too (v0.7.1).
        import keyboard_map
        assert _main._active_extra_chars == (pairs.DE_EXTRA_CHARS
                                             | keyboard_map.thai_key_chars("German"))

    def test_thai_active_resolves_to_nothing_regardless_of_en_de(self):
        import main as _main
        _main._watcher = _FakeWatcher("com.apple.keylayout.Thai")
        _main._ENABLED_PAIRS = ["en-de"]
        _main._recompute_active_pair()
        assert _main._active_pairs == ()

    def test_meant_german_actually_fires_end_to_end_through_the_real_resolver(self, bench):
        # The full path CRITICAL #1 broke: real resolver derives
        # _active_pair, then _decide() falls through to it. Typebench's own
        # set_pair(None) runs during construction and would reset
        # _active_pair to None, so the resolver call must come after.
        import main as _main
        speller = FakeSpeller(known={"zeit"})
        b = bench(pair=None, speller=speller)
        _main._watcher = _FakeWatcher("com.apple.keylayout.US")
        _main._ENABLED_PAIRS = ["en-de"]
        _main._recompute_active_pair()
        assert b.type("yeit  ").text == "zeit "


class TestEnablingAPairImpliesItsLanguage:
    """The pair's own policy asks macOS's German dictionary about every word
    it sees, but en-th's "is this an intentional foreign word?" gate only knew
    about languages turned on by name — so with en-de on and `--lang add de`
    not run, a German word typed on the German layout was still a Direction-B
    candidate ("auf" → "ฟีด", measured 2026-09-21)."""

    def test_en_de_adds_german(self):
        import main as _main
        assert _main._effective_langs([], ["en-de"]) == ["de"]

    def test_it_is_not_added_twice(self):
        import main as _main
        assert _main._effective_langs(["de"], ["en-de"]) == ["de"]

    def test_languages_named_by_the_user_come_first_and_stay(self):
        import main as _main
        assert _main._effective_langs(["fr"], ["en-de"]) == ["fr", "de"]

    def test_nothing_is_implied_by_a_pair_that_is_off(self):
        import main as _main
        assert _main._effective_langs(["fr"], []) == ["fr"]

    def test_english_and_thai_are_never_implied(self):
        # en-th is always on, and neither of its sides may become a
        # "language": NSSpellChecker accepts "df" and "vs" as English, which
        # is what would kill Direction B (v0.6.0's rule), and Thai is
        # validated against the PyThaiNLP corpus instead.
        import main as _main
        assert _main._pair_languages(["en-th", "en-de"]) == ["de"]

    def test_the_poll_picks_up_a_pair_enabled_by_the_cli(self, monkeypatch):
        import main as _main
        monkeypatch.setattr(_main, "_LANGS", [])
        monkeypatch.setattr(_main, "_ENABLED_PAIRS", [])
        monkeypatch.setattr(_main, "_settings_mtime", 0.0)
        monkeypatch.setattr(_main, "settings_mtime", lambda: 123.0)
        monkeypatch.setattr(_main, "Settings",
                            lambda: MagicMock(languages=[], enabled_pairs=["en-de"]))
        monkeypatch.setattr(_main.personal, "reload_if_changed", lambda: False)
        monkeypatch.setattr(_main, "callLater", MagicMock())
        monkeypatch.setattr(_main, "_poll_active_pair", lambda: None)
        monkeypatch.setattr(_main.inputsource, "enabled_sources", lambda: frozenset())
        _main._poll_external_changes()
        assert _main._ENABLED_PAIRS == ["en-de"]
        assert _main._LANGS == ["de"]
