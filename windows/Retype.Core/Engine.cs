namespace Retype.Core;

/// <summary>
/// The key state machine — main._callback, _accept, _dismiss, _cancel_pending,
/// _resync_run and _maybe_accent — with no system calls. The host feeds it
/// events and performs the returned effects, in order, before forwarding or
/// swallowing the key. Key codes are macOS's (the specification's); the
/// Windows host translates its virtual keys to them (see Retype.Windows/Keys.cs).
/// </summary>
public sealed class Engine
{
    public const int KcSpace = 49, KcEscape = 53, KcBackspace = 51, KcReturn = 36, KcTab = 48, KcH = 4;
    public const string AccentMode = "accent";
    const int AccentMinLen = 4;

    public sealed record Settings(string AcceptKey = "space", bool DismissBackspace = false,
                                  bool HistoryEnabled = true);

    [Flags] public enum Mods { None = 0, Command = 1, Control = 2, Option = 4 }

    public abstract record Event;
    public sealed record KeyDown(int Keycode, string Chars, Mods Flags, bool Synthetic) : Event;
    public sealed record MouseDown : Event;
    public sealed record TapDisabled : Event;

    public abstract record Effect;
    /// <summary>Count code points, which were Erased (the host turns them into presses: Erase).</summary>
    public sealed record Backspaces(int Count, string Erased = "") : Effect;
    public sealed record Text(string Value) : Effect;
    public sealed record ShowOverlay(string Suggestion) : Effect;
    public sealed record HideOverlay : Effect;
    public sealed record RecordAccept(string Word, string Mode) : Effect;
    public sealed record RecordDismiss(string Word, string Mode) : Effect;
    public sealed record RecordHistory(string Typed, string Suggested, string Mode, string Action) : Effect;
    public sealed record CheckAccent(string Word) : Effect;
    public sealed record OpenHistory : Effect;
    public sealed record ReenableHook : Effect;
    public sealed record RefreshLayout : Effect;

    /// <summary>Guards; the secure-context check is asked only when reached.</summary>
    public sealed record Environment(bool Paused = false, bool OwnWindowFocused = false,
                                     Func<bool>? InSecureContext = null);

    public Decider Decider { get; }
    public PolicyContext Context { get; }
    public Settings Config { get; set; }

    readonly List<string> buffer = new();
    string bufferMode = "";
    int switchIndex;
    bool gluedToLetter;
    string? suggestion;
    int wordLength;
    string triggerLastChar = "", triggerWord = "", triggerMode = "";
    bool awaitingConfirm, justDismissed;

    public bool AwaitingConfirm => awaitingConfirm;

    public Engine(Decider decider, PolicyContext context, Settings? settings = null)
    {
        Decider = decider; Context = context; Config = settings ?? new Settings();
    }

    static string Script(string ch) => ch.Length > 0 && ch[0].IsThai() ? "thai" : "en";

    void ClearBuffer() { buffer.Clear(); bufferMode = ""; gluedToLetter = false; switchIndex = 0; }

    void ClearSuggestion()
    {
        suggestion = null; wordLength = 0; triggerLastChar = ""; triggerWord = ""; triggerMode = "";
    }

    IEnumerable<Effect> History(string typed, string suggested, string mode, string action) =>
        Config.HistoryEnabled && typed.Length > 0 && suggested.Length > 0
            ? new Effect[] { new RecordHistory(typed, suggested, mode, action) }
            : Array.Empty<Effect>();

    public List<Effect> CancelPending()
    {
        ClearBuffer();
        if (!awaitingConfirm) return new();
        awaitingConfirm = false;
        ClearSuggestion();
        return new() { new HideOverlay() };
    }

    List<Effect> Accept()
    {
        if (string.IsNullOrEmpty(suggestion)) return new();
        var text = suggestion;
        int n = wordLength;
        var (w, m) = (triggerWord, triggerMode);
        bool writesSpaces = m == AccentMode || !Decider.Lexicon.Tables.OutputWritesSpaces.TryGetValue(m, out var ws) || ws;
        var gap = gluedToLetter && writesSpaces ? " " : "";
        var trailing = writesSpaces ? " " : "";
        buffer.Clear(); bufferMode = "";
        ClearSuggestion();
        awaitingConfirm = false; gluedToLetter = false;
        var fx = new List<Effect> { new HideOverlay() };
        if (w.Length > 0)
        {
            if (m != AccentMode) fx.Add(new RecordAccept(w, m));
            fx.AddRange(History(w, text, m, "accepted"));
        }
        fx.Add(new Backspaces(n, m == AccentMode ? w + " " : w));
        fx.Add(new Text(gap + text + trailing));
        return fx;
    }

    List<Effect> Dismiss()
    {
        var (w, m) = (triggerWord, triggerMode);
        var offered = suggestion ?? "";
        ClearSuggestion();
        awaitingConfirm = false; justDismissed = true; gluedToLetter = false;
        var fx = new List<Effect>();
        if (w.Length > 0)
        {
            if (m != AccentMode) fx.Add(new RecordDismiss(w, m));
            fx.AddRange(History(w, offered, m, "dismissed"));
        }
        fx.Add(new HideOverlay());
        return fx;
    }

    void ResyncRun()
    {
        if (buffer.Count == 0) { bufferMode = ""; switchIndex = 0; return; }
        bufferMode = Script(buffer[^1]);
        int start = buffer.Count - 1;
        while (start > 0 && Script(buffer[start - 1]) == bufferMode) start--;
        switchIndex = start;
        gluedToLetter = start > 0;
    }

    public (bool Pass, List<Effect> Effects) Handle(Event ev, Environment env)
    {
        if (ev is TapDisabled)
        {
            var fx = new List<Effect> { new ReenableHook() };
            fx.AddRange(CancelPending());
            fx.Add(new RefreshLayout());
            return (true, fx);
        }
        if (env.Paused) return (true, new());
        if (env.OwnWindowFocused) return (true, CancelPending());
        if (ev is MouseDown) return (true, CancelPending());
        if (ev is not KeyDown key) return (true, new());
        if (key.Synthetic) return (true, new());
        if (env.InSecureContext?.Invoke() == true) return (true, CancelPending());

        if (key.Keycode == KcH && key.Flags.HasFlag(Mods.Control) && key.Flags.HasFlag(Mods.Option)
            && !key.Flags.HasFlag(Mods.Command))
            return (false, new() { new OpenHistory() });
        if ((key.Flags & (Mods.Command | Mods.Control | Mods.Option)) != 0)
        {
            var fx = awaitingConfirm ? Dismiss() : new List<Effect>();
            ClearBuffer();
            return (true, fx);
        }

        if (awaitingConfirm)
        {
            if ((key.Keycode == KcSpace && Config.AcceptKey == "space")
                || (key.Keycode == KcReturn && Config.AcceptKey == "enter"))
                return (false, Accept());
            if (key.Keycode == KcEscape) return (false, Dismiss());
            if (key.Keycode == KcBackspace)
            {
                if (Config.DismissBackspace)
                {
                    var last = triggerLastChar;
                    var fx = Dismiss();
                    if (last.Length > 0) fx.Add(new Text(last));
                    return (true, fx);
                }
                return (true, Dismiss());
            }
            var d = Dismiss();
            ClearBuffer();
            return (true, d);
        }

        if (key.Keycode == KcSpace)
        {
            if (justDismissed) { justDismissed = false; ClearBuffer(); return (true, new()); }
            var run = string.Concat(buffer);
            int switchAtSpace = switchIndex;
            var decision = Decider.Decide(run, switchIndex, bufferMode, Context);
            buffer.Clear(); bufferMode = ""; switchIndex = 0;
            if (decision is not null)
            {
                if (decision.Word.Length == run.Length && switchAtSpace > 0) gluedToLetter = false;
                suggestion = decision.Suggestion;
                wordLength = decision.Word.Length;
                triggerLastChar = decision.Word.Length > 0 ? decision.Word[^1].ToString() : "";
                triggerWord = decision.Word;
                triggerMode = decision.RecordMode;
                awaitingConfirm = true;
                return (false, new() { new ShowOverlay(decision.Suggestion) });
            }
            gluedToLetter = false;
            var fx = new List<Effect>();
            if (Context.Langs.Count > 0 && run.Length >= AccentMinLen && run.IsAsciiPy() && run.IsAlphaPy())
                fx.Add(new CheckAccent(run));
            return (true, fx);
        }
        if (key.Keycode == KcBackspace)
        {
            if (buffer.Count > 0) { buffer.RemoveAt(buffer.Count - 1); ResyncRun(); }
            else gluedToLetter = false;
            return (true, new());
        }
        if (key.Keycode is KcReturn or KcEscape or KcTab) { ClearBuffer(); return (true, new()); }

        if (key.Chars.Length == 0) return (true, new());
        var ch = key.Chars[0].ToString();
        bool isThai = key.Chars[0].IsThai();
        bool isEn = Decider.Lexicon.Tables.EnToThai.ContainsKey(ch);
        bool isExtra = Decider.ActiveExtraChars.Contains(ch);
        if (isThai || isEn || isExtra)
        {
            justDismissed = false;
            var script = Script(ch);
            if (buffer.Count == 0) { switchIndex = 0; gluedToLetter = false; }
            else if (script != bufferMode) { switchIndex = buffer.Count; gluedToLetter = true; }
            buffer.Add(ch);
            bufferMode = script;
            if (buffer.Count > Mixed.MaxRun)
            {
                int dropped = buffer.Count - Mixed.MaxRun;
                buffer.RemoveRange(0, dropped);
                switchIndex = Math.Max(0, switchIndex - dropped);
            }
        }
        else ClearBuffer();
        return (true, new());
    }

    public List<Effect> MaybeAccent(string word, Environment env)
    {
        if (awaitingConfirm || buffer.Count > 0 || env.Paused) return new();
        if (env.OwnWindowFocused || env.InSecureContext?.Invoke() == true) return new();
        // An English word is spelled right in English: French or German being on
        // must not turn "thai" into "thaï" (v0.7.4, main._maybe_accent).
        if (Decider.Lexicon.IsEnglishWord(word)) return new();
        foreach (var lang in Context.Langs)
        {
            var accented = Context.Speller.Accented(word, lang);
            if (string.IsNullOrEmpty(accented)) continue;
            suggestion = accented;
            wordLength = word.Length + 1;
            triggerLastChar = word[^1].ToString();
            triggerWord = word;
            triggerMode = AccentMode;
            awaitingConfirm = true;
            return new() { new ShowOverlay(accented) };
        }
        return new();
    }

    public bool OverlayIsCurrent(string text) => awaitingConfirm && suggestion == text;

    public List<Effect> Pause() => CancelPending();
}
