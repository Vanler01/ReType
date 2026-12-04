"""
inputsource.py — which keyboard input source is active right now.

PyObjC does not wrap the Carbon Text Input Source APIs, so `read()` calls
TISCopyCurrentKeyboardInputSource via ctypes (same pattern as
tools/dump_layout.py). Reading it is cheap, but the CGEventTap callback must
still never call `read()` directly: `Watcher` caches the value and the
callback only reads `Watcher.current`. Cocoa coalesces distributed
notifications for background-only (LSUIElement) apps unless delivery is
explicitly asked to be immediate.
"""
from __future__ import annotations

import ctypes
from collections.abc import Callable

_CARBON = "/System/Library/Frameworks/Carbon.framework/Carbon"
_CORE_FOUNDATION = "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
_UTF8 = 0x08000100  # kCFStringEncodingUTF8

#: Fires whenever the user switches keyboard input source (menu, hotkey, or
#: per-app switch). Confirmed against this machine, 2026-09-21.
TIS_NOTIFICATION = "com.apple.Carbon.TISNotifySelectedKeyboardInputSourceChanged"

_carbon = None
_cf = None
_list_typed = False   # enabled_sources()'s extra ctypes signatures are set

#: Every keyboard layout's id starts with this — input methods ("…inputmethod…")
#: and palettes ("…CharacterPaletteIM") come back from the same TIS list.
KEYLAYOUT_PREFIX = "com.apple.keylayout."


def _load() -> None:
    global _carbon, _cf
    if _carbon is not None:
        return
    carbon = ctypes.CDLL(_CARBON)
    cf = ctypes.CDLL(_CORE_FOUNDATION)
    cf.CFStringGetLength.restype = ctypes.c_long
    cf.CFStringGetLength.argtypes = [ctypes.c_void_p]
    cf.CFStringGetCString.restype = ctypes.c_bool
    cf.CFStringGetCString.argtypes = [
        ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32,
    ]
    carbon.TISCopyCurrentKeyboardInputSource.restype = ctypes.c_void_p
    carbon.TISCopyCurrentKeyboardInputSource.argtypes = []
    cf.CFRelease.restype = None
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    carbon.TISGetInputSourceProperty.restype = ctypes.c_void_p
    carbon.TISGetInputSourceProperty.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    _carbon = carbon
    _cf = cf


def read() -> str | None:
    """Return the active input-source id (e.g. "com.apple.keylayout.Thai"), or None."""
    try:
        _load()
        sid_prop = ctypes.c_void_p.in_dll(_carbon, "kTISPropertyInputSourceID")
        src = _carbon.TISCopyCurrentKeyboardInputSource()
        if not src:
            return None
        try:
            ptr = _carbon.TISGetInputSourceProperty(src, sid_prop)
            if not ptr:
                return None
            length = _cf.CFStringGetLength(ptr)
            buf = ctypes.create_string_buffer((length + 1) * 4)
            if not _cf.CFStringGetCString(ptr, buf, len(buf), _UTF8):
                return None
            return buf.value.decode("utf-8")
        finally:
            # A Copy function: ours to release. Missing until v0.7.1, and this
            # runs on every layout switch and every 5 s poll (code review).
            _cf.CFRelease(src)
    except OSError:
        return None


def enabled_sources() -> frozenset[str]:
    """Ids of the keyboard layouts in the user's input menu — what turns a
    Latin pair on by itself (v0.7.1). Input methods and palettes, which the
    same TIS list also returns, are left out.

    A TIS call (0.16 ms, measured 2026-09-26): main thread / run loop only,
    never the tap callback and never updater.py's background thread. Empty
    when the list cannot be read."""
    global _list_typed
    try:
        _load()
        carbon, cf = _carbon, _cf
        if not _list_typed:
            carbon.TISCreateInputSourceList.restype = ctypes.c_void_p
            carbon.TISCreateInputSourceList.argtypes = [ctypes.c_void_p, ctypes.c_bool]
            cf.CFArrayGetCount.restype = ctypes.c_long
            cf.CFArrayGetCount.argtypes = [ctypes.c_void_p]
            cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
            cf.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
            _list_typed = True
        sid_prop = ctypes.c_void_p.in_dll(carbon, "kTISPropertyInputSourceID")
        array = carbon.TISCreateInputSourceList(None, False)   # enabled ones only
        if not array:
            return frozenset()
        ids = set()
        try:
            for i in range(cf.CFArrayGetCount(array)):
                ptr = carbon.TISGetInputSourceProperty(cf.CFArrayGetValueAtIndex(array, i),
                                                       sid_prop)
                if not ptr:
                    continue
                length = cf.CFStringGetLength(ptr)
                buf = ctypes.create_string_buffer((length + 1) * 4)
                if cf.CFStringGetCString(ptr, buf, len(buf), _UTF8):
                    source_id = buf.value.decode("utf-8")
                    if source_id.startswith(KEYLAYOUT_PREFIX):
                        ids.add(source_id)
        finally:
            cf.CFRelease(array)
        return frozenset(ids)
    except (OSError, ValueError, AttributeError):
        # AttributeError: a symbol missing from Carbon. Raising would break
        # main's poll chain and stop it for good.
        return frozenset()


def _define_observer():
    from Foundation import NSObject

    class _TISObserver(NSObject):
        """Retained notification target — Cocoa does not keep one alive for us."""

        def initWithAction_(self, action):
            self = self.init()  # noqa: PLW0642 — PyObjC initializer idiom
            if self is not None:
                self._action = action
            return self

        def onChange_(self, notification):
            self._action()

    return _TISObserver


class Watcher:
    """Caches the active input source. `refresh()` re-reads it on demand (poll
    fallback, tap re-enable, resume from pause); `start()` also re-reads it the
    moment macOS reports a switch.

    `on_change`, if given, runs right after a notification-driven refresh —
    for a caller that derives more state from `current` (v0.7: which pair, if
    any, is now active) and wants that derived state to follow a real switch
    immediately rather than waiting for its own poll. It does not run for a
    plain `refresh()` call, only for the notification path, since a caller
    that polls already recomputes its derived state itself right after.

    The Objective-C observer class is only defined once `start()` actually
    runs — importing this module must never subclass whatever `Foundation`
    happens to be at the time (real, or a test's `MagicMock`)."""

    _observer_cls = None

    def __init__(self, on_change: Callable[[], None] | None = None) -> None:
        self.current: str | None = read()
        self._observer = None  # keeps the NSObject target alive
        self._on_change = on_change

    def refresh(self) -> None:
        self.current = read()

    def _notified(self) -> None:
        self.refresh()
        if self._on_change is not None:
            self._on_change()

    def start(self) -> None:
        if self._observer is not None:
            return
        from Foundation import (
            NSDistributedNotificationCenter,
            NSNotificationSuspensionBehaviorDeliverImmediately,
        )
        if Watcher._observer_cls is None:
            Watcher._observer_cls = _define_observer()
        self._observer = Watcher._observer_cls.alloc().initWithAction_(self._notified)
        NSDistributedNotificationCenter.defaultCenter().addObserver_selector_name_object_suspensionBehavior_(
            self._observer,
            "onChange:",
            TIS_NOTIFICATION,
            None,
            NSNotificationSuspensionBehaviorDeliverImmediately,
        )
