using Retype.Core;
using Xunit;

namespace Retype.Core.Tests;

/// <summary>The files are shared with the Python and Swift daemons.</summary>
public class StoreTests : IDisposable
{
    readonly string dir = Path.Combine(Path.GetTempPath(), "retype-store-" + Guid.NewGuid().ToString("N"));
    public void Dispose() { if (Directory.Exists(dir)) Directory.Delete(dir, true); }
    string F(string name) => Path.Combine(dir, name);

    [Fact]
    public void TrackerLearnsAfterTwoDismissalsAndForgetsOnAccept()
    {
        var t = new TrackerStore(F("user_learned.json"));
        t.RecordDismiss("vs", "en");
        Assert.DoesNotContain("vs", t.Exclusions("en"));
        t.RecordDismiss("vs", "en");
        Assert.Contains("vs", new TrackerStore(F("user_learned.json")).Exclusions("en"));
        t.RecordAccept("vs", "en");
        Assert.DoesNotContain("vs", new TrackerStore(F("user_learned.json")).Exclusions("en"));
    }

    [Fact]
    public void HistoryIsCappedNewestFirst()
    {
        var h = new HistoryStore(F("history.json"));
        Assert.False(h.Flush());
        for (int i = 0; i < 305; i++) h.Record($"w{i}", "s", "en", "accepted");
        h.Record("", "s", "en", "accepted");
        Assert.Equal(300, h.Entries.Count);
        Assert.Equal("w304", h.Entries[0]["typed"]!.GetValue<string>());
        Assert.True(h.Flush());
        Assert.Equal(300, new HistoryStore(F("history.json")).Entries.Count);
    }

    [Fact]
    public void PersonalAddMatchesPython()
    {
        var p = new PersonalStore(F("personal_dict.json"));
        var added = p.Add("Maccy", false, Lexicon.Shared);
        Assert.True(added.Added);
        Assert.Contains("?ฟแแั", added.Twins);
        Assert.Equal("Maccy", p.Index.Lookup("?ฟแแั", "thai"));
        var blocked = p.Add("8o", false, Lexicon.Shared);      // คน: an everyday word
        Assert.False(blocked.Added);
        Assert.Equal(new[] { "คน" }, blocked.Conflicts);
        Assert.True(p.Add("8o", true, Lexicon.Shared).Added);
        var warned = p.Add("so", false, Lexicon.Shared);        // หน: a rare word — a warning
        Assert.True(warned.Added);
        Assert.Equal(new[] { "หน", "ฆน" }, warned.Warnings);
        Assert.True(p.Remove("Maccy"));
    }

    [Fact]
    public void SettingsDefaults() => Assert.Equal("space", SettingsFile.Load(F("settings.json")).AcceptKey);
}
