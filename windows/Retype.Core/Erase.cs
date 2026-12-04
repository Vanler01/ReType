using System.Globalization;
using System.Text;

namespace Retype.Core;

/// <summary>erase.py: how many Backspace presses erase text in the app in front (v0.7.3).
/// Most apps remove one code point per press; Zed removes a whole grapheme cluster, so
/// the 6 presses sent for "ยัะ้นื" (3 clusters) ate the 3 characters before the word.
/// The engine speaks in code points; the host turns that into presses here.</summary>
public static class Erase
{
    /// <summary>erase.CLUSTER_APPS, by Windows process name.</summary>
    public static readonly HashSet<string> ClusterProcesses =
        new(StringComparer.OrdinalIgnoreCase) { "Zed", "zed-preview" };

    /// <summary>erase._extends: belongs to the cluster before it.</summary>
    static bool Extends(Rune r)
    {
        int v = r.Value;
        if (v is 0x0E33 or 0x0EB3 or 0x200D || (v >= 0xFE00 && v <= 0xFE0F)) return true;
        var cat = Rune.GetUnicodeCategory(r);
        return cat is UnicodeCategory.NonSpacingMark or UnicodeCategory.EnclosingMark
                   or UnicodeCategory.SpacingCombiningMark;
    }

    /// <summary>erase.cluster_count, counted in code points the Python way.</summary>
    public static int ClusterCount(string text)
    {
        int count = 0, i = 0;
        foreach (var r in text.EnumerateRunes())
        {
            if (i == 0 || !Extends(r)) count++;
            i++;
        }
        return count;
    }

    /// <summary>erase.presses + main._erase_presses: n code points of erased, or n when
    /// the text does not match.</summary>
    public static int Presses(string erased, int n, bool cluster)
    {
        if (erased.EnumerateRunes().Count() != n) return n;
        return cluster ? ClusterCount(erased) : n;
    }
}
