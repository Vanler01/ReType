"""
Where the text caret is on screen, via the Accessibility API — used to place
the suggestion popup next to what the user is typing.

Only positions are read (the selected range's location/length and its screen
bounds), never text. Many apps answer; some (terminals, games, a few Electron
builds) don't, and the caller then falls back to the fixed position.
"""
from __future__ import annotations

Rect = tuple[float, float, float, float]   # x, y, width, height

# This runs on the main run loop, which also services the event tap: a slow
# app must not hold it for the ~6 s default. Set here rather than relying on
# main.py having set the global timeout first.
_AX_TIMEOUT_S = 0.25

try:
    from ApplicationServices import (
        AXUIElementCopyAttributeValue,
        AXUIElementCopyParameterizedAttributeValue,
        AXUIElementCreateSystemWide,
        AXUIElementSetMessagingTimeout,
        AXValueCreate,
        AXValueGetValue,
        kAXValueCFRangeType,
        kAXValueCGRectType,
    )
    _SYSWIDE = AXUIElementCreateSystemWide()
    AXUIElementSetMessagingTimeout(_SYSWIDE, _AX_TIMEOUT_S)
    _AVAILABLE = True
except ImportError:
    _AVAILABLE = False


def _bounds_for(el: object, location: int, length: int) -> Rect | None:
    rng = AXValueCreate(kAXValueCFRangeType, (location, length))
    err, value = AXUIElementCopyParameterizedAttributeValue(el, "AXBoundsForRange", rng, None)
    if err != 0 or value is None:
        return None
    ok, rect = AXValueGetValue(value, kAXValueCGRectType, None)
    if not ok:
        return None
    (x, y), (w, h) = rect
    if w == 0 and h == 0:
        return None   # some apps answer a zero rect for an empty range
    return (float(x), float(y), float(w), float(h))


def caret_rect(root: object | None = None) -> Rect | None:
    """Screen rect of the caret in Accessibility coordinates (origin at the
    top-left of the primary display, y growing downward), or None.

    `root` is where to look for the focused element — the system-wide element
    (the frontmost app) by default, or one application's element.
    """
    if not _AVAILABLE:
        return None
    try:
        err, el = AXUIElementCopyAttributeValue(
            _SYSWIDE if root is None else root, "AXFocusedUIElement", None
        )
        if err != 0 or el is None:
            return None
        err, rng = AXUIElementCopyAttributeValue(el, "AXSelectedTextRange", None)
        if err != 0 or rng is None:
            return None
        ok, (location, length) = AXValueGetValue(rng, kAXValueCFRangeType, None)
        if not ok:
            return None
        # An empty selection has no width of its own; the character just
        # before the caret has real bounds and sits on the same line.
        rect = _bounds_for(el, location, length)
        if rect is None and location > 0:
            rect = _bounds_for(el, location - 1, 1)
        return rect
    except (ValueError, TypeError):
        return None


def popup_origin(
    caret: Rect,
    primary_height: float,
    screen_frame: Rect,
    size: tuple[float, float],
    gap: float = 6.0,
) -> tuple[float, float]:
    """Cocoa origin (bottom-left, y up) for a popup of `size` just below the
    caret, flipped above it when there is no room below, clamped to
    `screen_frame` (a Cocoa rect of the screen the caret is on)."""
    cx, cy, _, ch = caret
    pw, ph = size
    sx, sy, sw, sh = screen_frame
    caret_bottom = primary_height - (cy + ch)   # Cocoa y of the caret's bottom edge
    caret_top = primary_height - cy
    y = caret_bottom - gap - ph
    if y < sy:
        y = caret_top + gap
    y = min(max(y, sy), sy + sh - ph)
    x = min(max(cx, sx), sx + sw - pw)
    return (x, y)
