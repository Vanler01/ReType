namespace Retype.Core;

/// <summary>main._recompute_active_pair, _get_suggestion and _decide.</summary>
public sealed class Decider
{
    public Policies Policies { get; }
    public Lexicon Lexicon => Policies.Lexicon;
    Tables T => Lexicon.Tables;

    public string? ActiveSource { get; private set; }
    public List<LatinPair> ActivePairs { get; private set; } = new();
    public Layout? ActiveLayout { get; private set; }
    public string? LastForeignSource { get; set; }
    public HashSet<string> ActiveExtraChars { get; private set; } = new();

    public Decider(Policies? policies = null) { Policies = policies ?? new Policies(); }

    public List<string> PairsOn(IEnumerable<string> enabled, IReadOnlyCollection<string> disabled,
                                IReadOnlySet<string> installed)
    {
        var on = enabled.Where(p => !disabled.Contains(p)).ToList();
        foreach (var pair in T.LatinPairs)
            if (!on.Contains(pair.Id) && !disabled.Contains(pair.Id) && pair.Sources.Overlaps(installed))
                on.Add(pair.Id);
        return on;
    }

    public List<string> EffectiveLangs(IEnumerable<string> langs, IReadOnlyCollection<string> enabledPairs)
    {
        var outList = langs.ToList();
        foreach (var pair in T.LatinPairs)
            if (enabledPairs.Contains(pair.Id) && !outList.Contains(pair.Code)) outList.Add(pair.Code);
        return outList;
    }

    public void Recompute(string? source, IReadOnlyCollection<string> enabledPairs)
    {
        ActiveSource = source;
        var latin = T.LatinPairs.Where(p => enabledPairs.Contains(p.Id)).ToList();
        var own = latin.Where(p => source is not null && p.Sources.Contains(source)).ToList();
        ActiveLayout = T.LatinPairs.Select(p => p.LayoutFor(source)).FirstOrDefault(l => l is not null);
        if (ActiveLayout is not null) LastForeignSource = source;
        if (own.Count > 0) ActivePairs = new() { own[0] };
        else if (source is not null && T.EnSources.Contains(source))
        {
            var last = LastForeignSource;
            ActivePairs = Py.StableSorted(latin, (a, b) =>
            {
                bool af = last is not null && a.Sources.Contains(last);
                bool bf = last is not null && b.Sources.Contains(last);
                return af == bf ? 0 : (af ? -1 : 1);
            });
        }
        else ActivePairs = new();
        var extra = new HashSet<string>();
        foreach (var p in ActivePairs) extra.UnionWith(p.ExtraChars);
        if (ActiveLayout is not null && T.ThaiKeyChars.TryGetValue(ActiveLayout.Name, out var k))
            extra.UnionWith(k);
        ActiveExtraChars = extra;
    }

    public string? EnThSuggestion(string word, string mode, PolicyContext ctx)
    {
        if (mode == "en" && ActiveLayout is not null)
            return Policies.EnTh(Lexicon.ToUsKeys(word, ActiveLayout.Name), mode, ctx, typed: word);
        return Policies.EnTh(word, mode, ctx);
    }

    public sealed record Decision(string Suggestion, string Word, string RecordMode);

    public Decision? Decide(string run, int switchIndex, string mode, PolicyContext ctx)
    {
        var tail = run[switchIndex..];
        var plain = EnThSuggestion(tail, mode, ctx);
        var recordMode = mode;
        bool latinHit = false;
        if (plain is null && mode == "en")
        {
            foreach (var pair in ActivePairs)
            {
                var hit = Policies.Latin(pair, tail, ActiveSource, LastForeignSource, ctx);
                if (hit is not null) { plain = hit; recordMode = pair.Code; latinHit = true; break; }
            }
        }
        if (switchIndex <= 0 || latinHit || ActiveLayout is not null)
            return plain is null ? null : new Decision(plain, tail, recordMode);
        var candidate = Mixed.Best(run, ctx.Personal.LatinWords, ctx.Personal.ThaiWords, Lexicon);
        if (candidate is not null)
        {
            double floor = plain is not null ? Mixed.PlainScore(tail) : 0.0;
            if (candidate.Score >= floor + T.MixedMargin)
                return new Decision(candidate.Text, run, candidate.Lang == Mixed.En ? "thai" : "en");
        }
        return plain is null ? null : new Decision(plain, tail, recordMode);
    }
}
