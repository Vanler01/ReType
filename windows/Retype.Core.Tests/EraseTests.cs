using Retype.Core;
using Xunit;

namespace Retype.Core.Tests;

/// <summary>v0.7.3: Zed deletes a grapheme cluster per Backspace (golden/erase.jsonl).</summary>
public class EraseTests
{
    [Fact]
    public void EveryGoldenRow()
    {
        int count = 0;
        foreach (var row in GoldenTests.Rows("erase.jsonl"))
        {
            var text = row.GetProperty("text").GetString()!;
            Assert.Equal(row.GetProperty("codepoints").GetInt32(), text.EnumerateRunes().Count());
            Assert.Equal(row.GetProperty("clusters").GetInt32(), Erase.ClusterCount(text));
            count++;
        }
        Assert.True(count > 2500, "golden/erase.jsonl missing");
    }

    [Fact]
    public void MeasuredInZed()
    {
        Assert.Equal(3, Erase.Presses("ยัะ้นื", 6, cluster: true));
        Assert.Equal(6, Erase.Presses("ยัะ้นื", 6, cluster: false));
        Assert.Equal(5, Erase.Presses("ดนสกำพ", 6, cluster: true));
        Assert.Equal(4, Erase.Presses("abc", 4, cluster: true));
    }
}
