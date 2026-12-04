using System.Runtime.CompilerServices;
using System.Text.Json;
using Retype.Core;
using Xunit;

namespace Retype.Core.Tests;

/// <summary>
/// The C# port against the Python specification: every row in ../../golden
/// must come out the same, exactly as the Swift port is held to them.
/// </summary>
public class GoldenTests
{
    static string GoldenDir([CallerFilePath] string here = "") =>
        Path.GetFullPath(Path.Combine(Path.GetDirectoryName(here)!, "..", "..", "golden"));

    public static IEnumerable<JsonElement> Rows(string name) =>
        File.ReadAllLines(Path.Combine(GoldenDir(), name))
            .Where(l => l.Length > 0).Select(l => JsonDocument.Parse(l).RootElement.Clone());

    public static readonly RecordedSpeller Speller =
        new(File.ReadAllText(Path.Combine(GoldenDir(), "spell.jsonl")));

    static readonly Dictionary<string, HashSet<string>> Excluded = new()
    {
        ["en"] = new() { "vs" }, ["thai"] = new() { "ฟหก" }, ["de"] = new() { "yeit" },
        ["fr"] = new() { "qvec" }, ["it"] = new(),
    };

    static List<string> Strings(JsonElement e) =>
        e.ValueKind == JsonValueKind.Array ? e.EnumerateArray().Select(x => x.GetString()!).ToList() : new();

    public static (Decider, PolicyContext) SetUp(JsonElement ctx)
    {
        var decider = new Decider();
        decider.LastForeignSource = ctx.GetProperty("last_foreign").ValueKind == JsonValueKind.String
            ? ctx.GetProperty("last_foreign").GetString() : null;
        var source = ctx.GetProperty("source").ValueKind == JsonValueKind.String
            ? ctx.GetProperty("source").GetString() : null;
        decider.Recompute(source, Strings(ctx.GetProperty("pairs_on")));
        var policy = new PolicyContext(Speller)
        {
            Langs = Strings(ctx.GetProperty("langs")),
            Personal = PersonalIndex.FromWords(Strings(ctx.GetProperty("personal")), Lexicon.Shared),
            Exclusions = ctx.GetProperty("excluded").GetBoolean() ? Excluded : new(),
        };
        return (decider, policy);
    }

    [Fact]
    public void DecideMatchesPython()
    {
        var failures = new List<string>();
        var cache = new Dictionary<string, (Decider, PolicyContext)>();
        int count = 0;
        foreach (var row in Rows("decide.jsonl"))
        {
            count++;
            var ctx = row.GetProperty("ctx");
            var key = ctx.GetRawText();
            if (!cache.TryGetValue(key, out var setup)) cache[key] = setup = SetUp(ctx);
            var (decider, policy) = setup;
            var run = row.GetProperty("run").GetString()!;
            var d = decider.Decide(run, row.GetProperty("switch_idx").GetInt32(),
                                   row.GetProperty("mode").GetString()!, policy);
            var got = d is null ? null : new[] { d.Suggestion, d.Word, d.RecordMode };
            var outEl = row.GetProperty("out");
            var want = outEl.ValueKind == JsonValueKind.Array ? Strings(outEl).ToArray() : null;
            if (!(got is null && want is null) && (got is null || want is null || !got.SequenceEqual(want)))
                failures.Add($"{ctx.GetProperty("source")} run={run} want=[{string.Join(",", want ?? Array.Empty<string>())}] got=[{string.Join(",", got ?? Array.Empty<string>())}]");
        }
        Assert.True(count > 20000, "golden/decide.jsonl missing");
        Assert.True(failures.Count == 0, $"{failures.Count}/{count} differ:\n" + string.Join("\n", failures.Take(25)));
        Assert.True(Speller.Unrecorded.Count == 0, "asked what Python never asked: " + string.Join(", ", Speller.Unrecorded.Take(10)));
    }

    [Fact]
    public void PhraseMatchesPython()
    {
        var policies = new Policies();
        var failures = new List<string>();
        foreach (var row in Rows("phrase.jsonl"))
        {
            var thai = row.GetProperty("thai").GetString()!;
            var want = row.GetProperty("out").ValueKind == JsonValueKind.String ? row.GetProperty("out").GetString() : null;
            var got = policies.ValidThaiPhrase(thai);
            if (got != want)
                failures.Add($"{thai} want={want} got={got} pieces={string.Join("|", Newmm.Segment(thai, Lexicon.Shared))}");
        }
        Assert.True(failures.Count == 0, $"{failures.Count} differ:\n" + string.Join("\n", failures.Take(20)));
    }

    [Fact]
    public void TypingMatchesPython()
    {
        var special = new Dictionary<char, int> { [' '] = 49, ['\n'] = 36, ['\t'] = 48, ['\b'] = 51, ['\u001b'] = 53 };
        var failures = new List<string>();
        foreach (var row in Rows("typing.jsonl"))
        {
            var ctx = row.GetProperty("ctx");
            var (decider, policy) = SetUp(ctx);
            var settings = row.GetProperty("settings");
            var options = row.GetProperty("options");
            bool secure = options.TryGetProperty("secure", out var s) && s.GetBoolean();
            bool panel = options.TryGetProperty("panel_open", out var p) && p.GetBoolean();
            var engine = new Engine(decider, policy, new Engine.Settings(
                settings.GetProperty("accept_key").GetString()!, settings.GetProperty("dismiss_bs").GetBoolean()));
            var env = new Engine.Environment(false, panel, () => secure);
            var doc = new System.Text.StringBuilder();
            var popups = new List<string>();
            var ops = new List<string>();

            void Apply(List<Engine.Effect> effects)
            {
                foreach (var fx in effects)
                {
                    switch (fx)
                    {
                        case Engine.Backspaces b:
                            ops.Add($"bs:{b.Count}");
                            doc.Length = Math.Max(0, doc.Length - b.Count);
                            break;
                        case Engine.Text t:
                            ops.Add($"text:{t.Value}");
                            doc.Append(t.Value);
                            break;
                        case Engine.ShowOverlay o when engine.OverlayIsCurrent(o.Suggestion):
                            if (secure) Apply(engine.CancelPending()); else popups.Add(o.Suggestion);
                            break;
                        case Engine.CheckAccent a:
                            Apply(engine.MaybeAccent(a.Word, env));
                            break;
                    }
                }
            }

            var keys = row.GetProperty("keys").GetString()!;
            foreach (var k in keys)
            {
                var ev = new Engine.KeyDown(special.TryGetValue(k, out var code) ? code : 8, k.ToString(),
                                            Engine.Mods.None, false);
                var (pass, effects) = engine.Handle(ev, env);
                Apply(effects);
                if (!pass) continue;
                if (k == '\b') doc.Length = Math.Max(0, doc.Length - 1);
                else if (k != '\u001b') doc.Append(k);
            }
            var wantOps = row.GetProperty("ops").EnumerateArray()
                .Select(op => op[0].GetString() == "bs" ? $"bs:{op[1].GetInt32()}" : $"text:{op[1].GetString()}").ToList();
            var wantPopups = Strings(row.GetProperty("popups"));
            var wantText = row.GetProperty("text").GetString();
            if (doc.ToString() != wantText || !popups.SequenceEqual(wantPopups) || !ops.SequenceEqual(wantOps))
                failures.Add($"keys={keys} want=({wantText}|{string.Join(",", wantPopups)}|{string.Join(",", wantOps)}) got=({doc}|{string.Join(",", popups)}|{string.Join(",", ops)})");
        }
        Assert.True(failures.Count == 0, $"{failures.Count} differ:\n" + string.Join("\n", failures.Take(15)));
    }
}
