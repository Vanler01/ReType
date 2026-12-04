namespace Retype.Core;

/// <summary>Word lists and the Kedmanee key mapping (keyboard_map.py + lexicon.py).</summary>
public sealed class Lexicon
{
    public Tables Tables { get; }
    internal readonly HashSet<string> ThaiWords;
    internal readonly Dictionary<string, int> ThaiFreq = new();
    internal readonly HashSet<string> EnglishWords;
    internal readonly int MaxThaiWordLen;

    static readonly Lazy<Lexicon> shared = new(() => new Lexicon());
    public static Lexicon Shared => shared.Value;

    public Lexicon(Tables? tables = null)
    {
        Tables = tables ?? Tables.Shared;
        var words = Resources.Lines("thai_words.txt").ToList();
        ThaiWords = words.ToHashSet();
        MaxThaiWordLen = words.Count == 0 ? 0 : words.Max(w => w.Length);
        foreach (var line in Resources.Lines("tnc_freq.tsv"))
        {
            var parts = line.Split('\t');
            if (parts.Length == 2 && int.TryParse(parts[1], out var n)) ThaiFreq[parts[0]] = n;
        }
        EnglishWords = Resources.Lines("english_words.txt").Select(w => w.Trim().Lower())
                                .Where(w => w.Length > 0).ToHashSet();
    }

    public bool IsAllMappable(string w) => w.Length > 0 && w.Chars().All(Tables.ThaiToEn.ContainsKey);
    public bool IsAllEnMappable(string w) => w.Length > 0 && w.Chars().All(Tables.EnToThai.ContainsKey);

    static string? MapAll(string w, Dictionary<string, string> table)
    {
        var sb = new System.Text.StringBuilder();
        foreach (var ch in w.Chars())
        {
            if (!table.TryGetValue(ch, out var v)) return null;
            sb.Append(v);
        }
        return sb.ToString();
    }

    public string? ThaiToEnglish(string w) => MapAll(w, Tables.ThaiToEn);
    public string? EnglishToThai(string w) => MapAll(w, Tables.EnToThai);

    public bool IsValidThaiWord(string w)
    {
        if (w.Length < 2) return false;
        if (ThaiWords.Count > 0) return ThaiWords.Contains(w);
        if (Tables.ThaiBadStart.Contains(w[0].ToString())) return false;
        if (w.Length >= 3)
        {
            int run = 0;
            foreach (var ch in w.Chars())
            {
                if (Tables.ThaiNonConsonant.Contains(ch)) run = 0;
                else if (++run > 2) return false;
            }
        }
        return true;
    }

    public bool IsCommonThaiWord(string w)
    {
        if (Tables.ChatWords.Contains(w)) return true;
        if (ThaiFreq.Count == 0) return true;
        return ThaiFreq.TryGetValue(w, out var f) && f >= Tables.CommonWordMinFreq;
    }

    /// <summary>keyboard_map.to_us_keys.</summary>
    public string ToUsKeys(string text, string layout) =>
        Tables.FullToUs.TryGetValue(layout, out var table) ? text.MapChars(table) : text;

    public bool IsEnglishWord(string w, int minLen = 3) =>
        w.Length >= minLen && EnglishWords.Contains(w.Lower());
}
