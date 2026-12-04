"""
Menu-bar item: shows whether the daemon is working, and lets the user pause
it, open the Accessibility settings, open the log, or quit.

The daemon itself decides the state; this module only renders it. `state_text`
and `menu_titles` are pure so they can be tested without AppKit.
"""
from __future__ import annotations

from collections.abc import Callable

RUNNING = "running"
PAUSED = "paused"
NO_PERMISSION = "no-permission"

#: Shown when the SF Symbol cannot be loaded (macOS < 11, or AppKit mocked).
_TITLE = {RUNNING: "ก⇄A", PAUSED: "ก⇄A ⏸", NO_PERMISSION: "ก⇄A ⚠"}

#: SF Symbols, drawn as templates so they follow the menu bar's own tint in
#: light mode, dark mode and while the menu is open. Paused is not a different
#: symbol — the same one is just dimmed, which is how a menu-bar app says
#: "off" without shouting.
_SYMBOL = {
    RUNNING: "keyboard",
    PAUSED: "keyboard",
    NO_PERMISSION: "exclamationmark.triangle",
}

_STATE_TEXT = {
    RUNNING: "Retype: running",
    PAUSED: "Retype: paused",
    NO_PERMISSION: "Retype: needs Accessibility permission",
}
ACCESSIBILITY_URL = (
    "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
)


def _symbol_image(name: str):
    """An SF Symbol as a template NSImage, or None when it is unavailable.

    `imageWithSystemSymbolName:` is macOS 11+ and answers None for a symbol it
    does not have; under mocked AppKit (tests) it answers with a mock, which
    `isinstance` then rejects — a probe like `hasattr` would not, because a
    mock grows whatever attribute it is asked for. Nothing here may take the
    menu-bar item down, so anything unexpected falls back to the text badge.
    """
    try:
        from AppKit import NSImage
        image = NSImage.imageWithSystemSymbolName_accessibilityDescription_(
            name, "Retype")
        if not isinstance(image, NSImage):
            return None
        image.setTemplate_(True)
        return image
    except Exception:
        return None


def state_text(state: str) -> str:
    """First (disabled) menu line for `state`."""
    return _STATE_TEXT[state]


def menu_titles(state: str) -> list[str]:
    """Titles of the actionable items for `state`, in menu order."""
    titles = []
    if state == NO_PERMISSION:
        titles.append("Open Accessibility Settings…")
    else:
        titles.append("Resume" if state == PAUSED else "Pause")
    titles += ["Swap History…", "My Words…", "Open Log", "Quit"]
    return titles


class StatusBar:
    """NSStatusItem wrapper. `on_pause(bool)` is called when the user pauses
    or resumes; `on_open(mode)` opens the history or dictionary window;
    `on_quit()` runs before the app terminates with exit status 0 (the
    LaunchAgent does not restart a clean exit)."""

    def __init__(self, on_pause: Callable[[bool], None], log_file: str,
                 on_quit: Callable[[], None] | None = None,
                 on_open: Callable[[str], None] | None = None) -> None:
        from AppKit import NSStatusBar, NSVariableStatusItemLength

        self._on_pause = on_pause
        self._on_quit = on_quit
        self._on_open = on_open
        self._log_file = log_file
        self._state = RUNNING
        self._item = NSStatusBar.systemStatusBar().statusItemWithLength_(
            NSVariableStatusItemLength
        )
        self._target = _MenuTarget.alloc().initWithBar_(self)
        self.set_state(RUNNING)

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, state: str) -> None:
        """Re-render the title and menu for `state`."""
        from AppKit import NSMenu, NSMenuItem

        self._state = state
        self._render_button(state)
        menu = NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        header = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            state_text(state), None, ""
        )
        header.setEnabled_(False)
        menu.addItem_(header)
        menu.addItem_(NSMenuItem.separatorItem())
        for title in menu_titles(state):
            if title == "Quit":
                menu.addItem_(NSMenuItem.separatorItem())
            item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                title, "menuAction:", ""
            )
            item.setTarget_(self._target)
            menu.addItem_(item)
        self._item.setMenu_(menu)

    def _render_button(self, state: str) -> None:
        """Draw the menu-bar item for `state`: an SF Symbol where macOS has
        one, the text badge where it does not."""
        button = self._item.button()
        image = _symbol_image(_SYMBOL[state])
        if image is None:
            button.setImage_(None)
            button.setTitle_(_TITLE[state])
        else:
            button.setTitle_("")
            button.setImage_(image)
        # Paused is the same symbol, dimmed — the usual menu-bar idiom for off.
        button.setAppearsDisabled_(state == PAUSED)

    def handle(self, title: str) -> None:
        """Run the action behind menu item `title`."""
        from AppKit import NSURL, NSApp, NSWorkspace

        if title in ("Pause", "Resume"):
            paused = title == "Pause"
            self._on_pause(paused)
            self.set_state(PAUSED if paused else RUNNING)
        elif title in ("Swap History…", "My Words…"):
            if self._on_open is not None:
                self._on_open("history" if title.startswith("Swap") else "dictionary")
        elif title == "Open Accessibility Settings…":
            NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(ACCESSIBILITY_URL))
        elif title == "Open Log":
            NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(self._log_file))
        elif title == "Quit":
            # -[NSApplication terminate:] calls exit() directly, skipping
            # Python's atexit handlers, so clean up before it.
            if self._on_quit is not None:
                self._on_quit()
            NSApp.terminate_(None)


def _define_target():
    from Foundation import NSObject

    class _ENTHMenuTarget(NSObject):
        """Objective-C target for the menu items; forwards to StatusBar."""

        def initWithBar_(self, bar):
            self = self.init()  # noqa: PLW0642 — PyObjC initializer idiom
            if self is not None:
                self._bar = bar
            return self

        def menuAction_(self, sender):
            self._bar.handle(sender.title())

    return _ENTHMenuTarget


class _LazyTarget:
    """Defers the NSObject subclass until first use, so importing this module
    (e.g. in tests with AppKit mocked) never registers an Objective-C class."""

    _cls = None

    def alloc(self):
        if _LazyTarget._cls is None:
            _LazyTarget._cls = _define_target()
        return _LazyTarget._cls.alloc()


_MenuTarget = _LazyTarget()
