namespace Retype.Core;

/// <summary>One word typed across two layouts (mixed.py): "vำพหรนื" is "version".</summary>
public static class Mixed
{
    public const string En = "en", Th = "th";
    const int MinLength = 4, MaxCandidates = 8;
    public const int MaxRun = 40;
    const double BasePersonal = 1.2, BaseDictionary = 1.0, BaseCommonBonus = 0.3,
        LengthWeight = 0.5, SwitchPenalty = 0.15, BoundaryPenalty = 0.5;

    public sealed record Candidate(string Text, string Lang, double Score);

    static List<(string Script, string Text)> Scripts(string run)
    {
        var pieces = new List<(string, string)>();
        foreach (var c in run)
        {
            var script = c.IsThai() ? Th : En;
            if (pieces.Count > 0 && pieces[^1].Item1 == script)
                pieces[^1] = (script, pieces[^1].Item2 + c);
            else pieces.Add((script, c.ToString()));
        }
        return pieces;
    }

    static int Switches(string run) => Math.Max(0, Scripts(run).Count - 1);

    static string? ToThai(string run, Lexicon lx)
    {
        var sb = new System.Text.StringBuilder();
        foreach (var c in run)
        {
            if (c.IsThai()) sb.Append(c);
            else if (lx.Tables.EnToThai.TryGetValue(c.ToString(), out var t)) sb.Append(t);
            else return null;
        }
        return sb.ToString();
    }

    static List<string> ToEnglish(string run, Lexicon lx)
    {
        var perChar = new List<List<string>>();
        foreach (var c in run)
        {
            var ch = c.ToString();
            if (c.IsThai())
            {
                if (!lx.Tables.ThaiToEn.TryGetValue(ch, out var key)) return new();
                perChar.Add(new() { key });
                continue;
            }
            var options = new List<string> { ch };
            if (lx.Tables.FullToEn.TryGetValue(ch, out var other) && other != ch) options.Add(other);
            perChar.Add(options);
        }
        long total = 1;
        foreach (var o in perChar) total *= o.Count;
        IEnumerable<long> picks = total <= MaxCandidates
            ? Enumerable.Range(0, (int)total).Select(i => (long)i)
            : Enumerable.Range(0, MaxCandidates).Select(i => i * (total / MaxCandidates));
        var readings = new List<string>();
        foreach (var index in picks)
        {
            long rest = index;
            var chars = new List<string>();
            for (int i = perChar.Count - 1; i >= 0; i--)
            {
                var options = perChar[i];
                chars.Add(options[(int)(rest % options.Count)]);
                rest /= options.Count;
            }
            chars.Reverse();
            readings.Add(string.Concat(chars));
        }
        return readings;
    }

    static bool IsWord(string script, string text, HashSet<string> pl, HashSet<string> pt, Lexicon lx) =>
        script == En ? lx.IsEnglishWord(text) || pl.Contains(text.Lower())
                     : lx.IsValidThaiWord(text) || pt.Contains(text);

    static bool Boundary(string run, HashSet<string> pl, HashSet<string> pt, Lexicon lx)
    {
        var p = Scripts(run);
        for (int i = 0; i + 1 < p.Count; i++)
            if (IsWord(p[i].Script, p[i].Text, pl, pt, lx) && IsWord(p[i + 1].Script, p[i + 1].Text, pl, pt, lx))
                return true;
        return false;
    }

    static bool HasLetterlessPiece(string run) =>
        Scripts(run).Any(p => p.Script == En && !p.Text.Any(char.IsLetter));

    static bool PlausibleCase(string w) =>
        w.IsLowerPy() || w.IsUpperPy() || (w[..1].IsUpperPy() && w[1..].IsLowerPy());

    public static List<Candidate> Candidates(string run, HashSet<string> pl, HashSet<string> pt, Lexicon lx)
    {
        if (run.Length < MinLength || run.Length > MaxRun || Switches(run) == 0) return new();
        bool ownOnly = HasLetterlessPiece(run);
        double penalty = SwitchPenalty * (Switches(run) - 1)
                         + (Boundary(run, pl, pt, lx) ? BoundaryPenalty : 0.0);
        double lengthBonus = LengthWeight * Math.Min(run.Length, 8) / 8;
        var found = new List<Candidate>();
        foreach (var text in ToEnglish(run, lx))
        {
            double b;
            if (pl.Contains(text.Lower())) b = BasePersonal;
            else if (ownOnly) continue;
            else if (lx.IsEnglishWord(text) && PlausibleCase(text)) b = BaseDictionary;
            else continue;
            found.Add(new Candidate(text, En, b + lengthBonus - penalty));
        }
        var thai = ToThai(run, lx);
        if (thai is not null)
        {
            if (pt.Contains(thai)) found.Add(new Candidate(thai, Th, BasePersonal + lengthBonus - penalty));
            else if (!ownOnly && lx.IsValidThaiWord(thai))
            {
                double b = BaseDictionary + (lx.IsCommonThaiWord(thai) ? BaseCommonBonus : 0.0);
                found.Add(new Candidate(thai, Th, b + lengthBonus - penalty));
            }
        }
        return Py.StableSorted(found, (a, b) =>
            a.Score != b.Score ? b.Score.CompareTo(a.Score) : a.Text.Length.CompareTo(b.Text.Length));
    }

    public static double PlainScore(string text) => BaseDictionary + LengthWeight * Math.Min(text.Length, 8) / 8;

    public static Candidate? Best(string run, HashSet<string> pl, HashSet<string> pt, Lexicon lx) =>
        Candidates(run, pl, pt, lx).FirstOrDefault();
}
