using System.Text.Json;
using System.Text.RegularExpressions;

namespace Retype.Core;

/// <summary>A spelling service for the languages with no word list here (lexicon.SpellChecker).</summary>
public interface ISpeller
{
    bool Knows(string word, string lang);
    string? Accented(string word, string lang);
}

/// <summary>lexicon.SpellChecker's rules, applied before the service is asked.</summary>
public static class SpellRules
{
    static readonly Regex Spellable = new(@"^[^\W\d_]+(?:['’-][^\W\d_]+)*$",
                                          RegexOptions.CultureInvariant);

    public static bool IsSpellable(string word) => Spellable.IsMatch(word);

    /// <summary>ALL-CAPS is asked capitalised: the service reads capitals as acronyms.</summary>
    public static string QueryForm(string word) =>
        word.Length > 1 && word.IsUpperPy() ? word.Capitalize() : word;
}

/// <summary>Answers from golden/spell.jsonl; an unrecorded question is a divergence.</summary>
public sealed class RecordedSpeller : ISpeller
{
    readonly Dictionary<(string, string), bool> knows = new();
    readonly Dictionary<(string, string), string?> accented = new();
    public List<string> Unrecorded { get; } = new();

    public RecordedSpeller(string jsonl)
    {
        foreach (var line in jsonl.Split('\n', StringSplitOptions.RemoveEmptyEntries))
        {
            using var doc = JsonDocument.Parse(line);
            var r = doc.RootElement;
            var key = (r.GetProperty("word").GetString()!, r.GetProperty("lang").GetString()!);
            var o = r.GetProperty("out");
            if (r.GetProperty("kind").GetString() == "knows") knows[key] = o.GetBoolean();
            else accented[key] = o.ValueKind == JsonValueKind.String ? o.GetString() : null;
        }
    }

    public bool Knows(string word, string lang)
    {
        if (knows.TryGetValue((word, lang), out var a)) return a;
        Unrecorded.Add($"knows({word}, {lang})");
        return false;
    }

    public string? Accented(string word, string lang)
    {
        if (accented.TryGetValue((word, lang), out var a)) return a;
        Unrecorded.Add($"accented({word}, {lang})");
        return null;
    }
}
