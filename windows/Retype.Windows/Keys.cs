using System.Text;
using Retype.Core;

namespace Retype.Windows;

/// <summary>
/// Windows keys and layouts in the specification's terms: the Engine speaks
/// macOS key codes and TIS source ids, the one vocabulary the golden vectors use.
/// </summary>
static class Keys
{
    /// <summary>Virtual key → the macOS key code the Engine expects; 8 = "any other key".</summary>
    public static int MacKeycode(uint vk) => vk switch
    {
        Native.VK_SPACE => Engine.KcSpace, Native.VK_RETURN => Engine.KcReturn,
        Native.VK_TAB => Engine.KcTab, Native.VK_BACK => Engine.KcBackspace,
        Native.VK_ESCAPE => Engine.KcEscape, 0x48 /* H */ => Engine.KcH,
        _ => 8,
    };

    /// <summary>
    /// Windows layout → the spec's source id, by language id (the low word of
    /// the HKL; variant layouts share it — an HKL alone does not name its KLID).
    /// Nearest macOS layout for each, from the published Windows layouts:
    /// Windows French types "-" / "_" on the 6 / 8 keys as macOS French-PC does;
    /// Windows Italian keeps QWERTY letters with the accents on punctuation keys,
    /// as Italian-Pro. The tables were measured on macOS — confirm each with
    /// `Retype.exe --dump-layout` on Windows before trusting it (README).
    /// </summary>
    static readonly Dictionary<uint, string> Sources = new()
    {
        [0x0409] = "com.apple.keylayout.US",
        [0x041E] = "com.apple.keylayout.Thai",
        [0x0407] = "com.apple.keylayout.German",
        [0x040C] = "com.apple.keylayout.French-PC",
        [0x0410] = "com.apple.keylayout.Italian-Pro",
    };

    public static string? SourceFor(IntPtr hkl) =>
        Sources.GetValueOrDefault((uint)(hkl.ToInt64() & 0xFFFF));

    public static IntPtr ForegroundLayout()
    {
        var hwnd = Native.GetForegroundWindow();
        uint thread = Native.GetWindowThreadProcessId(hwnd, out _);
        return Native.GetKeyboardLayout(thread);
    }

    public static HashSet<string> InstalledSources()
    {
        int n = Native.GetKeyboardLayoutList(0, null);
        var list = new IntPtr[Math.Max(n, 0)];
        Native.GetKeyboardLayoutList(n, list);
        return list.Select(SourceFor).Where(s => s is not null).Select(s => s!).ToHashSet();
    }

    /// <summary>
    /// The character a key down types on `hkl`, without disturbing dead-key
    /// state (flag 0x4, Windows 10 1607+). Modifier state is read from the
    /// hook's own view of the keyboard.
    /// </summary>
    public static string CharsFor(uint vk, uint scan, IntPtr hkl)
    {
        var state = new byte[256];
        foreach (var k in new[] { Native.VK_SHIFT, Native.VK_CONTROL, Native.VK_MENU })
            if ((Native.GetAsyncKeyState(k) & 0x8000) != 0) state[k] = 0x80;
        if ((Native.GetKeyState(Native.VK_CAPITAL) & 1) != 0) state[Native.VK_CAPITAL] = 1;
        var buf = new StringBuilder(8);
        int n = Native.ToUnicodeEx(vk, scan, state, buf, buf.Capacity, 0x4, hkl);
        return n > 0 ? buf.ToString(0, n) : "";
    }

    /// <summary>
    /// `Retype.exe --dump-layout`: every printable key on each installed layout,
    /// beside what US types there — the Windows twin of tools/dump_layout.py.
    /// </summary>
    public static string DumpLayouts()
    {
        var us = (IntPtr)0x04090409;
        int n = Native.GetKeyboardLayoutList(0, null);
        var layouts = new IntPtr[n];
        Native.GetKeyboardLayoutList(n, layouts);
        var sb = new StringBuilder();
        foreach (var hkl in layouts)
        {
            sb.AppendLine($"# HKL {hkl.ToInt64():X8} → {SourceFor(hkl) ?? "(no pair)"}");
            for (uint vk = 0x20; vk <= 0xE2; vk++)
            {
                uint scan = Native.MapVirtualKeyEx(vk, 0, hkl);
                if (scan == 0) continue;
                foreach (bool shift in new[] { false, true })
                {
                    var state = new byte[256];
                    if (shift) state[Native.VK_SHIFT] = 0x80;
                    var a = new StringBuilder(8); var b = new StringBuilder(8);
                    int na = Native.ToUnicodeEx(vk, scan, state, a, 8, 0x4, us);
                    int nb = Native.ToUnicodeEx(vk, scan, state, b, 8, 0x4, hkl);
                    if (na == 1 && nb == 1 && !char.IsControl(a[0]))
                        sb.AppendLine($"    '{a[0]}': '{b[0]}',");
                }
            }
        }
        return sb.ToString();
    }
}
