using System.Text.Json;
using System.Text.Json.Nodes;

namespace Retype.Core;

/// <summary>
/// The daemon's files in the Python/Swift formats (jsonstore, history,
/// personal, updater.UserTracker, settings) — the same shapes, so a data
/// folder can move between the implementations.
/// </summary>
public static class JsonStore
{
    public static JsonObject Read(string path)
    {
        try
        {
            if (!File.Exists(path)) return new JsonObject();
            var text = File.ReadAllText(path);
            return string.IsNullOrWhiteSpace(text) ? new JsonObject()
                 : JsonNode.Parse(text) as JsonObject ?? new JsonObject();
        }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException)
        {
            return new JsonObject();
        }
    }

    static readonly JsonSerializerOptions Pretty = new()
    {
        WriteIndented = true,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    /// <summary>
    /// Atomic: write a temp file beside it, then replace. These files hold
    /// words the user typed; on macOS they are chmod 0600. On Windows the data
    /// directory is under %APPDATA%, whose inherited ACL already limits it to
    /// the user (and SYSTEM/Administrators) — the same effect, so no explicit
    /// ACL is set here. RETYPE_DATA_DIR pointed elsewhere loses that.
    /// </summary>
    public static void Write(string path, JsonObject data)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var tmp = Path.Combine(Path.GetDirectoryName(path)!, $".{Path.GetFileName(path)}.{Guid.NewGuid():N}.tmp");
        try
        {
            File.WriteAllText(tmp, data.ToJsonString(Pretty));
            File.Move(tmp, path, overwrite: true);
        }
        finally
        {
            if (File.Exists(tmp)) File.Delete(tmp);
        }
    }

    public static DateTime Mtime(string path) =>
        File.Exists(path) ? File.GetLastWriteTimeUtc(path) : DateTime.MinValue;
}

public sealed record SettingsFile(string AcceptKey = "space", bool DismissBackspace = false,
    bool HistoryEnabled = true, List<string>? Languages = null, List<string>? EnabledPairs = null,
    List<string>? DisabledPairs = null)
{
    static List<string> Strings(JsonNode? n) =>
        n is JsonArray a ? a.Select(x => x?.GetValue<string>() ?? "").Where(s => s.Length > 0).ToList() : new();

    public static SettingsFile Load(string path)
    {
        var d = JsonStore.Read(path);
        return new SettingsFile(
            d["accept_key"]?.GetValue<string>() ?? "space",
            d["dismiss_bs"]?.GetValue<bool>() ?? false,
            d["history_enabled"]?.GetValue<bool>() ?? true,
            Strings(d["languages"]), Strings(d["enabled_pairs"]), Strings(d["disabled_pairs"]));
    }
}

public sealed class HistoryStore
{
    public const int MaxEntries = 300;
    readonly string path;
    public List<JsonObject> Entries { get; private set; }
    bool dirty;

    public HistoryStore(string path)
    {
        this.path = path;
        Entries = (JsonStore.Read(path)["entries"] as JsonArray ?? new JsonArray())
            .OfType<JsonObject>().Select(o => (JsonObject)o.DeepClone()).Take(MaxEntries).ToList();
    }

    public void Record(string typed, string suggested, string mode, string action)
    {
        if (typed.Length == 0 || suggested.Length == 0) return;
        Entries.Insert(0, new JsonObject
        {
            ["ts"] = DateTimeOffset.UtcNow.ToUnixTimeSeconds(), ["typed"] = typed,
            ["suggested"] = suggested, ["mode"] = mode, ["action"] = action,
        });
        if (Entries.Count > MaxEntries) Entries.RemoveRange(MaxEntries, Entries.Count - MaxEntries);
        dirty = true;
    }

    public bool Flush()
    {
        if (!dirty) return false;
        dirty = false;
        try { JsonStore.Write(path, Wrap(Entries)); return true; }
        catch (IOException) { return false; }
    }

    public void Clear() { Entries = new(); dirty = false; JsonStore.Write(path, Wrap(Entries)); }

    static JsonObject Wrap(List<JsonObject> entries) => new()
    {
        ["version"] = 1,
        ["entries"] = new JsonArray(entries.Select(e => (JsonNode)e.DeepClone()).ToArray()),
    };

    public static List<JsonObject> Filter(IEnumerable<JsonObject> entries, string query)
    {
        var q = query.Trim().Lower();
        if (q.Length == 0) return entries.ToList();
        return entries.Where(e => (e["typed"]?.GetValue<string>() ?? "").Lower().Contains(q)
                               || (e["suggested"]?.GetValue<string>() ?? "").Lower().Contains(q)).ToList();
    }
}

public sealed class TrackerStore
{
    public const int DismissThreshold = 2;
    static readonly Dictionary<string, (string Dismissed, string Excluded)> Buckets = new()
    {
        ["en"] = ("dismissed_en", "en_exclusions"), ["thai"] = ("dismissed_th", "th_exclusions"),
        ["th"] = ("dismissed_th", "th_exclusions"), ["de"] = ("dismissed_de", "de_exclusions"),
        ["fr"] = ("dismissed_fr", "fr_exclusions"), ["it"] = ("dismissed_it", "it_exclusions"),
    };
    readonly string path;
    readonly JsonObject data;

    public TrackerStore(string path)
    {
        this.path = path;
        data = JsonStore.Read(path);
        foreach (var (dismissed, excluded) in Buckets.Values)
        {
            if (data[dismissed] is not JsonObject) data[dismissed] = new JsonObject();
            if (data[excluded] is not JsonArray) data[excluded] = new JsonArray();
        }
    }

    JsonArray List(string key) => (JsonArray)data[key]!;
    JsonObject Counts(string key) => (JsonObject)data[key]!;
    void Save() => JsonStore.Write(path, data);

    public HashSet<string> Exclusions(string bucket) =>
        Buckets.TryGetValue(bucket, out var b)
            ? List(b.Excluded).Select(x => x!.GetValue<string>()).ToHashSet() : new();

    public Dictionary<string, HashSet<string>> AllExclusions => new[] { "en", "thai", "de", "fr", "it" }
        .ToDictionary(b => b, Exclusions);

    public void RecordDismiss(string word, string mode)
    {
        if (!Buckets.TryGetValue(mode, out var b)) return;
        var counts = Counts(b.Dismissed);
        int n = (counts[word]?.GetValue<int>() ?? 0) + 1;
        counts[word] = n;
        var list = List(b.Excluded);
        if (n >= DismissThreshold && !list.Any(x => x!.GetValue<string>() == word)) list.Add(word);
        Save();
    }

    public void Exclude(string word, string mode)
    {
        if (!Buckets.TryGetValue(mode, out var b) || word.Length == 0) return;
        var list = List(b.Excluded);
        if (list.Any(x => x!.GetValue<string>() == word)) return;
        list.Add(word);
        Save();
    }

    public void RecordAccept(string word, string mode)
    {
        if (!Buckets.TryGetValue(mode, out var b)) return;
        bool changed = false;
        var list = List(b.Excluded);
        var hit = list.FirstOrDefault(x => x!.GetValue<string>() == word);
        if (hit is not null) { list.Remove(hit); changed = true; }
        if (Counts(b.Dismissed).Remove(word)) changed = true;
        if (changed) Save();
    }
}

public sealed class PersonalStore
{
    readonly string path;
    DateTime mtime;
    public List<JsonObject> Entries { get; private set; } = new();
    public PersonalIndex Index { get; private set; } = PersonalIndex.Empty;

    public PersonalStore(string path) { this.path = path; Reload(); }

    public void Reload()
    {
        Entries = (JsonStore.Read(path)["entries"] as JsonArray ?? new JsonArray()).OfType<JsonObject>()
            .Where(e => !string.IsNullOrEmpty(e["word"]?.GetValue<string>()))
            .Select(e => (JsonObject)e.DeepClone()).ToList();
        mtime = JsonStore.Mtime(path);
        Rebuild();
    }

    public bool ReloadIfChanged()
    {
        if (JsonStore.Mtime(path) == mtime) return false;
        Reload();
        return true;
    }

    void Rebuild() => Index = new PersonalIndex(Entries.Select(e => (
        e["word"]!.GetValue<string>(), e["lang"]?.GetValue<string>() ?? "",
        (IReadOnlyList<string>)((e["twins"] as JsonArray)?.Select(t => t!.GetValue<string>()).ToList()
                                ?? new List<string>()))));

    public sealed record AddResult(string Word, string Lang, List<string> Twins, List<string> Conflicts,
                                   List<string> Warnings, bool Added, string Reason);

    public AddResult Add(string raw, bool force, Lexicon lexicon)
    {
        var word = raw.Trim();
        var lang = PersonalIndex.DetectLang(word);
        AddResult Fail(string why, List<string>? twins = null, List<string>? c = null, List<string>? w = null) =>
            new(word, lang, twins ?? new(), c ?? new(), w ?? new(), false, why);
        if (word.Length < 2) return Fail("too short");
        if (Entries.Any(e => e["word"]!.GetValue<string>().Lower() == word.Lower())) return Fail("already added");
        var twins = PersonalIndex.Twins(word, lang, lexicon);
        if (twins.Count == 0) return Fail("cannot be typed on the other layout");
        var (conflicts, warnings) = PersonalIndex.CheckTwins(twins, lang, lexicon);
        if (conflicts.Count > 0 && !force) return Fail("twin is an everyday word", twins, conflicts, warnings);
        var entry = new JsonObject
        {
            ["word"] = word, ["lang"] = lang,
            ["twins"] = new JsonArray(twins.Select(t => (JsonNode)t).ToArray()),
            ["added"] = DateTimeOffset.UtcNow.ToUnixTimeSeconds(),
        };
        if (conflicts.Count > 0) entry["forced"] = true;
        Entries.Add(entry);
        Save();
        return new(word, lang, twins, conflicts, warnings, true, "");
    }

    public bool Remove(string word)
    {
        int before = Entries.Count;
        Entries = Entries.Where(e => e["word"]!.GetValue<string>() != word).ToList();
        if (Entries.Count == before) return false;
        Save();
        return true;
    }

    void Save()
    {
        JsonStore.Write(path, new JsonObject
        {
            ["version"] = 1,
            ["entries"] = new JsonArray(Entries.Select(e => (JsonNode)e.DeepClone()).ToArray()),
        });
        mtime = JsonStore.Mtime(path);
        Rebuild();
    }
}

public static class EnInternet
{
    public static HashSet<string> Load(string path) =>
        File.Exists(path)
            ? File.ReadAllLines(path).Select(l => l.Trim().Lower()).Where(l => l.Length > 0).ToHashSet()
            : new();
}
