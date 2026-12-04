namespace Retype.Core;

/// <summary>What the policies read besides the word (pairs.py's module globals).</summary>
public sealed class PolicyContext
{
    public List<string> Langs = new();
    public PersonalIndex Personal = PersonalIndex.Empty;
    /// <summary>Learned exclusions per bucket: "en", "thai", "de", "fr", "it".</summary>
    public Dictionary<string, HashSet<string>> Exclusions = new();
    public ISpeller Speller;
    public HashSet<string> EnCached = new();

    public PolicyContext(ISpeller speller) { Speller = speller; }

    public bool Excluded(string word, string bucket) =>
        Exclusions.TryGetValue(bucket, out var set) && set.Contains(word);
}

/// <summary>pairs.py — en-th's policy and the Latin pairs'.</summary>
public sealed class Policies
{
    public Lexicon Lexicon { get; }
    Tables T => Lexicon.Tables;

    public Policies(Lexicon? lexicon = null) { Lexicon = lexicon ?? Lexicon.Shared; }

    bool IsRealEnglishWord(string w) => w.Length >= 3 && Lexicon.EnglishWords.Contains(w.Lower());

    static bool PlausibleEnglishCase(string w) =>
        w.IsLowerPy() || w.IsUpperPy() || (w.Length > 0 && w[..1].IsUpperPy() && w[1..].IsLowerPy());

    static bool HasLetterKey(string w) => w.Any(c => char.ToLowerInvariant(c) is >= 'a' and <= 'z');

    bool IsKnownLatin(string lowered, PolicyContext ctx) =>
        Lexicon.EnglishWords.Contains(lowered) || T.EnInternet.Contains(lowered)
        || ctx.EnCached.Contains(lowered) || ctx.Personal.LatinWords.Contains(lowered);

    bool IsIntentionalEnglish(string word, PolicyContext ctx, string thai)
    {
        if (IsKnownLatin(word.Lower(), ctx)) return true;
        bool foreign = ctx.Langs.Any(l => ctx.Speller.Knows(word, l) || ctx.Speller.Knows(word.Capitalize(), l));
        if (!foreign) return false;
        return !(thai.Length > 0 && Lexicon.IsValidThaiWord(thai) && Lexicon.IsCommonThaiWord(thai));
    }

    public string? ValidThaiPhrase(string thai)
    {
        var pieces = Newmm.Segment(thai, Lexicon);
        if (pieces.Count < 2) return null;
        foreach (var p in pieces)
        {
            if (!Lexicon.IsValidThaiWord(p)) return null;
            if (p.Length == 2 && !Lexicon.IsCommonThaiWord(p)) return null;
        }
        return thai;
    }

    /// <summary>pairs._EnThPolicy.suggest.</summary>
    public string? EnTh(string word, string mode, PolicyContext ctx, string? typed = null)
    {
        typed = string.IsNullOrEmpty(typed) ? word : typed;
        var own = ctx.Personal.Lookup(word, mode);
        if (!string.IsNullOrEmpty(own)) return own;
        if (mode == "thai" && ctx.Personal.ThaiWords.Contains(word)) return null;
        if (mode == "thai" && Lexicon.IsAllMappable(word))
        {
            if (Lexicon.IsValidThaiWord(word)) return null;
            if (ctx.Excluded(word, "thai")) return null;
            var eng = Lexicon.ThaiToEnglish(word);
            if (!string.IsNullOrEmpty(eng) && eng.IsAlphaPy() && PlausibleEnglishCase(eng) && IsRealEnglishWord(eng))
                return eng;
        }
        if (mode == "en" && word.Length >= 2 && word.Length <= T.MaxPhraseLen && Lexicon.IsAllEnMappable(word))
        {
            if (ctx.Excluded(typed, "en")) return null;
            if (!HasLetterKey(word)) return null;
            var thai = Lexicon.EnglishToThai(word);
            if (!string.IsNullOrEmpty(thai) && !IsIntentionalEnglish(typed, ctx, thai))
            {
                if (Lexicon.IsValidThaiWord(thai))
                    return word.Length == 2 && !Lexicon.IsCommonThaiWord(thai) ? null : thai;
                if (word.Length >= T.PhraseMinLen && ValidThaiPhrase(thai) is string phrase) return phrase;
            }
        }
        return null;
    }

    /// <summary>pairs._LatinPolicy.suggest.</summary>
    public string? Latin(LatinPair pair, string word, string? activeSource, string? preferredSource,
                         PolicyContext ctx)
    {
        var own = pair.LayoutFor(activeSource);
        if (own is not null) return MeantEnglish(pair, word, own, ctx);
        return MeantForeign(pair, word, pair.LayoutFor(preferredSource) ?? pair.Layouts[0], ctx);
    }

    string? MeantEnglish(LatinPair pair, string word, Layout layout, PolicyContext ctx)
    {
        if (ctx.Speller.Knows(word, pair.Code) || ctx.Speller.Knows(word.Capitalize(), pair.Code)) return null;
        if (IsKnownLatin(word.Lower(), ctx)) return null;
        var swapped = word.MapChars(layout.ToUs);
        if (swapped == word || ctx.Excluded(word, pair.Code)) return null;
        return IsRealEnglishWord(swapped) && PlausibleEnglishCase(swapped) ? swapped : null;
    }

    string? MeantForeign(LatinPair pair, string word, Layout layout, PolicyContext ctx)
    {
        if (IsKnownLatin(word.Lower(), ctx)) return null;
        if (!word.Any(char.IsLetter)) return null;
        var swapped = word.MapChars(layout.ToForeign);
        if (swapped == word) return null;
        if (swapped.Length < pair.MinLen && !pair.ShortAllow.Contains(swapped.Lower())) return null;
        if (ctx.Excluded(word, pair.Code) || !PlausibleEnglishCase(swapped)) return null;
        if (ctx.Speller.Knows(swapped, pair.Code)) return swapped;
        var cap = swapped.Capitalize();
        return ctx.Speller.Knows(cap, pair.Code) ? cap : null;
    }
}
