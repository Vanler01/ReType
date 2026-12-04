using System.Diagnostics;
using System.Windows.Automation;
using Retype.Core;

namespace Retype.Windows;

/// <summary>
/// "Is typing here unsafe to touch?" — a password field (UI Automation
/// IsPassword) or a terminal. Answered off the hook thread: focus and
/// foreground changes are watched from a background thread and the answer is
/// cached, so the keyboard hook only reads a flag. (A low-level hook that
/// takes too long is removed by Windows without notice — and the macOS
/// reviewer flagged the per-keystroke Accessibility call as the one real cost.)
/// Pessimistic by design: the moment focus moves, typing counts as secure
/// until the new element has been checked.
/// </summary>
sealed class Guard : IDisposable
{
    static readonly HashSet<string> Terminals = new(StringComparer.OrdinalIgnoreCase)
    {
        "WindowsTerminal", "wt", "cmd", "powershell", "pwsh", "conhost", "OpenConsole",
        "mintty", "alacritty", "wezterm-gui", "Hyper", "Tabby", "putty", "kitty",
    };

    volatile bool secure = true;
    Thread? thread;
    IntPtr focusHook, foregroundHook;
    Native.WinEventProc? proc;   // kept alive: the hook holds only a pointer to it
    readonly int ownProcessId = Environment.ProcessId;

    public bool InSecureContext => secure;
    volatile bool clusterDelete;
    /// <summary>The app in front deletes a grapheme cluster per Backspace (Erase).</summary>
    public bool DeletesByCluster => clusterDelete;

    public void Start()
    {
        thread = new Thread(() =>
        {
            proc = OnEvent;
            focusHook = Native.SetWinEventHook(Native.EVENT_OBJECT_FOCUS, Native.EVENT_OBJECT_FOCUS,
                IntPtr.Zero, proc, 0, 0, Native.WINEVENT_OUTOFCONTEXT);
            foregroundHook = Native.SetWinEventHook(Native.EVENT_SYSTEM_FOREGROUND,
                Native.EVENT_SYSTEM_FOREGROUND, IntPtr.Zero, proc, 0, 0, Native.WINEVENT_OUTOFCONTEXT);
            Evaluate();
            System.Windows.Forms.Application.Run();   // the message loop WinEvent hooks need
        }) { IsBackground = true, Name = "Retype.Guard" };
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
    }

    void OnEvent(IntPtr hook, uint ev, IntPtr hwnd, int idObject, int idChild, uint t, uint time)
    {
        secure = true;          // until proven otherwise
        Evaluate();
    }

    void Evaluate()
    {
        try
        {
            var hwnd = Native.GetForegroundWindow();
            Native.GetWindowThreadProcessId(hwnd, out uint pid);
            if (pid == ownProcessId) { secure = false; return; }   // our own window has its own guard
            using var process = Process.GetProcessById((int)pid);
            clusterDelete = Erase.ClusterProcesses.Contains(process.ProcessName);
            if (Terminals.Contains(process.ProcessName)) { secure = true; return; }
            var focused = AutomationElement.FocusedElement;
            secure = focused?.Current.IsPassword ?? false;
        }
        catch (Exception e) when (e is ElementNotAvailableException or InvalidOperationException
                                      or ArgumentException or System.ComponentModel.Win32Exception
                                      or System.Runtime.InteropServices.COMException)
        {
            secure = true;      // could not tell: stay silent, as the macOS daemon does
        }
    }

    public void Dispose()
    {
        if (focusHook != IntPtr.Zero) Native.UnhookWinEvent(focusHook);
        if (foregroundHook != IntPtr.Zero) Native.UnhookWinEvent(foregroundHook);
    }
}
