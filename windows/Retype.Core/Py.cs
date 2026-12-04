using System.Globalization;
using System.Text;

namespace Retype.Core;

/// <summary>
/// Python's string semantics, which the specification is written in. A C#
/// string is UTF-16 and every character Retype buffers — Thai, Latin, the
/// accented letters of the Latin layouts — is in the Basic Multilingual Plane,
/// so one <c>char</c> is one Python character and <c>Length</c> is <c>len()</c>.
/// (Swift needed scalars here; C# does not.)
/// </summary>
public static class Py
{
    public static string Lower(this string s) => s.ToLowerInvariant();
    public static string Upper(this string s) => s.ToUpperInvariant();

    /// <summary>str.capitalize(): first character upper (title), the rest lower.</summary>
    public static string Capitalize(this string s) =>
        s.Length == 0 ? s : char.ToUpperInvariant(s[0]) + s[1..].ToLowerInvariant();

    static bool IsCased(char c) => char.IsUpper(c) || char.IsLower(c)
        || CharUnicodeInfo.GetUnicodeCategory(c) == UnicodeCategory.TitlecaseLetter;

    /// <summary>str.islower(): at least one cased character, all of them lower.</summary>
    public static bool IsLowerPy(this string s)
    {
        bool cased = false;
        foreach (var c in s)
        {
            if (!IsCased(c)) continue;
            if (!char.IsLower(c)) return false;
            cased = true;
        }
        return cased;
    }

    /// <summary>str.isupper().</summary>
    public static bool IsUpperPy(this string s)
    {
        bool cased = false;
        foreach (var c in s)
        {
            if (!IsCased(c)) continue;
            if (!char.IsUpper(c)) return false;
            cased = true;
        }
        return cased;
    }

    /// <summary>c.isalpha(): categories L* only — Thai vowel marks (Mn) are not letters.</summary>
    public static bool IsAlphaPy(this char c) => char.IsLetter(c);

    public static bool IsAlphaPy(this string s) => s.Length > 0 && s.All(char.IsLetter);

    public static bool IsAsciiPy(this string s) => s.All(c => c < 128);

    /// <summary>mixed.is_thai: the Thai block.</summary>
    public static bool IsThai(this char c) => c >= '฀' && c <= '๿';

    /// <summary>Python-style list(s): one string per character.</summary>
    public static IEnumerable<string> Chars(this string s) => s.Select(c => c.ToString());

    public static string MapChars(this string s, IReadOnlyDictionary<string, string> table)
    {
        var sb = new StringBuilder(s.Length);
        foreach (var c in s)
        {
            var key = c.ToString();
            sb.Append(table.TryGetValue(key, out var v) ? v : key);
        }
        return sb.ToString();
    }

    /// <summary>sorted(): stable, as Python's (List.Sort is not).</summary>
    public static List<T> StableSorted<T>(IEnumerable<T> items, Comparison<T> compare) =>
        items.Select((item, i) => (item, i))
             .OrderBy(x => x, Comparer<(T item, int i)>.Create((a, b) =>
             {
                 int c = compare(a.item, b.item);
                 return c != 0 ? c : a.i.CompareTo(b.i);
             }))
             .Select(x => x.item).ToList();
}
