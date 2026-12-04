#!/usr/bin/env python3
"""
Print what an installed macOS keyboard layout types for every key, paired with
the character the US (QWERTY) layout types for the same key.

    python3 tools/dump_layout.py                      # Thai vs US, as a table
    python3 tools/dump_layout.py --python             # as a Python dict literal
    python3 tools/dump_layout.py --source com.apple.keylayout.French

This is how keyboard_map.EN_TO_THAI and KEDMANEE_FULL are kept honest: the
tables in the daemon must match what this prints on the machine, and
tests/test_keyboard_map.py re-runs the comparison when the layout is installed.
Dev tool — the daemon never imports it.
"""
from __future__ import annotations

import argparse
import ctypes
import sys

_CARBON = "/System/Library/Frameworks/Carbon.framework/Carbon"
_CORE = "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"

SHIFT = 2            # modifier key state for UCKeyTranslate (shiftKey >> 8)
US_SOURCE = "com.apple.keylayout.US"
DEFAULT_SOURCE = "com.apple.keylayout.Thai"
# ANSI keycodes of every printable key, in rough keyboard order. 10 is the
# extra ISO key some non-US physical keyboards have beside left Shift — the
# US layout types no character there, but German does (^ / °), so it must be
# in this list for a German table to be complete.
KEYCODES = [
    50, 18, 19, 20, 21, 23, 22, 26, 28, 25, 29, 27, 24,          # ` 1…0 - =
    12, 13, 14, 15, 17, 16, 32, 34, 31, 35, 33, 30, 42,          # q…p [ ] \
    0, 1, 2, 3, 5, 4, 38, 40, 37, 41, 39,                        # a…l ; '
    6, 7, 8, 9, 11, 45, 46, 43, 47, 44,                          # z…m , . /
    10,                                                          # ISO extra key
]


def _load():
    carbon = ctypes.CDLL(_CARBON)
    cf = ctypes.CDLL(_CORE)
    cf.CFArrayGetCount.restype = ctypes.c_long
    cf.CFArrayGetCount.argtypes = [ctypes.c_void_p]
    cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
    cf.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
    cf.CFStringGetLength.restype = ctypes.c_long
    cf.CFStringGetLength.argtypes = [ctypes.c_void_p]
    cf.CFStringGetCString.restype = ctypes.c_bool
    cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p,
                                      ctypes.c_long, ctypes.c_uint32]
    cf.CFDataGetBytePtr.restype = ctypes.c_void_p
    cf.CFDataGetBytePtr.argtypes = [ctypes.c_void_p]
    carbon.TISCreateInputSourceList.restype = ctypes.c_void_p
    carbon.TISCreateInputSourceList.argtypes = [ctypes.c_void_p, ctypes.c_bool]
    carbon.TISGetInputSourceProperty.restype = ctypes.c_void_p
    carbon.TISGetInputSourceProperty.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    carbon.UCKeyTranslate.restype = ctypes.c_int32
    carbon.UCKeyTranslate.argtypes = [
        ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_uint32,
        ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong), ctypes.c_wchar_p,
    ]
    return carbon, cf


def _cfstr(cf, ptr: int | None) -> str | None:
    if not ptr:
        return None
    buf = ctypes.create_string_buffer((cf.CFStringGetLength(ptr) + 1) * 4)
    cf.CFStringGetCString(ptr, buf, len(buf), 0x08000100)   # kCFStringEncodingUTF8
    return buf.value.decode("utf-8", errors="replace")


def _layout_data(carbon, cf, source_id: str):
    """The UCKeyboardLayout blob of the installed input source, or None."""
    sid_prop = ctypes.c_void_p.in_dll(carbon, "kTISPropertyInputSourceID")
    data_prop = ctypes.c_void_p.in_dll(carbon, "kTISPropertyUnicodeKeyLayoutData")
    sources = carbon.TISCreateInputSourceList(None, True)
    for i in range(cf.CFArrayGetCount(sources)):
        src = cf.CFArrayGetValueAtIndex(sources, i)
        if _cfstr(cf, carbon.TISGetInputSourceProperty(src, sid_prop)) != source_id:
            continue
        blob = carbon.TISGetInputSourceProperty(src, data_prop)
        return cf.CFDataGetBytePtr(blob) if blob else None
    return None


def _char(carbon, layout, keycode: int, modifiers: int) -> tuple[str, bool]:
    """The character `keycode` types on `layout` with `modifiers` held, and
    whether it is a dead key (accent/umlaut key that types nothing on its
    own — German '=' and the ISO key are dead; combined with the next
    keystroke by the OS before the daemon ever sees a character)."""
    dead = ctypes.c_uint32(0)
    length = ctypes.c_ulong(0)
    buf = ctypes.create_unicode_buffer(8)
    err = carbon.UCKeyTranslate(layout, keycode, 3, modifiers, 0, 0,   # 3 = kUCKeyActionDisplay
                                ctypes.byref(dead), 4, ctypes.byref(length), buf)
    if err != 0 or length.value == 0:
        return "", dead.value != 0
    return buf.value[:length.value], dead.value != 0


def dump(source_id: str) -> dict[str, str]:
    """{character the US layout types: character `source_id` types}.

    A dead key on the `source_id` side is left out: it never delivers a
    Unicode character to the daemon by itself (main.py already returns early
    when UCKeyTranslate reports one), so it has nothing to map to.
    """
    carbon, cf = _load()
    theirs = _layout_data(carbon, cf, source_id)
    ours = _layout_data(carbon, cf, US_SOURCE)
    if not theirs or not ours:
        raise SystemExit("layout not installed: %s" %
                         (source_id if not theirs else US_SOURCE))
    table: dict[str, str] = {}
    for keycode in KEYCODES:
        for modifiers in (0, SHIFT):
            us, _ = _char(carbon, ours, keycode, modifiers)
            other, other_dead = _char(carbon, theirs, keycode, modifiers)
            if us and other and not other_dead:
                table[us] = other
    return table


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", default=DEFAULT_SOURCE)
    ap.add_argument("--python", action="store_true", help="print a dict literal")
    args = ap.parse_args()
    table = dump(args.source)
    if args.python:
        print("# generated by tools/dump_layout.py --source %s" % args.source)
        print("{")
        for key, value in table.items():
            print("    %r: %r," % (key, value))
        print("}")
    else:
        print("%-8s %s" % ("US key", args.source))
        for key, value in table.items():
            print("  %-6r %r" % (key, value))
    print("%d keys" % len(table), file=sys.stderr)


if __name__ == "__main__":
    main()
