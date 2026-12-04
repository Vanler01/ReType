using System.Text.RegularExpressions;

namespace Retype.Core;

/// <summary>
/// PyThaiNLP's default word tokenizer (newmm: maximal matching constrained by
/// Thai Character Cluster boundaries), ported from pythainlp/tokenize/newmm.py
/// and tcc_p.py (pythainlp 5.3.4, Apache-2.0, © PyThaiNLP Project) — the same
/// port as swift/Sources/RetypeCore/Newmm.swift, checked on golden/phrase.jsonl.
/// </summary>
public static class Newmm
{
    static readonly string[] Rules =
    {
        "เc็ck", "เcctาะk", "เccีtยะk", "เccีtย(?=[เ-ไก-ฮ]|$)k", "เcc็ck", "เcิc์ck",
        "เcิtck", "เcีtยะ?k", "เcืtอะ?k", "เc[ิีุู]tย(?=[เ-ไก-ฮ]|$)k", "เctา?ะ?k",
        "cัtวะk", "c[ัื]tc[ุิะ]?k", "c[ิุู]์", "c[ะ-ู]tk", "cรรc์", "c็", "ct[ะาำ]?k",
        "ck", "แc็c", "แcc์", "แctะ", "แcc็c", "แccc์", "โctะ", "[เ-ไ]ct", "ก็", "อึ", "หึ",
    };

    /// <summary>tcc_p._PAT_TCC, anchored with \G so Match(text, p) is Python's match(text[p:]).</summary>
    static readonly Regex Tcc = new("\\G(?:" + string.Join("|", Rules.Select(r => r
        .Replace("k", "(cc?[dิ]?[์])?")
        .Replace("c", "[ก-ฮ]")
        .Replace("t", "[่-๋]?")
        .Replace("d", "ูุ"))) + ")", RegexOptions.CultureInvariant);

    static readonly Regex NonThai = new(
        "\\G(?:[-a-zA-Z]+|\\d+([,\\.]\\d+)*|[ \\t]+|\\r?\\n|[^\\u0E00-\\u0E7F \\t\\r\\n]+)",
        RegexOptions.CultureInvariant);

    static bool ThaiTwoChars(string text, int start, int length)
    {
        if (length > 2) return false;
        for (int i = start; i < start + length; i++)
            if (text[i] < 'ก' || text[i] > 'ฮ') return false;
        return true;
    }

    static int? Anchored(Regex regex, string text, int at)
    {
        var m = regex.Match(text, at);
        return m.Success && m.Index == at ? m.Length : null;
    }

    public static bool[] TccPositions(string text)
    {
        var valid = new bool[text.Length + 1];
        int p = 0;
        while (p < text.Length)
        {
            var n = Anchored(Tcc, text, p) is int m && m > 0 ? m : 1;
            p += n;
            valid[p] = true;
        }
        return valid;
    }

    /// <summary>Trie.prefixes: lengths of dictionary words starting at `start`, shortest first.</summary>
    static List<int> Prefixes(string text, int start, Lexicon lexicon)
    {
        var lengths = new List<int>();
        int limit = Math.Min(text.Length, start + lexicon.MaxThaiWordLen);
        for (int end = start + 1; end <= limit; end++)
            if (lexicon.ThaiWords.Contains(text[start..end])) lengths.Add(end - start);
        return lengths;
    }

    static List<int>? BfsFirstPath(Dictionary<int, List<int>> graph, int start, int goal)
    {
        var visited = new HashSet<int> { start };
        var queue = new List<(int, List<int>)> { (start, new List<int> { start }) };
        for (int head = 0; head < queue.Count; head++)
        {
            var (vertex, path) = queue[head];
            if (!graph.TryGetValue(vertex, out var nexts)) continue;
            foreach (var pos in nexts)
            {
                if (pos == goal) return new List<int>(path) { pos };
                if (visited.Add(pos)) queue.Add((pos, new List<int>(path) { pos }));
            }
        }
        return null;
    }

    const int MaxGraphSize = 50;

    /// <summary>newmm._onecut, collected, whitespace tokens dropped.</summary>
    public static List<string> Segment(string text, Lexicon lexicon)
    {
        var tokens = new List<string>();
        int n = text.Length;
        if (n == 0) return tokens;
        var valid = TccPositions(text);
        var graph = new Dictionary<int, List<int>>();
        int graphSize = 0, endPos = 0;
        var posList = new List<int> { 0 };

        while (posList.Count > 0 && posList.Min() < n)
        {
            int beginPos = posList.Min();
            posList.Remove(beginPos);
            foreach (var length in Prefixes(text, beginPos, lexicon))
            {
                int candidate = beginPos + length;
                if (!valid[candidate]) continue;
                if (!graph.TryGetValue(beginPos, out var list)) graph[beginPos] = list = new();
                list.Add(candidate);
                graphSize++;
                if (!posList.Contains(candidate)) posList.Add(candidate);
                if (graphSize > MaxGraphSize) break;
            }
            if (posList.Count == 1)
            {
                var path = BfsFirstPath(graph, endPos, posList[0]);
                graphSize = 0;
                graph.Clear();
                if (path is null)
                {
                    tokens.Add(text[endPos..posList[0]]);
                    endPos = posList[0];
                    continue;
                }
                foreach (var pos in path.Skip(1))
                {
                    tokens.Add(text[endPos..pos]);
                    endPos = pos;
                }
            }
            else if (posList.Count == 0)
            {
                if (Anchored(NonThai, text, beginPos) is int m && m > 0)
                {
                    endPos = beginPos + m;
                }
                else
                {
                    bool found = false;
                    for (int pos = beginPos + 1; pos < n; pos++)
                    {
                        if (!valid[pos]) continue;
                        bool word = Prefixes(text, pos, lexicon)
                            .Any(len => valid[pos + len] && !ThaiTwoChars(text, pos, len));
                        if (word || Anchored(NonThai, text, pos) is > 0)
                        {
                            endPos = pos; found = true; break;
                        }
                    }
                    if (!found) endPos = n;
                }
                graphSize = 0;
                graph.Clear();
                tokens.Add(text[beginPos..endPos]);
                posList.Add(endPos);
            }
        }
        return tokens.Where(t => t.Trim().Length > 0).ToList();
    }
}
