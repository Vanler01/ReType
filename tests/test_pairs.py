"""Tests for the pairs.py framework itself (Side/Pair, the source-id lookup,
and keyboard_map.reverse()) — not the en-th policy's numbers, which
tests/test_suggestion.py already locks down and this file must not touch.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import keyboard_map
import pairs


def test_import_keyboard_map_never_asserts():
    """Kedmanee Thai has zero collisions today, but the old `assert` at import
    time would take the whole daemon down over one bad key in a future
    layout. Collisions are reported, not raised."""
    assert keyboard_map.EN_TO_THAI_COLLISIONS == []
    assert keyboard_map.FULL_TO_EN_COLLISIONS == []


class TestReverse:
    def test_no_collision(self):
        reversed_table, collisions = keyboard_map.reverse({"a": "1", "b": "2"})
        assert reversed_table == {"1": "a", "2": "b"}
        assert collisions == []

    def test_collision_is_reported_not_raised(self):
        # Two keys typing the same character (a dead key merging two inputs).
        reversed_table, collisions = keyboard_map.reverse({"a": "x", "b": "x"})
        assert reversed_table == {"x": "a"}          # first key wins
        assert collisions == [("x", "a", "b")]

    def test_thai_layout_has_no_real_collisions(self):
        """The measured guarantee the old `assert` used to give."""
        _, collisions = keyboard_map.reverse(keyboard_map.KEDMANEE_FULL)
        assert collisions == []


class TestPairForSource:
    def test_en_th_sources_resolve_to_en_th(self):
        assert pairs.pair_for_source("com.apple.keylayout.Thai") is pairs.EN_TH
        assert pairs.pair_for_source("com.apple.keylayout.US") is pairs.EN_TH
        assert pairs.pair_for_source("com.apple.keylayout.ABC") is pairs.EN_TH

    def test_unknown_source_resolves_to_nothing(self):
        assert pairs.pair_for_source("com.apple.keylayout.Dvorak") is None
        assert pairs.pair_for_source(None) is None

    def test_a_source_in_two_pairs_returns_the_first_registered(self, monkeypatch):
        # The English side is shared with every future Latin pair (v0.7 §2.3:
        # en-th's policy always runs first). Simulate that with a second,
        # synthetic pair sharing en-th's English source, registered after it.
        decoy = pairs.Pair(
            id="en-decoy",
            a=pairs.Side(code="en", sources=frozenset({"com.apple.keylayout.US"}),
                         writes_spaces=True, min_len=4),
            b=pairs.Side(code="xx", sources=frozenset({"com.apple.keylayout.Decoy"}),
                         writes_spaces=True, min_len=4),
            table={},
            policy=lambda word, mode: None,
            mixed=False,
            default_on=False,
        )
        monkeypatch.setattr(pairs, "PAIRS", [pairs.EN_TH, decoy])
        assert pairs.pair_for_source("com.apple.keylayout.US") is pairs.EN_TH

    def test_en_de_registered_and_its_german_source_resolves(self):
        # en-de's English side is the same shared source, so this only
        # confirms it via en-th first (§2.3) — the German-specific source is
        # the one that actually distinguishes the two pairs.
        assert pairs.EN_DE in pairs.PAIRS
        assert pairs.pair_for_source("com.apple.keylayout.US") is pairs.EN_TH
        assert pairs.pair_for_source("com.apple.keylayout.German") is pairs.EN_DE

    def test_en_de_is_off_by_default(self):
        assert pairs.EN_DE.default_on is False
        assert pairs.EN_TH.default_on is True
