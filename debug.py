#!/usr/bin/env python3
"""
Debug script — พิมพ์ทุก keystroke ที่ tap รับได้
รันแล้วลองพิมพ์อะไรก็ได้ใน app อื่น
Ctrl-C เพื่อหยุด
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

import Quartz
from CoreFoundation import (
    CFMachPortCreateRunLoopSource, CFRunLoopGetCurrent,
    CFRunLoopAddSource, kCFRunLoopCommonModes, CFRunLoopRun,
)
from keyboard_map import THAI_TO_EN, thai_to_english, is_all_mappable

_buf: list[str] = []
_words = frozenset(open("/usr/share/dict/words").read().lower().split())

def _callback(proxy, event_type, event, refcon):
    if event_type != Quartz.kCGEventKeyDown:
        return event

    keycode = Quartz.CGEventGetIntegerValueField(
        event, Quartz.kCGKeyboardEventKeycode
    )
    try:
        n, chars = Quartz.CGEventKeyboardGetUnicodeString(event, 4, None, None)
        ch = chars[0] if (n and chars) else "?"
    except Exception as e:
        ch = f"(err:{e})"

    code = ord(ch) if len(ch) == 1 else -1
    is_thai = (0x0E00 <= code <= 0x0E7F) if code >= 0 else False

    if keycode == 49:  # space
        word = "".join(_buf)
        _buf.clear()
        if word and is_all_mappable(word):
            eng = thai_to_english(word)
            in_dict = eng.lower() in _words
            print(f"  SPACE → buf={word!r} → eng={eng!r} in_dict={in_dict}")
            if in_dict:
                print(f"  *** WOULD SHOW POPUP: '{eng}' ***")
        else:
            print(f"  SPACE → buf={word!r} (not mappable/empty)")
    elif keycode == 51:  # backspace
        if _buf:
            _buf.pop()
        print(f"  BS    → buf={''.join(_buf)!r}")
    else:
        if is_thai:
            _buf.append(ch)
        else:
            if ch not in ("\r", "\t"):
                _buf.clear()
        thai_mark = " ← THAI" if is_thai else ""
        mapped = THAI_TO_EN.get(ch, "—")
        print(f"  key={keycode:3d}  ch={ch!r:6}  U+{code:04X}  buf={''.join(_buf)!r:12}{thai_mark}  (maps to {mapped!r})")

    return event


def main():
    tap = Quartz.CGEventTapCreate(
        Quartz.kCGSessionEventTap,
        Quartz.kCGHeadInsertEventTap,
        Quartz.kCGEventTapOptionDefault,
        Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown),
        _callback,
        None,
    )
    if tap is None:
        print("FAIL: CGEventTap = nil")
        print("→ System Settings → Privacy & Security → Accessibility → add python3 / Terminal")
        sys.exit(1)

    src = CFMachPortCreateRunLoopSource(None, tap, 0)
    CFRunLoopAddSource(CFRunLoopGetCurrent(), src, kCFRunLoopCommonModes)
    Quartz.CGEventTapEnable(tap, True)
    print("Debug tap running. พิมพ์อะไรก็ได้ใน app อื่น (Ctrl-C หยุด)")
    CFRunLoopRun()


if __name__ == "__main__":
    main()
