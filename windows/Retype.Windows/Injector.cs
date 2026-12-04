using System.Runtime.InteropServices;

namespace Retype.Windows;

/// <summary>main._post_backspaces / _post_text, through SendInput, tagged so
/// the hook passes our own keystrokes straight through.</summary>
static class Injector
{
    public static readonly UIntPtr Mark = (UIntPtr)0x454E5448u;   // "ENTH", as on macOS

    static Native.INPUT Key(ushort vk, ushort scan, uint flags) => new()
    {
        type = Native.INPUT_KEYBOARD,
        u = new Native.InputUnion { ki = new Native.KEYBDINPUT { wVk = vk, wScan = scan, dwFlags = flags, dwExtraInfo = Mark } },
    };

    static void Send(List<Native.INPUT> inputs)
    {
        if (inputs.Count > 0)
            Native.SendInput((uint)inputs.Count, inputs.ToArray(), Marshal.SizeOf<Native.INPUT>());
    }

    public static void Backspaces(int n)
    {
        var inputs = new List<Native.INPUT>();
        for (int i = 0; i < n; i++)
        {
            inputs.Add(Key(Native.VK_BACK, 0, 0));
            inputs.Add(Key(Native.VK_BACK, 0, Native.KEYEVENTF_KEYUP));
        }
        Send(inputs);
    }

    public static void Text(string text)
    {
        var inputs = new List<Native.INPUT>();
        foreach (var unit in text)
        {
            inputs.Add(Key(0, unit, Native.KEYEVENTF_UNICODE));
            inputs.Add(Key(0, unit, Native.KEYEVENTF_UNICODE | Native.KEYEVENTF_KEYUP));
        }
        Send(inputs);
    }
}
