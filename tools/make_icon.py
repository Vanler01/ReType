#!/usr/bin/env python3
"""
Render assets/Retype.icns from an SF Symbol — run by build_app.sh.

The app has no hand-drawn artwork, and a bare template glyph looks wrong as an
app icon (it is meant for the menu bar, where the system tints it). So the
glyph is drawn white on the usual macOS rounded square instead, at every size
`iconutil` wants.

Nothing here runs in the daemon; it needs a window server, so it is a build
step, not an import.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

SYMBOL = "keyboard"

#: (point size, @2x?) for each file in the .iconset.
SIZES = [(16, False), (16, True), (32, False), (32, True),
         (128, False), (128, True), (256, False), (256, True),
         (512, False), (512, True)]

#: Proportions taken from Apple's own icon grid: the square is inset from the
#: canvas, and its corner radius is a fixed share of its width.
INSET = 0.098
CORNER = 0.2237
GLYPH = 0.52        # share of the square's width the glyph may occupy


def _symbol(size: float):
    """The SF Symbol as a white image `size` points wide, or None."""
    from AppKit import (NSColor, NSCompositeSourceAtop, NSCompositeSourceOver,
                        NSImage, NSMakeRect)

    base = NSImage.imageWithSystemSymbolName_accessibilityDescription_(SYMBOL, None)
    if base is None:
        return None
    ratio = base.size().height / base.size().width
    rect = NSMakeRect(0, 0, size, size * ratio)
    glyph = NSImage.alloc().initWithSize_((size, size * ratio))
    glyph.lockFocus()
    base.drawInRect_fromRect_operation_fraction_(rect, ((0, 0), (0, 0)),
                                                NSCompositeSourceOver, 1.0)
    NSColor.whiteColor().set()
    from AppKit import NSRectFillUsingOperation
    NSRectFillUsingOperation(rect, NSCompositeSourceAtop)
    glyph.unlockFocus()
    return glyph


def render(pixels: int) -> bytes:
    """One PNG of the icon, `pixels` on a side."""
    from AppKit import (NSBitmapImageRep, NSColor, NSCompositeSourceOver,
                        NSGradient, NSImage, NSMakeRect, NSPNGFileType)
    from AppKit import NSBezierPath

    image = NSImage.alloc().initWithSize_((pixels, pixels))
    image.lockFocus()

    inset = pixels * INSET
    side = pixels - 2 * inset
    square = NSMakeRect(inset, inset, side, side)
    path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        square, side * CORNER, side * CORNER)
    top = NSColor.colorWithSRGBRed_green_blue_alpha_(0.29, 0.44, 0.94, 1.0)
    bottom = NSColor.colorWithSRGBRed_green_blue_alpha_(0.16, 0.24, 0.66, 1.0)
    NSGradient.alloc().initWithStartingColor_endingColor_(top, bottom) \
        .drawInBezierPath_angle_(path, 270.0)

    glyph = _symbol(side * GLYPH)
    if glyph is not None:
        w, h = glyph.size()
        where = NSMakeRect(inset + (side - w) / 2, inset + (side - h) / 2, w, h)
        glyph.drawInRect_fromRect_operation_fraction_(
            where, ((0, 0), (0, 0)), NSCompositeSourceOver, 1.0)

    rep = NSBitmapImageRep.alloc().initWithFocusedViewRect_(
        NSMakeRect(0, 0, pixels, pixels))
    image.unlockFocus()
    return bytes(rep.representationUsingType_properties_(NSPNGFileType, None))


def build(out: Path) -> None:
    """Write the .icns to `out`."""
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "Retype.iconset"
        iconset.mkdir()
        for size, retina in SIZES:
            name = "icon_%dx%d%s.png" % (size, size, "@2x" if retina else "")
            (iconset / name).write_bytes(render(size * (2 if retina else 1)))
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out)],
                       check=True)


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else \
        Path(__file__).resolve().parent.parent / "assets" / "Retype.icns"
    build(target)
    print("✓ %s (%d bytes)" % (target, target.stat().st_size))
