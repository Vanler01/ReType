using System.Reflection;
using System.Text.Json;

namespace Retype.Core;

/// <summary>One foreign layout a Latin pair covers (pairs.Layout).</summary>
public sealed record Layout(string Source, string Name,
                            IReadOnlyDictionary<string, string> ToForeign,
                            IReadOnlyDictionary<string, string> ToUs);

/// <summary>One Latin pair: en-de, en-fr, en-it.</summary>
public sealed record LatinPair(string Id, string Code, int MinLen, HashSet<string> ShortAllow,
                               IReadOnlyList<Layout> Layouts, HashSet<string> ExtraChars)
{
    public HashSet<string> Sources { get; } = Layouts.Select(l => l.Source).ToHashSet();
    public Layout? LayoutFor(string? source) =>
        source is null ? null : Layouts.FirstOrDefault(l => l.Source == source);
}

/// <summary>Every key table and constant exported by tools/export_golden.py.</summary>
public sealed class Tables
{
    public Dictionary<string, string> EnToThai = new(), ThaiToEn = new(),
        KedmaneeFull = new(), FullToEn = new();
    public Dictionary<string, Dictionary<string, string>> FullToUs = new(), FullImages = new();
    public Dictionary<string, HashSet<string>> ThaiKeyChars = new();
    public HashSet<string> ThaiBadStart = new(), ThaiNonConsonant = new(), ChatWords = new(),
        EnInternet = new(), EnSources = new();
    public int CommonWordMinFreq = 2000, PhraseMinLen = 5, MaxPhraseLen = 40;
    public double MixedMargin = 0.3;
    public Dictionary<string, bool> OutputWritesSpaces = new();
    public List<LatinPair> LatinPairs = new();

    static readonly Lazy<Tables> shared = new(() => Parse(Resources.Text("tables.json")));
    public static Tables Shared => shared.Value;

    static Dictionary<string, string> Map(JsonElement e) =>
        e.ValueKind == JsonValueKind.Object
            ? e.EnumerateObject().ToDictionary(p => p.Name, p => p.Value.GetString()!)
            : new();

    static HashSet<string> Set(JsonElement e) =>
        e.ValueKind == JsonValueKind.Array
            ? e.EnumerateArray().Select(x => x.GetString()!).ToHashSet()
            : new();

    public static Tables Parse(string json)
    {
        using var doc = JsonDocument.Parse(json);
        var r = doc.RootElement;
        JsonElement Get(string k) => r.TryGetProperty(k, out var v) ? v : default;
        int Int(string k, int fallback) =>
            Get(k).ValueKind == JsonValueKind.Number ? Get(k).GetInt32() : fallback;
        IEnumerable<JsonProperty> Props(string k) =>
            Get(k).ValueKind == JsonValueKind.Object ? Get(k).EnumerateObject() : Enumerable.Empty<JsonProperty>();
        var t = new Tables
        {
            EnToThai = Map(Get("EN_TO_THAI")), ThaiToEn = Map(Get("THAI_TO_EN")),
            KedmaneeFull = Map(Get("KEDMANEE_FULL")), FullToEn = Map(Get("FULL_TO_EN")),
            ThaiBadStart = Set(Get("THAI_BAD_START")), ThaiNonConsonant = Set(Get("THAI_NON_CONSONANT")),
            ChatWords = Set(Get("CHAT_WORDS")), EnInternet = Set(Get("EN_INTERNET")),
            CommonWordMinFreq = Int("COMMON_WORD_MIN_FREQ", 2000),
            PhraseMinLen = Int("PHRASE_MIN_LEN", 5),
            MaxPhraseLen = Int("MAX_PHRASE_LEN", 40),
            MixedMargin = Get("MIXED_MARGIN").ValueKind == JsonValueKind.Number
                ? Get("MIXED_MARGIN").GetDouble() : 0.3,
        };
        foreach (var p in Props("FULL_TO_US")) t.FullToUs[p.Name] = Map(p.Value);
        foreach (var p in Props("FULL")) t.FullImages[p.Name] = Map(p.Value);
        foreach (var p in Props("THAI_KEY_CHARS")) t.ThaiKeyChars[p.Name] = Set(p.Value);
        foreach (var p in Props("OUTPUT_WRITES_SPACES")) t.OutputWritesSpaces[p.Name] = p.Value.GetBoolean();
        foreach (var p in Props("SOURCES")) if (p.Name == "en") t.EnSources = Set(p.Value);
        var allow = Get("SHORT_ALLOW");
        var pairs = Get("LATIN_PAIRS");
        if (pairs.ValueKind != JsonValueKind.Array) return t;
        foreach (var pair in pairs.EnumerateArray())
        {
            var code = pair.GetProperty("code").GetString()!;
            var layouts = pair.GetProperty("layouts").EnumerateArray().Select(l => new Layout(
                l.GetProperty("source").GetString()!, l.GetProperty("name").GetString()!,
                Map(l.GetProperty("to_foreign")), Map(l.GetProperty("to_us")))).ToList();
            t.LatinPairs.Add(new LatinPair(pair.GetProperty("id").GetString()!, code,
                pair.GetProperty("min_len").GetInt32(),
                allow.ValueKind == JsonValueKind.Object && allow.TryGetProperty(code, out var a) ? Set(a) : new(), layouts,
                Set(pair.GetProperty("extra_chars"))));
        }
        return t;
    }
}

static class Resources
{
    public static string Text(string name)
    {
        using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(name)
            ?? throw new InvalidOperationException($"Retype.Core: resource {name} missing");
        using var reader = new StreamReader(stream);
        return reader.ReadToEnd();
    }

    public static IEnumerable<string> Lines(string name) =>
        Text(name).Split('\n', StringSplitOptions.RemoveEmptyEntries);
}
