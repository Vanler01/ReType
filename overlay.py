"""
Native macOS floating suggestion panel.
- NSWindowCollectionBehaviorCanJoinAllSpaces  → visible on every Desktop/Space
- Positions itself just below the text caret when the app reports it through
  Accessibility, else low and centred on the screen with the mouse cursor
- Never steals focus (NSNonactivatingPanelMask + setIgnoresMouseEvents_)
"""

from AppKit import (
    NSPanel, NSTextField, NSColor, NSFont, NSEvent,
    NSFloatingWindowLevel, NSNonactivatingPanelMask, NSBorderlessWindowMask,
    NSBackingStoreBuffered, NSScreen,
)
from Foundation import NSMakeRect

from caret import Rect, popup_origin

_W, _H = 440, 44

# Appears on ALL Spaces simultaneously — key fix for multi-desktop
_COLLECTION_ALL_SPACES = 1 << 0   # NSWindowCollectionBehaviorCanJoinAllSpaces


class SuggestionOverlay:
    def __init__(self) -> None:
        self._window: NSPanel | None = None
        self._label: NSTextField | None = None
        self._build()

    def _build(self) -> None:
        self._window = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, _W, _H),
            NSBorderlessWindowMask | NSNonactivatingPanelMask,
            NSBackingStoreBuffered,
            False,
        )
        self._window.setFloatingPanel_(True)
        self._window.setLevel_(NSFloatingWindowLevel)
        self._window.setCollectionBehavior_(_COLLECTION_ALL_SPACES)
        self._window.setBackgroundColor_(
            NSColor.colorWithRed_green_blue_alpha_(0.08, 0.08, 0.08, 0.93)
        )
        self._window.setOpaque_(False)
        self._window.setHasShadow_(True)
        self._window.setIgnoresMouseEvents_(True)

        self._label = NSTextField.alloc().initWithFrame_(
            NSMakeRect(14, 11, _W - 28, 22)
        )
        self._label.setBezeled_(False)
        self._label.setDrawsBackground_(False)
        self._label.setEditable_(False)
        self._label.setSelectable_(False)
        self._label.setTextColor_(NSColor.whiteColor())
        self._label.setFont_(NSFont.systemFontOfSize_(13.0))

        self._window.contentView().addSubview_(self._label)

    def _active_screen(self):
        """Return the NSScreen that contains the mouse cursor."""
        try:
            pt = NSEvent.mouseLocation()
            for s in NSScreen.screens():
                f = s.frame()
                if (f.origin.x <= pt.x <= f.origin.x + f.size.width and
                        f.origin.y <= pt.y <= f.origin.y + f.size.height):
                    return s
        except Exception:
            pass
        return NSScreen.mainScreen()

    def _screen_containing(self, x: float, y: float):
        """The NSScreen whose frame holds Cocoa point (x, y), or None."""
        for s in NSScreen.screens():
            f = s.frame()
            if (f.origin.x <= x <= f.origin.x + f.size.width and
                    f.origin.y <= y <= f.origin.y + f.size.height):
                return s
        return None

    def _origin_at_caret(self, caret: Rect) -> tuple[float, float] | None:
        """Popup origin just below the caret (see caret.popup_origin), or None
        when the caret is on no known screen."""
        screens = NSScreen.screens()
        if not screens:   # briefly empty while displays sleep or reconnect
            return None
        primary_h = screens[0].frame().size.height
        cx, cy, _, ch = caret
        s = self._screen_containing(cx, primary_h - cy - ch / 2)
        if s is None:
            return None
        f = s.visibleFrame()
        frame = (f.origin.x, f.origin.y, f.size.width, f.size.height)
        return popup_origin(caret, primary_h, frame, (_W, _H))

    def show(self, suggestion: str, hint: str = "Space=accept  Esc=dismiss",
             caret: Rect | None = None) -> None:
        """Show the popup below `caret` (an Accessibility rect from
        caret.caret_rect) when given, else centred low on the mouse's screen."""
        self._label.setStringValue_(f"⌨  {suggestion}    {hint}")
        origin = self._origin_at_caret(caret) if caret else None
        if origin is None:
            f = self._active_screen().frame()
            origin = (f.origin.x + (f.size.width - _W) / 2, f.origin.y + 60)
        self._window.setFrameOrigin_(origin)
        self._window.orderFront_(None)

    def hide(self) -> None:
        if self._window:
            self._window.orderOut_(None)

    @property
    def visible(self) -> bool:
        return bool(self._window and self._window.isVisible())
