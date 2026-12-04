using System.Text.Json;
using System.Text.Json.Nodes;
using Retype.Core;

namespace Retype.Windows;

/// <summary>updater.py's network part: the Wiktionary slang list, at most once
/// per 24 h. The only network access in the app; nothing typed is sent.</summary>
static class Updater
{
    static readonly string[] Categories =
        { "English_internet_slang", "English_text_messaging_abbreviations", "English_internet_abbreviations" };

    public static void RunIfDue(string dataDir, Action onDone)
    {
        var metaPath = Path.Combine(dataDir, "meta.json");
        var meta = JsonStore.Read(metaPath);
        double last = meta["last_update"]?.GetValue<double>() ?? 0;
        if (DateTimeOffset.UtcNow.ToUnixTimeSeconds() - last < 86_400) return;
        Task.Run(async () =>
        {
          try
          {
            Log.Info("updater: refreshing EN internet-slang list");
            var words = new SortedSet<string>(StringComparer.Ordinal);
            using var http = new HttpClient { Timeout = TimeSpan.FromSeconds(8) };
            http.DefaultRequestHeaders.UserAgent.ParseAdd("Retype/1.0");
            foreach (var cat in Categories)
            {
                var baseUrl = "https://en.wiktionary.org/w/api.php?action=query&list=categorymembers"
                              + $"&cmtitle=Category:{cat}&cmlimit=500&format=json";
                var url = baseUrl;
                while (true)
                {
                    JsonNode? json;
                    try { json = JsonNode.Parse(await http.GetStringAsync(url)); }
                    catch (Exception e) when (e is HttpRequestException or TaskCanceledException or JsonException) { break; }
                    foreach (var m in json?["query"]?["categorymembers"] as JsonArray ?? new JsonArray())
                    {
                        if (m?["ns"]?.GetValue<int>() != 0) continue;
                        var t = (m["title"]?.GetValue<string>() ?? "").ToLowerInvariant().Trim();
                        var bare = t.Replace("-", "").Replace("'", "").Replace(".", "");
                        if (t.Length is >= 1 and <= 12 && bare.IsAlphaPy()) words.Add(t);
                    }
                    var cont = json?["continue"]?["cmcontinue"]?.GetValue<string>();
                    if (cont is null) break;
                    url = baseUrl + "&cmcontinue=" + Uri.EscapeDataString(cont);
                }
            }
            if (words.Count > 0)
            {
                File.WriteAllText(Path.Combine(dataDir, "en_internet.txt"), string.Join("\n", words));
                meta["en_slang_count"] = words.Count;
            }
            meta["last_update"] = (double)DateTimeOffset.UtcNow.ToUnixTimeSeconds();
            JsonStore.Write(metaPath, meta);
            if (words.Count == 0) Log.Warning("updater: EN internet fetch failed — kept the previous list");
            else { Log.Info($"updater: done — EN internet: {words.Count} words"); onDone(); }
          }
          catch (Exception e)
          {
              // A background task's exception is otherwise lost silently.
              Log.Warning($"updater: failed ({e.GetType().Name}) — kept the previous list");
          }
        });
    }
}
