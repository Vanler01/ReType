"""How many Backspace presses erase a piece of text in the app in front (v0.7.3).

Apps do not agree on what one Backspace removes. Measured on 2026-10-02 with
"ABC" + the Thai text, pressing Backspace once at a time:

- TextEdit / Notes (AppKit) and Safari (WebKit): one code point. ``ยัะ้นื``
  (``python`` typed on the Thai layout) takes 6 presses.
- Zed: one grapheme cluster — a letter with its vowel and tone marks.
  ``ยัะ้นื`` is 3 clusters (ยั · ะ้ · นื), so the 6 presses Retype sent ate
  the 3 characters before the word. ``ดนสกำพ`` is 5 (กำ is one: ำ joins).

The decision layer always speaks in code points (what was typed); this module
turns that into key presses for the app at hand. Pure: no AppKit here.
"""
from __future__ import annotations

import unicodedata

#: Apps where one Backspace removes a whole grapheme cluster (measured, see above).
CLUSTER_APPS: frozenset[str] = frozenset({
    "dev.zed.Zed",
    "dev.zed.Zed-Preview",
})

# Unicode Grapheme_Cluster_Break=SpacingMark letters that are not category Mc:
# Thai SARA AM and Lao AM join the letter before them (กำ is one cluster).
_SPACING_MARKS = frozenset("ำຳ")
_ZWJ = "‍"


def _extends(ch: str) -> bool:
    """True if ch belongs to the cluster before it instead of starting one."""
    if ch in _SPACING_MARKS or ch == _ZWJ:
        return True
    if "︀" <= ch <= "️":                      # variation selectors
        return True
    return unicodedata.category(ch) in ("Mn", "Me", "Mc")


def cluster_count(text: str) -> int:
    """Number of grapheme clusters in text (Thai, Lao and Latin; not emoji ZWJ art)."""
    count = 0
    for i, ch in enumerate(text):
        if i == 0 or not _extends(ch):
            count += 1
    return count


def by_cluster(bundle_id: str | None) -> bool:
    """True if the app deletes one grapheme cluster per Backspace."""
    return bool(bundle_id) and bundle_id in CLUSTER_APPS


def presses(text: str, cluster: bool) -> int:
    """Backspace presses that erase text: one per code point, or per cluster."""
    return cluster_count(text) if cluster else len(text)
