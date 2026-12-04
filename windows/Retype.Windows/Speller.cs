using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;
using Retype.Core;

namespace Retype.Windows;

/// <summary>
/// lexicon.SpellChecker over the Windows Spelling Checking API (Windows 8+),
/// with the same rules: punctuation never reaches the service, ALL-CAPS is
/// asked capitalised, answers are memoised (bounded), and an accent comes back
/// only for the same letters. A language without an installed dictionary
/// answers "not a word" — as a missing language does on macOS.
/// </summary>
sealed class WindowsSpeller : ISpeller
{
    const int MaxCached = 4000, MaxGuesses = 5;
    readonly Dictionary<(string, string), bool> known = new();
    readonly Dictionary<string, ISpellChecker?> checkers = new();
    ISpellCheckerFactory? factory;

    static readonly Dictionary<string, string> Tags = new()
    {
        ["fr"] = "fr-FR", ["de"] = "de-DE", ["it"] = "it-IT", ["es"] = "es-ES", ["pt"] = "pt-PT",
    };

    ISpellChecker? Checker(string lang)
    {
        if (checkers.TryGetValue(lang, out var c)) return c;
        try
        {
            factory ??= (ISpellCheckerFactory)new SpellCheckerFactoryClass();
            var tag = Tags.GetValueOrDefault(lang, lang);
            factory.IsSupported(tag, out int ok);
            c = ok != 0 ? factory.CreateSpellChecker(tag) : null;
        }
        catch (COMException) { c = null; }
        catch (InvalidCastException) { c = null; }
        return checkers[lang] = c;
    }

    public bool Knows(string word, string lang)
    {
        if (!SpellRules.IsSpellable(word)) return false;
        var query = SpellRules.QueryForm(word);
        if (known.TryGetValue((query, lang), out var cached)) return cached;
        bool answer = false;
        var checker = Checker(lang);
        if (checker is not null)
        {
            try
            {
                var errors = checker.Check(query);
                answer = errors.Next(out var error) != 0;   // S_FALSE: nothing misspelled
                if (error != IntPtr.Zero) Marshal.Release(error);
            }
            catch (COMException) { answer = false; }
        }
        if (known.Count >= MaxCached) known.Clear();
        known[(query, lang)] = answer;
        return answer;
    }

    public string? Accented(string word, string lang)
    {
        if (!SpellRules.IsSpellable(word) || Knows(word, lang)) return null;
        var checker = Checker(lang);
        if (checker is null) return null;
        bool shouted = word.Length > 1 && word.IsUpperPy();
        var query = shouted ? word.Capitalize() : word;
        var guesses = new List<string>();
        try
        {
            var e = checker.Suggest(query);
            var one = new string[1];
            while (guesses.Count < MaxGuesses && e.Next(1, one, IntPtr.Zero) == 0) guesses.Add(one[0]);
        }
        catch (COMException) { return null; }
        var matches = guesses.Where(g => Unaccented(g).Lower() == query.Lower() && g.Lower() != query.Lower()).ToList();
        if (matches.Count == 0) return null;
        var best = matches.FirstOrDefault(g => g.IsLowerPy() == query.IsLowerPy()) ?? matches[0];
        return shouted ? best.Upper() : best;
    }

    public void Forget() => known.Clear();

    /// <summary>Load the checkers for `langs` now, off the keyboard hook.</summary>
    public void Prepare(IEnumerable<string> langs)
    {
        foreach (var lang in langs) Checker(lang);
    }

    static string Unaccented(string w) => string.Concat(w.Normalize(NormalizationForm.FormD)
        .Where(c => System.Globalization.CharUnicodeInfo.GetUnicodeCategory(c)
                    != System.Globalization.UnicodeCategory.NonSpacingMark));

    // ── spellcheck.h ─────────────────────────────────────────────────────────
    [ComImport, Guid("7AB36653-1796-484B-BDFA-E74F1DB7C1DC")]
    class SpellCheckerFactoryClass { }

    [ComImport, Guid("8E018A9D-2415-4677-BF08-794EA61F94BB"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ISpellCheckerFactory
    {
        IEnumString SupportedLanguages { get; }
        void IsSupported([MarshalAs(UnmanagedType.LPWStr)] string languageTag, out int supported);
        ISpellChecker CreateSpellChecker([MarshalAs(UnmanagedType.LPWStr)] string languageTag);
    }

    [ComImport, Guid("B6FD0B71-E2BC-4653-8D05-F197E412770B"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ISpellChecker
    {
        string LanguageTag { [return: MarshalAs(UnmanagedType.LPWStr)] get; }
        IEnumSpellingError Check([MarshalAs(UnmanagedType.LPWStr)] string text);
        IEnumString Suggest([MarshalAs(UnmanagedType.LPWStr)] string word);
    }

    [ComImport, Guid("803E3BD4-2828-4410-8290-418D1D73C762"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IEnumSpellingError
    {
        [PreserveSig] int Next(out IntPtr error);   // S_OK = 0: one more error; S_FALSE = 1: done
    }
}
