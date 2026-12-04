using System.Text.Json.Nodes;
using Retype.Core;

namespace Retype.Windows;

/// <summary>panel.py: "Swap History" and "My Words". An ordinary window that
/// takes focus, so the language-switch key works in its field (v0.7.1).</summary>
sealed class SwapForm : Form
{
    public const string HistoryMode = "history", DictionaryMode = "dictionary";
    readonly TextBox search = new() { Dock = DockStyle.Top, PlaceholderText = "type to search…" };
    readonly ListView list = new() { Dock = DockStyle.Fill, View = View.Details, FullRowSelect = true,
                                     MultiSelect = false, HideSelection = false };
    readonly FlowLayoutPanel buttons = new() { Dock = DockStyle.Bottom, Height = 40,
                                               FlowDirection = FlowDirection.RightToLeft, Padding = new Padding(6) };
    readonly Label status = new() { AutoSize = true, ForeColor = SystemColors.GrayText, Margin = new Padding(6, 10, 6, 6) };
    string mode = HistoryMode, message = "", pendingWord = "";

    public Func<List<JsonObject>> Entries = () => new();
    public Func<List<JsonObject>> Words = () => new();
    public Func<string, bool, PersonalStore.AddResult?> AddWord = (_, _) => null;
    public Action<string> RemoveWord = _ => { };
    public Action<string, string> NeverSuggest = (_, _) => { };
    public Action ClearHistory = () => { };

    public SwapForm()
    {
        Text = "Retype";
        Size = new Size(640, 480);
        StartPosition = FormStartPosition.CenterScreen;
        list.Columns.Add("", 300);
        list.Columns.Add("", 120);
        Controls.Add(list);
        Controls.Add(search);
        Controls.Add(buttons);
        search.TextChanged += (_, _) => Refresh(keepMessage: false);
        FormClosing += (_, e) => { if (e.CloseReason == CloseReason.UserClosing) { e.Cancel = true; Hide(); } };
        KeyPreview = true;
    }

    public bool FocusedByUser => Visible && ContainsFocus && Form.ActiveForm == this;

    public void ShowMode(string newMode)
    {
        mode = newMode;
        message = ""; pendingWord = "";
        search.Text = "";
        search.PlaceholderText = mode == HistoryMode ? "type to search…" : "type a word, then Add";
        Text = mode == HistoryMode ? "Swap History" : "My Words";
        Refresh(keepMessage: false);
        Show();
        WindowState = FormWindowState.Normal;
        Activate();
        search.Focus();
    }

    void Refresh(bool keepMessage)
    {
        if (!keepMessage) message = "";
        list.BeginUpdate();
        list.Items.Clear();
        var query = search.Text;
        if (mode == HistoryMode)
        {
            var all = Entries();
            var rows = HistoryStore.Filter(all, query).Take(60).ToList();
            foreach (var e in rows)
            {
                var arrow = e["action"]?.GetValue<string>() == "accepted" ? "→" : "✕";
                var when = DateTimeOffset.FromUnixTimeSeconds(e["ts"]?.GetValue<long>() ?? 0).LocalDateTime;
                var item = new ListViewItem($"{e["typed"]}  {arrow}  {e["suggested"]}") { Tag = e };
                item.SubItems.Add(when.ToString("dd MMM HH:mm"));
                list.Items.Add(item);
            }
            if (message.Length == 0) message = $"{rows.Count} of {all.Count} swaps";
        }
        else
        {
            var all = Words();
            foreach (var e in all)
            {
                var word = e["word"]?.GetValue<string>() ?? "";
                if (query.Length > 0 && !word.Contains(query, StringComparison.OrdinalIgnoreCase)) continue;
                var twins = string.Join(", ", (e["twins"] as JsonArray ?? new JsonArray()).Select(t => t?.GetValue<string>()));
                var item = new ListViewItem($"{word}    typed as {twins}") { Tag = e };
                item.SubItems.Add(e["lang"]?.GetValue<string>() == PersonalIndex.Thai ? "ไทย" : "latin");
                list.Items.Add(item);
            }
            if (message.Length == 0) message = $"{all.Count} word(s)";
        }
        list.EndUpdate();
        RenderButtons();
        status.Text = message;
    }

    void RenderButtons()
    {
        buttons.Controls.Clear();
        void Add(string title, Action action)
        {
            var b = new Button { Text = title, AutoSize = true };
            b.Click += (_, _) => action();
            buttons.Controls.Add(b);
        }
        JsonObject? Selected() => list.SelectedItems.Count > 0 ? list.SelectedItems[0].Tag as JsonObject : null;
        if (mode == HistoryMode)
        {
            Add("Clear all", () => { ClearHistory(); Say("history cleared"); });
            Add("Never", () => { if (Selected() is { } e) { NeverSuggest(S(e, "typed"), S(e, "mode")); Say("will not be suggested again"); } });
            Add("Add word", () => { if (Selected() is { } e) AddTyped(S(e, "suggested")); });
            Add("Copy typed", () => { if (Selected() is { } e) { Clipboard.SetText(S(e, "typed")); Say("copied"); } });
            Add("Copy", () => { if (Selected() is { } e) { Clipboard.SetText(S(e, "suggested")); Say("copied"); } });
        }
        else
        {
            Add("Add", () => AddTyped(search.Text.Trim()));
            Add("Remove", () => { if (Selected() is { } e) { RemoveWord(S(e, "word")); Say("removed"); } });
        }
        buttons.Controls.Add(status);
    }

    static string S(JsonObject e, string key) => e[key]?.GetValue<string>() ?? "";

    void Say(string text) { message = text; Refresh(keepMessage: true); }

    void AddTyped(string word)
    {
        if (word.Length == 0) { Say("type a word first"); return; }
        var result = AddWord(word, word == pendingWord);
        if (result is null) return;
        if (result.Added)
        {
            pendingWord = "";
            search.Text = "";
            var note = result.Warnings.Count > 0 ? $"  (note: {result.Warnings[0]} is also a Thai word)" : "";
            Say($"added {result.Word} → {string.Join(", ", result.Twins)}{note}");
        }
        else if (result.Conflicts.Count > 0)
        {
            pendingWord = word;
            Say($"{word} is typed as {string.Join(", ", result.Conflicts)}, an everyday word — click Add again to add it anyway");
        }
        else
        {
            pendingWord = "";
            Say($"not added: {result.Reason}");
        }
    }
}
