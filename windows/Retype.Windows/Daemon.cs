using System.Runtime.InteropServices;
using Microsoft.Win32;
using Retype.Core;

namespace Retype.Windows;

/// <summary>main.py's glue on Windows: the low-level hooks, injection, the
/// stores, polling, the tray icon, and carrying out what the Engine asks for.</summary>
sealed class Daemon : ApplicationContext
{
    readonly string dataDir;
    readonly HistoryStore history;
    readonly TrackerStore tracker;
    readonly PersonalStore personal;
    readonly WindowsSpeller speller = new();
    readonly Engine engine;
    readonly Guard guard = new();
    readonly Overlay overlay = new();
    readonly SwapForm window = new();
    readonly NotifyIcon tray = new() { Icon = SystemIcons.Application, Visible = true, Text = "Retype" };
    readonly System.Windows.Forms.Timer poll = new() { Interval = 5000 };
    /// <summary>Windows drops a low-level hook silently when one call runs past
    /// LowLevelHooksTimeout; re-installing it now and then puts it back.</summary>
    readonly System.Windows.Forms.Timer rehook = new() { Interval = 60_000 };
    readonly Control ui = new();   // marshals work onto the UI thread (callAfter)
    SettingsFile settings;
    DateTime settingsMtime;
    HashSet<string> installed = new();
    List<string> enabledPairs = new();
    IntPtr lastLayout;
    bool paused;
    IntPtr keyboardHook, mouseHook;
    readonly Native.LowLevelProc keyboardProc, mouseProc;   // kept alive for the hooks

    string SettingsPath => Path.Combine(dataDir, "settings.json");

    public Daemon(string dataDir)
    {
        this.dataDir = dataDir;
        Directory.CreateDirectory(dataDir);
        history = new HistoryStore(Path.Combine(dataDir, "history.json"));
        tracker = new TrackerStore(Path.Combine(dataDir, "user_learned.json"));
        personal = new PersonalStore(Path.Combine(dataDir, "personal_dict.json"));
        settings = SettingsFile.Load(SettingsPath);
        var context = new PolicyContext(speller) { EnCached = EnInternet.Load(Path.Combine(dataDir, "en_internet.txt")) };
        engine = new Engine(new Decider(), context);
        _ = ui.Handle;
        keyboardProc = OnKeyboard;
        mouseProc = OnMouse;

        window.Entries = () => history.Entries;
        window.Words = () => personal.Entries;
        window.AddWord = (w, force) => { var r = personal.Add(w, force, Lexicon.Shared); SyncContext(); return r; };
        window.RemoveWord = w => { personal.Remove(w); SyncContext(); };
        window.NeverSuggest = (w, m) => { tracker.Exclude(w, m); SyncContext(); };
        window.ClearHistory = history.Clear;

        BuildMenu();
        poll.Tick += (_, _) => { RefreshExternal(); history.Flush(); };
        rehook.Tick += (_, _) => InstallHooks();
    }

    public void Start()
    {
        guard.Start();
        RefreshExternal();
        InstallHooks();
        poll.Start();
        rehook.Start();
        Updater.RunIfDue(dataDir, () => ui.BeginInvoke(new Action(() =>
            engine.Context.EnCached = EnInternet.Load(Path.Combine(dataDir, "en_internet.txt")))));
        Log.Info($"running (Windows) — personal dictionary: {personal.Entries.Count} words · history: {history.Entries.Count} entries");
    }

    // ── state from files ────────────────────────────────────────────────────

    void RefreshExternal()
    {
        personal.ReloadIfChanged();
        var stamp = JsonStore.Mtime(SettingsPath);
        var nowInstalled = Keys.InstalledSources();
        if (stamp != settingsMtime || !nowInstalled.SetEquals(installed))
        {
            settingsMtime = stamp;
            installed = nowInstalled;
            settings = SettingsFile.Load(SettingsPath);
            enabledPairs = engine.Decider.PairsOn(settings.EnabledPairs ?? new(), settings.DisabledPairs ?? new(), installed);
            var langs = engine.Decider.EffectiveLangs(settings.Languages ?? new(), enabledPairs);
            if (!langs.SequenceEqual(engine.Context.Langs))
            {
                engine.Context.Langs = langs;
                speller.Forget();
                // Create each language's checker here, on the UI thread's poll —
                // never lazily inside the hook, where a dictionary load could
                // run past LowLevelHooksTimeout (C# review).
                speller.Prepare(langs);
            }
            engine.Config = new Engine.Settings(settings.AcceptKey, settings.DismissBackspace, settings.HistoryEnabled);
        }
        SyncContext();
        RecomputeLayout(force: true);
    }

    void SyncContext()
    {
        engine.Context.Personal = personal.Index;
        engine.Context.Exclusions = tracker.AllExclusions;
    }

    void RecomputeLayout(bool force = false)
    {
        var hkl = Keys.ForegroundLayout();
        if (!force && hkl == lastLayout) return;
        lastLayout = hkl;
        engine.Decider.Recompute(Keys.SourceFor(hkl), enabledPairs);
    }

    // ── hooks ───────────────────────────────────────────────────────────────

    /// <summary>
    /// (Re)install both hooks. Windows removes a low-level hook without notice
    /// when one call takes longer than LowLevelHooksTimeout; re-installing on
    /// the minute timer puts it back — the equivalent of re-enabling a disabled
    /// tap on macOS.
    /// </summary>
    void InstallHooks()
    {
        // Deliberately not engine.Handle(TapDisabled): Windows gives no notice
        // that a hook was dropped, so this runs blind every minute, and
        // cancelling an open suggestion each time would be worse than the
        // (rare) stale state after a real drop, which the next click or key
        // clears anyway.
        if (keyboardHook != IntPtr.Zero) Native.UnhookWindowsHookEx(keyboardHook);
        if (mouseHook != IntPtr.Zero) Native.UnhookWindowsHookEx(mouseHook);
        var module = Native.GetModuleHandle(null);
        keyboardHook = Native.SetWindowsHookEx(Native.WH_KEYBOARD_LL, keyboardProc, module, 0);
        mouseHook = Native.SetWindowsHookEx(Native.WH_MOUSE_LL, mouseProc, module, 0);
        if (keyboardHook == IntPtr.Zero)
            Log.Warning($"keyboard hook not installed (error {Marshal.GetLastWin32Error()})");
    }

    Engine.Environment Env() => new(paused, window.FocusedByUser, () => guard.InSecureContext);

    IntPtr OnKeyboard(int nCode, IntPtr wParam, IntPtr lParam)
    {
        if (nCode < 0) return Native.CallNextHookEx(keyboardHook, nCode, wParam, lParam);
        int msg = wParam.ToInt32();
        if (msg != Native.WM_KEYDOWN && msg != Native.WM_SYSKEYDOWN)
            return Native.CallNextHookEx(keyboardHook, nCode, wParam, lParam);
        var k = Marshal.PtrToStructure<Native.KBDLLHOOKSTRUCT>(lParam);
        bool synthetic = (k.flags & Native.LLKHF_INJECTED) != 0 && k.dwExtraInfo == Injector.Mark;
        if (k.vkCode is Native.VK_SHIFT or Native.VK_CONTROL or Native.VK_MENU or 0xA0 or 0xA1 or 0xA2
            or 0xA3 or 0xA4 or 0xA5 or Native.VK_CAPITAL or Native.VK_LWIN or Native.VK_RWIN)
            return Native.CallNextHookEx(keyboardHook, nCode, wParam, lParam);   // modifiers alone: no event
        RecomputeLayout();
        var mods = Engine.Mods.None;
        if ((Native.GetAsyncKeyState(Native.VK_CONTROL) & 0x8000) != 0) mods |= Engine.Mods.Control;
        if ((Native.GetAsyncKeyState(Native.VK_MENU) & 0x8000) != 0) mods |= Engine.Mods.Option;
        if ((Native.GetAsyncKeyState(Native.VK_LWIN) & 0x8000) != 0
            || (Native.GetAsyncKeyState(Native.VK_RWIN) & 0x8000) != 0) mods |= Engine.Mods.Command;
        var chars = synthetic ? "" : Keys.CharsFor(k.vkCode, k.scanCode, lastLayout);
        var ev = new Engine.KeyDown(Keys.MacKeycode(k.vkCode), chars, mods, synthetic);
        var (pass, effects) = engine.Handle(ev, Env());
        Perform(effects);
        return pass ? Native.CallNextHookEx(keyboardHook, nCode, wParam, lParam) : (IntPtr)1;
    }

    IntPtr OnMouse(int nCode, IntPtr wParam, IntPtr lParam)
    {
        if (nCode >= 0 && wParam.ToInt32() is Native.WM_LBUTTONDOWN or Native.WM_RBUTTONDOWN or Native.WM_MBUTTONDOWN)
            Perform(engine.Handle(new Engine.MouseDown(), Env()).Effects);
        return Native.CallNextHookEx(mouseHook, nCode, wParam, lParam);
    }

    // ── effects ─────────────────────────────────────────────────────────────

    void Perform(List<Engine.Effect> effects)
    {
        foreach (var fx in effects)
        {
            switch (fx)
            {
                case Engine.Backspaces b:
                    Injector.Backspaces(Erase.Presses(b.Erased, b.Count, guard.DeletesByCluster)); break;
                case Engine.Text t: Injector.Text(t.Value); break;
                case Engine.ShowOverlay o: ui.BeginInvoke(new Action(() => ShowOverlay(o.Suggestion))); break;
                case Engine.HideOverlay: ui.BeginInvoke(new Action(overlay.Hide)); break;
                case Engine.RecordAccept a: tracker.RecordAccept(a.Word, a.Mode); SyncContext(); break;
                case Engine.RecordDismiss d: tracker.RecordDismiss(d.Word, d.Mode); SyncContext(); break;
                case Engine.RecordHistory h: history.Record(h.Typed, h.Suggested, h.Mode, h.Action); break;
                case Engine.CheckAccent c: ui.BeginInvoke(new Action(() => Perform(engine.MaybeAccent(c.Word, Env())))); break;
                case Engine.OpenHistory: ui.BeginInvoke(new Action(() => window.ShowMode(SwapForm.HistoryMode))); break;
                case Engine.ReenableHook: ui.BeginInvoke(new Action(InstallHooks)); break;
                case Engine.RefreshLayout: ui.BeginInvoke(new Action(() => RecomputeLayout(force: true))); break;
            }
        }
    }

    void ShowOverlay(string suggestion)
    {
        if (!engine.OverlayIsCurrent(suggestion)) return;
        if (guard.InSecureContext) { Perform(engine.CancelPending()); return; }
        var accept = engine.Config.AcceptKey == "enter" ? "Enter" : "Space";
        var dismiss = engine.Config.DismissBackspace ? "Esc/BS" : "Esc";
        overlay.ShowSuggestion(suggestion, $"{accept}=accept  {dismiss}=dismiss");
    }

    // ── tray ────────────────────────────────────────────────────────────────

    const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";

    static bool StartsWithWindows
    {
        get => Registry.CurrentUser.OpenSubKey(RunKey)?.GetValue("Retype") is not null;
        set
        {
            using var key = Registry.CurrentUser.CreateSubKey(RunKey);
            if (value) key.SetValue("Retype", $"\"{Application.ExecutablePath}\"");
            else key.DeleteValue("Retype", false);
        }
    }

    void BuildMenu()
    {
        var menu = new ContextMenuStrip();
        var header = new ToolStripMenuItem(paused ? "Retype: paused" : "Retype: running") { Enabled = false };
        menu.Items.Add(header);
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(paused ? "Resume" : "Pause", null, (_, _) => SetPaused(!paused));
        menu.Items.Add("Swap History…", null, (_, _) => window.ShowMode(SwapForm.HistoryMode));
        menu.Items.Add("My Words…", null, (_, _) => window.ShowMode(SwapForm.DictionaryMode));
        menu.Items.Add(new ToolStripMenuItem("Start with Windows", null, (s, _) =>
        {
            StartsWithWindows = !StartsWithWindows;
            ((ToolStripMenuItem)s!).Checked = StartsWithWindows;
        }) { Checked = StartsWithWindows });
        menu.Items.Add("Open Log", null, (_, _) =>
        {
            if (File.Exists(Log.File))
                System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(Log.File) { UseShellExecute = true });
        });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Quit", null, (_, _) => Quit());
        tray.ContextMenuStrip = menu;
        tray.Text = paused ? "Retype (paused)" : "Retype";
    }

    void SetPaused(bool value)
    {
        paused = value;
        if (paused) Perform(engine.Pause()); else RecomputeLayout(force: true);
        BuildMenu();
        Log.Info($"suggestions {(paused ? "paused" : "resumed")}");
    }

    void Quit()
    {
        history.Flush();
        if (keyboardHook != IntPtr.Zero) Native.UnhookWindowsHookEx(keyboardHook);
        if (mouseHook != IntPtr.Zero) Native.UnhookWindowsHookEx(mouseHook);
        guard.Dispose();
        tray.Visible = false;
        ExitThread();
    }
}
