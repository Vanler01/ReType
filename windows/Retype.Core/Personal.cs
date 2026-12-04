namespace Retype.Core;

/// <summary>The user's own words — lookup side of personal.py.</summary>
public sealed class PersonalIndex
{
    public const string Latin = "latin", Thai = "th";
    readonly Dictionary<string, (string Word, string Lang)> byTwin = new();
    public HashSet<string> LatinWords { get; } = new();
    public HashSet<string> ThaiWords { get; } = new();

    public static readonly PersonalIndex Empty = new(Array.Empty<(string, string, IReadOnlyList<string>)>());

    public PersonalIndex(IEnumerable<(string Word, string Lang, IReadOnlyList<string> Twins)> entries)
    {
        foreach (var (word, lang, twins) in entries)
        {
            if (lang == Latin) LatinWords.Add(word.Lower());
            if (lang == Thai) ThaiWords.Add(word);
            foreach (var twin in twins) byTwin.TryAdd(twin, (word, lang));
        }
    }

    /// <summary>From words alone, twins computed as add() would (typebench._FakeDictionary).</summary>
    public static PersonalIndex FromWords(IEnumerable<string> words, Lexicon lexicon) =>
        new(words.Select(w =>
        {
            var lang = DetectLang(w);
            return (w, lang, (IReadOnlyList<string>)Twins(w, lang, lexicon));
        }));

    public static string DetectLang(string word) => word.Any(c => c.IsThai()) ? Thai : Latin;

    static List<string> CaseVariants(string word)
    {
        var outList = new List<string>();
        foreach (var v in new[] { word, word.Lower(), word.Upper(), word.Capitalize() })
            if (v.Length > 0 && !outList.Contains(v)) outList.Add(v);
        return outList;
    }

    public static List<string> Twins(string word, string lang, Lexicon lexicon)
    {
        var twins = new List<string>();
        foreach (var variant in CaseVariants(word))
        {
            string? twin = lang == Thai
                ? lexicon.ThaiToEnglish(variant)
                : variant.Chars().All(lexicon.Tables.KedmaneeFull.ContainsKey)
                    ? string.Concat(variant.Chars().Select(c => lexicon.Tables.KedmaneeFull[c]))
                    : null;
            if (!string.IsNullOrEmpty(twin) && !twins.Contains(twin)) twins.Add(twin);
        }
        return twins;
    }

    public static (List<string> Blocking, List<string> Warning) CheckTwins(
        List<string> twins, string lang, Lexicon lexicon)
    {
        if (lang == Thai) return (twins.Where(t => lexicon.IsEnglishWord(t)).ToList(), new());
        var valid = twins.Where(lexicon.IsValidThaiWord).ToList();
        var blocking = valid.Where(lexicon.IsCommonThaiWord).ToList();
        return (blocking, valid.Where(t => !blocking.Contains(t)).ToList());
    }

    public string? Lookup(string typed, string mode)
    {
        if (!byTwin.TryGetValue(typed, out var hit)) return null;
        var wanted = mode == "thai" ? Latin : Thai;
        return hit.Lang == wanted ? hit.Word : null;
    }
}
