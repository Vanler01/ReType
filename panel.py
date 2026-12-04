"""
The window behind "Swap History…" and "My Words…" in the menu bar.

Two modes in one panel: the list of swaps (searchable, like a clipboard
history) and the personal dictionary (add / remove your own words).

Cocoa notes, following the precedents in this repo:
- A plain NSWindow, and opening it activates the app — unlike the suggestion
  overlay, which must never take focus. It used to be a non-activating panel
  (as in morse-code/overlay.py), which left Retype an inactive accessory app:
  the window opened behind the app in front, and the input-source switch key
  (Globe / Ctrl+Space) went to that other app, so the My Words field could only
  change language from the menu bar (v0.7.0).
- While the window is open the app is a regular one — Dock icon, Cmd+Tab,
  click-to-front like any app — and goes back to being menu-bar-only when the
  window closes. An accessory app has no menu bar of its own, so the window
  also installs a small main menu: without an Edit menu, Cmd+V/C/X/A/Z do
  nothing in a text field, and without a Window menu Cmd+W does not close.
- Rows are laid out by hand as NSButtons with retained NSObject targets
  (num-to-text/overlay.py); Cocoa does not retain a target, and this repo has
  no NSTableView anywhere.
- Everything decidable lives in history.py / personal.py as pure functions;
  this file only renders them.
"""
from __future__ import annotations

from collections.abc import Callable

from AppKit import (
    NSBackingStoreBuffered,
    NSButton,
    NSClosableWindowMask,
    NSColor,
    NSFont,
    NSApplication,
    NSMakeRect,
    NSMenu,
    NSMenuItem,
    NSMiniaturizableWindowMask,
    NSPasteboard,
    NSPasteboardTypeString,
    NSScreen,
    NSScrollView,
    NSTextField,
    NSTitledWindowMask,
    NSView,
    NSWindow,
)
from Foundation import NSObject

from history import filter_entries, row_text
from personal import THAI

HISTORY = "history"
DICTIONARY = "dictionary"

_W, _H = 620, 460
_ROW_H = 34
_PAD = 12
_MAX_ROWS = 60

# NSApplicationActivationPolicy values: a Dock icon while the window is open,
# menu-bar-only (the LSUIElement state the app starts in) otherwise.
_POLICY_REGULAR = 0
_POLICY_ACCESSORY = 1

# (menu title, [(item title, action selector, key equivalent)]). Cocoa routes
# these selectors to the focused text field by itself; "" means no shortcut.
_MAIN_MENU = [
    ("Retype", [("Hide Retype", "hide:", "h")]),
    ("Edit", [("Undo", "undo:", "z"), ("Redo", "redo:", "Z"), None,
              ("Cut", "cut:", "x"), ("Copy", "copy:", "c"), ("Paste", "paste:", "v"),
              ("Select All", "selectAll:", "a")]),
    ("Window", [("Minimize", "performMiniaturize:", "m"),
                ("Close", "performClose:", "w")]),
]


def copy_to_clipboard(text: str) -> None:
    """Put `text` on the clipboard (a clipboard manager will pick it up)."""
    board = NSPasteboard.generalPasteboard()
    board.clearContents()
    board.setString_forType_(text, NSPasteboardTypeString)


class _Target(NSObject):
    """Retained button target — Cocoa does not keep one alive for us."""

    def initWithAction_(self, action):
        self = self.init()  # noqa: PLW0642 — PyObjC initializer idiom
        if self is not None:
            self._action = action
        return self

    def fire_(self, sender):
        self._action()


class _SearchDelegate(NSObject):
    """Re-renders the list on every keystroke in the search field."""

    def initWithAction_(self, action):
        self = self.init()  # noqa: PLW0642 — PyObjC initializer idiom
        if self is not None:
            self._action = action
        return self

    def controlTextDidChange_(self, notification):
        self._action()


class _WindowDelegate(NSObject):
    """Tells the panel when its window closes (red button, Cmd+W)."""

    def initWithAction_(self, action):
        self = self.init()  # noqa: PLW0642 — PyObjC initializer idiom
        if self is not None:
            self._action = action
        return self

    def windowWillClose_(self, notification):
        self._action()


def _main_menu() -> NSMenu:
    """The menu bar shown while the window is focused — see the module notes."""
    bar = NSMenu.alloc().init()
    for title, items in _MAIN_MENU:
        menu = NSMenu.alloc().initWithTitle_(title)
        for item in items:
            if item is None:
                menu.addItem_(NSMenuItem.separatorItem())
                continue
            name, action, key = item
            menu.addItemWithTitle_action_keyEquivalent_(name, action, key)
        holder = NSMenuItem.alloc().init()
        holder.setSubmenu_(menu)
        bar.addItem_(holder)
    return bar


class SwapPanel:
    """One window, two modes. `actions` are plain callables the daemon owns."""

    def __init__(self, entries: Callable[[], list[dict]],
                 words: Callable[[], list[dict]],
                 add_word: Callable[[str, bool], object],
                 remove_word: Callable[[str], bool],
                 never_suggest: Callable[[str, str], None],
                 clear_history: Callable[[], None]) -> None:
        self._entries = entries
        self._words = words
        self._add_word = add_word
        self._remove_word = remove_word
        self._never_suggest = never_suggest
        self._clear_history = clear_history
        self._mode = HISTORY
        self._message = ""
        self._pending_word = ""      # word awaiting an "add anyway" confirmation
        self._targets: list[object] = []        # row buttons, rebuilt per render
        self._footer_targets: list[object] = []  # footer buttons, rebuilt per footer
        self._window = None
        self._build()

    # ── Window ────────────────────────────────────────────────────────────────

    def _build(self) -> None:
        screen = NSScreen.mainScreen()
        if screen is None:     # no display attached (headless session)
            rect = NSMakeRect(0, 0, _W, _H)
        else:
            frame = screen.frame()
            rect = NSMakeRect((frame.size.width - _W) / 2,
                              (frame.size.height - _H) / 2, _W, _H)
        self._window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, NSTitledWindowMask | NSClosableWindowMask | NSMiniaturizableWindowMask,
            NSBackingStoreBuffered, False)
        self._window.setTitle_("Retype")
        self._window.setReleasedWhenClosed_(False)
        self._delegate = _WindowDelegate.alloc().initWithAction_(self._closed)
        self._window.setDelegate_(self._delegate)
        self._menu = _main_menu()

        self._search = NSTextField.alloc().initWithFrame_(
            NSMakeRect(_PAD, _H - 40, _W - 2 * _PAD, 24))
        self._search_delegate = _SearchDelegate.alloc().initWithAction_(self.refresh)
        self._search.setDelegate_(self._search_delegate)

        self._scroll = NSScrollView.alloc().initWithFrame_(
            NSMakeRect(_PAD, 46, _W - 2 * _PAD, _H - 100))
        self._scroll.setHasVerticalScroller_(True)
        self._scroll.setDrawsBackground_(False)

        self._status = NSTextField.alloc().initWithFrame_(
            NSMakeRect(_PAD, 14, _W - 2 * _PAD - 220, 20))
        for label in (self._status,):
            label.setBezeled_(False)
            label.setDrawsBackground_(False)
            label.setEditable_(False)
            label.setSelectable_(False)
            label.setFont_(NSFont.systemFontOfSize_(11.0))
            label.setTextColor_(NSColor.secondaryLabelColor())

        content = self._window.contentView()
        content.addSubview_(self._search)
        content.addSubview_(self._scroll)
        content.addSubview_(self._status)
        self._footer_buttons: list[object] = []

    # ── Public API ────────────────────────────────────────────────────────────

    def show(self, mode: str = HISTORY) -> None:
        self._mode = mode
        self._message = ""
        self._pending_word = ""
        self._search.setStringValue_("")
        self._search.setPlaceholderString_(
            "type to search…" if mode == HISTORY else "type a word, then Add")
        self._window.setTitle_("Swap History" if mode == HISTORY else "My Words")
        self.refresh()
        app = NSApplication.sharedApplication()
        app.setActivationPolicy_(_POLICY_REGULAR)
        app.setMainMenu_(self._menu)
        self._window.makeKeyAndOrderFront_(None)
        self._window.makeFirstResponder_(self._search)
        # Deprecated since macOS 14 but still honoured (measured on 26.7).
        # Its replacement, `activate`, is only a request the system may turn
        # down, and it did: the window opened with another app still in front.
        app.activateIgnoringOtherApps_(True)

    def hide(self) -> None:
        if self._window:
            self._window.orderOut_(None)
            self._closed()

    def _closed(self) -> None:
        """Back to menu-bar-only: no Dock icon, not in Cmd+Tab."""
        NSApplication.sharedApplication().setActivationPolicy_(_POLICY_ACCESSORY)

    @property
    def visible(self) -> bool:
        return bool(self._window and self._window.isVisible())

    @property
    def focused(self) -> bool:
        """True while the user is typing into this window. Open but behind
        another app does not count — typing there is the daemon's business."""
        return bool(self.visible and self._window.isKeyWindow()
                    and NSApplication.sharedApplication().isActive())

    # ── Rendering ─────────────────────────────────────────────────────────────

    def refresh(self) -> None:
        """Rebuild the rows for the current mode and search text."""
        query = self._search.stringValue()
        rows = (self._history_rows(query) if self._mode == HISTORY
                else self._dictionary_rows(query))
        self._render(rows)
        self._render_footer()

    def _history_rows(self, query: str) -> list[tuple[str, str, list[tuple[str, Callable]]]]:
        entries = filter_entries(self._entries(), query)
        rows = []
        for entry in entries[:_MAX_ROWS]:
            left, when = row_text(entry)
            typed, suggested = entry.get("typed", ""), entry.get("suggested", "")
            mode = entry.get("mode", "")
            rows.append((left, when, [
                ("Copy", lambda s=suggested: self._copy(s)),
                ("Copy typed", lambda t=typed: self._copy(t)),
                ("Add word", lambda s=suggested: self._add(s)),
                ("Never", lambda t=typed, m=mode: self._never(t, m)),
            ]))
        self._message = self._message or "%d of %d swaps" % (
            len(rows), len(self._entries()))
        return rows

    def _dictionary_rows(self, query: str) -> list[tuple[str, str, list[tuple[str, Callable]]]]:
        rows = []
        for entry in self._words():
            word = entry.get("word", "")
            if query and query.lower() not in word.lower():
                continue
            twins = ", ".join(entry.get("twins", []))
            side = "ไทย" if entry.get("lang") == THAI else "latin"
            rows.append(("%s    typed as %s" % (word, twins), side, [
                ("Remove", lambda w=word: self._remove(w)),
            ]))
        self._message = self._message or "%d word(s)" % len(self._words())
        return rows

    def _render(self, rows: list[tuple[str, str, list[tuple[str, Callable]]]]) -> None:
        self._targets = []
        height = max(len(rows) * _ROW_H, int(self._scroll.frame().size.height))
        width = self._scroll.frame().size.width - 4
        doc = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, width, height))
        for i, (left, right, actions) in enumerate(rows):
            y = height - (i + 1) * _ROW_H
            doc.addSubview_(self._label(left, NSMakeRect(4, y + 8, width * 0.42, 20), 13.0))
            doc.addSubview_(self._label(right, NSMakeRect(width * 0.43, y + 9,
                                                          width * 0.14, 18), 11.0))
            x = width * 0.58
            for title, action in actions:
                button = NSButton.alloc().initWithFrame_(NSMakeRect(x, y + 4, 86, 24))
                button.setTitle_(title)
                button.setBezelStyle_(1)
                button.setFont_(NSFont.systemFontOfSize_(11.0))
                target = _Target.alloc().initWithAction_(action)
                button.setTarget_(target)
                button.setAction_("fire:")
                self._targets.append(target)
                doc.addSubview_(button)
                x += 90
        self._scroll.setDocumentView_(doc)
        # Rows are laid out downward from the top of an unflipped view, so
        # scrolling to the top shows the newest entry first.
        self._scroll.contentView().scrollToPoint_(
            (0, max(0, height - self._scroll.frame().size.height)))
        self._status.setStringValue_(self._message)
        self._message = ""

    def _label(self, text: str, frame, size: float):
        field = NSTextField.alloc().initWithFrame_(frame)
        field.setStringValue_(text)
        field.setBezeled_(False)
        field.setDrawsBackground_(False)
        field.setEditable_(False)
        field.setSelectable_(True)
        field.setFont_(NSFont.systemFontOfSize_(size))
        return field

    def _render_footer(self) -> None:
        for button in self._footer_buttons:
            button.removeFromSuperview()
        self._footer_buttons = []
        self._footer_targets = []
        titles = ([("Clear all", self._clear)] if self._mode == HISTORY
                  else [("Add", self._add_typed)])
        x = _W - _PAD - 100
        for title, action in titles:
            button = NSButton.alloc().initWithFrame_(NSMakeRect(x, 10, 100, 26))
            button.setTitle_(title)
            button.setBezelStyle_(1)
            target = _Target.alloc().initWithAction_(action)
            button.setTarget_(target)
            button.setAction_("fire:")
            # Kept out of self._targets: a render clears that list while these
            # buttons are still on screen, and a button does not retain its
            # target (macOS API review, v0.4.0).
            self._footer_targets.append(target)
            self._window.contentView().addSubview_(button)
            self._footer_buttons.append(button)

    # ── Actions ───────────────────────────────────────────────────────────────

    def _copy(self, text: str) -> None:
        copy_to_clipboard(text)
        self._message = "copied"
        self.refresh()

    def _never(self, word: str, mode: str) -> None:
        self._never_suggest(word, mode)
        self._message = "will not be suggested again"
        self.refresh()

    def _remove(self, word: str) -> None:
        self._remove_word(word)
        self._message = "removed"
        self.refresh()

    def _add_typed(self) -> None:
        self._add(self._search.stringValue().strip())

    def _add(self, word: str) -> None:
        """Add a word; a twin that is an everyday word needs a second click."""
        if not word:
            self._message = "type a word first"
            self.refresh()
            return
        force = word == self._pending_word
        result = self._add_word(word, force)
        if getattr(result, "added", False):
            self._message = "added %s → %s" % (result.word, ", ".join(result.twins))
            if result.warnings:
                self._message += "  (note: %s is also a Thai word)" % result.warnings[0]
            self._pending_word = ""
            self._search.setStringValue_("")
        elif getattr(result, "conflicts", None):
            self._pending_word = word
            self._message = ("%s is typed as %s, an everyday word — click Add again "
                             "to add it anyway" % (word, ", ".join(result.conflicts)))
        else:
            self._pending_word = ""
            self._message = "not added: %s" % getattr(result, "reason", "unknown")
        self.refresh()

    def _clear(self) -> None:
        self._clear_history()
        self._message = "history cleared"
        self.refresh()
