# Retype for Windows (C#) — written, not yet built

The Windows port of Retype. Written on macOS without a Windows machine or
the .NET SDK: **nothing here has been compiled or run yet.** It follows the same
design as the Swift port:

| project | what | runs on |
|---|---|---|
| `Retype.Core` | every rule, ported from the Python specification (`../*.py`) and the Swift port (`../swift/Sources/RetypeCore`) | any OS |
| `Retype.Core.Tests` | the same golden vectors the Swift port passes 100% (`../golden`) | any OS |
| `Retype.Windows` | low-level keyboard/mouse hooks, `SendInput`, tray icon, overlay, History / My Words, Windows spell checker | Windows 10 1607+ |

The tables (`tables.json`) and corpora are the ones `tools/export_golden.py`
writes for Swift, plus `Retype.Core/Resources/english_words.txt` (macOS's
`/usr/share/dict/words`, public domain; Windows has no such file).

## First run on a Windows machine (in this order)

1. Install the .NET 8 SDK.
2. `dotnet test windows/Retype.Core.Tests` — **this must pass completely before
   anything else.** It needs no Windows APIs, so it also runs on macOS/Linux
   once an SDK is installed. A failure means the C# port drifted from the
   specification: fix the port, never the golden files.
3. `dotnet build windows/Retype.Windows -c Release`
4. `Retype.exe --dump-layout` → writes `%TEMP%\retype-layouts.txt`: every
   installed layout against US. **Compare it with `tables.json` before trusting
   any pair.** The tables were measured on macOS; the Windows layouts are close
   but not identical:
   - Thai Kedmanee: letter/mark keys are the TIS 820-2538 standard on both, but
     check the Shift layer (`KEDMANEE_FULL`) and the number row.
   - French → mapped to macOS **French-PC** (Windows types `-`/`_` on 6/8).
   - Italian → mapped to macOS **Italian-Pro** (QWERTY, accents on punctuation).
   - German: letters match (y/z, ü ö ä ß); punctuation keys differ.
   If a table differs, export Windows-specific tables rather than editing the
   macOS ones.
5. Run `Retype.exe`, type in Notepad: `8o` + Space → คน; `ดนสกำพ` + Space → folder;
   `c]t` + Space → และ; Ctrl+Alt+H opens Swap History. Then a password field
   (nothing may happen there) and Windows Terminal (nothing either).

## Design notes (differences from macOS)

- **The password/terminal check never runs in the hook.** `Guard` watches focus
  and foreground changes from its own thread (WinEvent hooks + UI Automation
  `IsPassword`) and caches the answer; the hook only reads a flag. Windows
  silently removes a low-level hook that is too slow, and this is also the one
  cost the macOS review flagged (Accessibility IPC per keystroke).
  Pessimistic: the moment focus moves, typing counts as secure until checked.
- The hook is re-installed every minute, because Windows gives no notice when
  it removes one.
- Key codes: the Engine speaks the specification's macOS key codes;
  `Keys.MacKeycode` translates virtual keys. Ctrl → control, Alt → option,
  Win → command, so Ctrl+Alt+H is the History hotkey. AltGr (Ctrl+Alt) typing
  clears the buffer, as a modifier does on macOS.
- Characters come from `ToUnicodeEx` with flag `0x4`, which leaves dead-key state
  alone (a dead key yields nothing and does not clear the buffer, as on macOS).
- Injected keys carry `dwExtraInfo = 0x454E5448` ("ENTH") and the hook passes
  them through.
- Spell checking uses the Windows Spell Checking API; a language without an
  installed dictionary behaves like a language that is off.
- Data: `%APPDATA%\Retype` (or `RETYPE_DATA_DIR`), same JSON files as Python and
  Swift. Log: `%LOCALAPPDATA%\Retype\retype.log`, counts only.
- One instance per session (`Local\Retype.Daemon` mutex). "Start with Windows"
  in the tray menu writes `HKCU\...\Run`.
- Not ported yet: the CLI (`retype --lang/--pair/--dict`) — edit
  `settings.json` directly, or port `../retype` later.
