import Foundation
import RetypeCore
import RetypeMac

// tools/bench_fp.py, natively: the same inputs (exported to golden/bench.json,
// since they come from Python's own RNG), the same arithmetic, against the
// live NSSpellChecker — and Python's numbers beside each one.
//
//     swift run -c release retype-bench [path/to/golden]

if CommandLine.arguments.contains("--warmup") {
    let fresh = LiveSpeller()
    let langs = ["en", "fr", "de", "it"]
    for (lang, ms) in zip(langs, fresh.warmUp(langs: langs)) {
        print("warmup \(lang) \(String(format: "%.2f", ms))")
    }
    let start = DispatchTime.now().uptimeNanoseconds
    _ = fresh.knows("bonjour", "fr")
    let ms = Double(DispatchTime.now().uptimeNanoseconds - start) / 1_000_000
    print("first knows fr after warmup \(String(format: "%.2f", ms))")
    exit(0)
}

let goldenDir = CommandLine.arguments.dropFirst().first.map { URL(fileURLWithPath: $0) }
    ?? URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("golden")
guard let data = try? Data(contentsOf: goldenDir.appendingPathComponent("bench.json")),
      let bench = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
    print("retype-bench: golden/bench.json missing — run python3 tools/export_golden.py")
    exit(2)
}
let python = bench["python"] as! [String: Any]
let lexicon = Lexicon.shared
let tables = lexicon.tables
let policies = Policies()
let speller = LiveSpeller()

func context(_ langs: [String] = []) -> PolicyContext {
    PolicyContext(langs: langs, speller: speller)
}

func enTh(_ word: String, _ mode: String, _ ctx: PolicyContext,
          layout: Layout? = nil) -> String? {
    var decider = Decider()
    if let layout { decider.recompute(source: layout.source, enabledPairs: []) }
    return decider.enThSuggestion(word, mode: mode, ctx)
}

// ── en-th ────────────────────────────────────────────────────────────────────
let recallRows = bench["recall_th"] as! [[Any]]
let totalWeight = Double(bench["recall_th_total_weight"] as! Int)

func recallThai(_ ctx: PolicyContext, typed: (String) -> String = { $0 },
                layout: Layout? = nil) -> Double {
    var hit = 0.0
    for row in recallRows {
        let keys = row[0] as! String, word = row[1] as! String, weight = row[2] as! Int
        if enTh(typed(keys), "en", ctx, layout: layout) == word { hit += Double(weight) }
    }
    return hit / totalWeight
}

func falsePositives(_ tokens: [String], _ ctx: PolicyContext) -> Double {
    var offered = 0, counted = 0
    for token in tokens where token.pyChars.allSatisfy({ tables.enToThaiKeys.contains($0) }) {
        counted += 1
        if enTh(token, "en", ctx) != nil { offered += 1 }
    }
    return counted == 0 ? 0 : 1000 * Double(offered) / Double(counted)
}

let english = bench["english_sample"] as! [String]
let foreign = bench["foreign_words"] as! [String: [String]]
let allLangs = foreign.keys.sorted { a, b in   // bench_fp's FOREIGN_WORDS order
    ["fr", "de", "it"].firstIndex(of: a)! < ["fr", "de", "it"].firstIndex(of: b)!
}

var rows: [(String, Double, Double, Bool)] = []   // name, swift, python, higherIsBetter
func report(_ name: String, _ swift: Double, _ py: Any?, higher: Bool) {
    rows.append((name, swift, (py as? Double) ?? Double(py as? Int ?? 0), higher))
}

report("recall_th", recallThai(context()), python["recall_th"], higher: true)
report("recall_th_langs", recallThai(context(allLangs)), python["recall_th_langs"], higher: true)
var enHit = 0, enTotal = 0
for word in english {
    let thai = word.pyChars.compactMap { tables.kedmaneeFullPublic[$0] }.joined()
    guard thai.pyCount == word.pyCount else { continue }
    enTotal += 1
    if enTh(thai, "thai", context()) == word { enHit += 1 }
}
report("recall_en", Double(enHit) / Double(enTotal), python["recall_en"], higher: true)
report("fp_short", falsePositives(bench["short_pairs"] as! [String], context()),
       python["fp_short"], higher: false)
report("fp_tokens", falsePositives(bench["everyday_tokens"] as! [String], context()),
       python["fp_tokens"], higher: false)
report("fp_foreign", falsePositives(allLangs.flatMap { foreign[$0]! }, context(allLangs)),
       python["fp_foreign"], higher: false)
let byLayout = python["recall_th_by_layout"] as! [String: Double]
for pair in tables.latinPairs {
    for layout in pair.layouts {
        let image = tables.fullImages[layout.name] ?? [:]
        let value = recallThai(context(), typed: { keys in
            keys.pyChars.map { image[$0] ?? $0 }.joined()
        }, layout: layout)
        report("recall_th[\(layout.name)]", value, byLayout[layout.name], higher: true)
    }
}

// ── Latin pairs ──────────────────────────────────────────────────────────────
let US = "com.apple.keylayout.US"
let specs = bench["latin_specs"] as! [String: [String: [String]]]
let pyLatin = python["latin"] as! [String: [String: Any]]
let randomRuns = bench["random_runs"] as! [String]
for pair in tables.latinPairs {
    let spec = specs[pair.id]!, py = pyLatin[pair.id]!
    let ctx = context()
    for layout in pair.layouts {
        var hit = 0, total = 0
        for word in spec["recall_words"]! {
            let typed = word.pyChars.map { layout.toUSPublic[$0] ?? $0 }.joined()
            if typed == word { continue }
            total += 1
            if policies.latin(pair, typed, activeSource: US, preferredSource: layout.source,
                              ctx) == word { hit += 1 }
        }
        report("recall_\(pair.code)[\(layout.name)]", total == 0 ? 1 : Double(hit) / Double(total),
               (py["recall"] as! [String: Double])[layout.name], higher: true)
        hit = 0; total = 0
        for word in english where (2...12).contains(word.pyCount) {
            let typed = word.pyChars.map { layout.toForeignPublic[$0] ?? $0 }.joined()
            if typed == word { continue }
            total += 1
            if policies.latin(pair, typed, activeSource: layout.source, preferredSource: nil,
                              ctx) == word { hit += 1 }
        }
        report("recall_en_\(pair.code)[\(layout.name)]",
               total == 0 ? 1 : Double(hit) / Double(total),
               (py["recall_en"] as! [String: Double])[layout.name], higher: true)
    }
    var offered = 0, checks = 0
    for word in spec["homographs"]! {
        for source in [US] + pair.layouts.map(\.source) {
            checks += 1
            if policies.latin(pair, word, activeSource: source, preferredSource: nil, ctx) != nil {
                offered += 1
            }
        }
    }
    report("fp_\(pair.code)_collision", 1000 * Double(offered) / Double(checks),
           py["fp_collision"], higher: false)
    func usActive(_ tokens: [String]) -> Double {
        var offered = 0, counted = 0
        for token in tokens {
            for layout in pair.layouts {
                counted += 1
                if policies.latin(pair, token, activeSource: US, preferredSource: layout.source,
                                  ctx) != nil { offered += 1 }
            }
        }
        return counted == 0 ? 0 : 1000 * Double(offered) / Double(counted)
    }
    report("fp_\(pair.code)_names", usActive(spec["fp_names"]!), py["fp_names"], higher: false)
    report("fp_\(pair.code)_punct", usActive(spec["fp_punct"]!), py["fp_punct"], higher: false)
    report("fp_\(pair.code)_random", usActive(randomRuns), py["fp_random"], higher: false)
}

// ── Report ───────────────────────────────────────────────────────────────────
var differ = 0
func col(_ s: String, _ w: Int) -> String { s.padding(toLength: w, withPad: " ", startingAt: 0) }
print(col("metric", 28) + col("swift", 11) + "python")
for (name, swift, py, higher) in rows {
    let isRate = !name.hasPrefix("fp_")
    let show = { (v: Double) in isRate ? String(format: "%.2f%%", 100 * v) : String(format: "%.2f", v) }
    let same = abs(swift - py) < 1e-9
    if !same { differ += 1 }
    let mark = same ? "" : (((swift > py) == higher) ? "  better" : "  WORSE")
    print(col(name, 28) + col(show(swift), 11) + show(py) + mark)
}
print(differ == 0 ? "\nidentical to Python on every metric"
      : "\n\(differ) metric(s) differ — with the live spell checker, macOS's answers can vary")
exit(differ == 0 ? 0 : 1)
