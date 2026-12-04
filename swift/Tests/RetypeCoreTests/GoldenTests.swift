import XCTest
@testable import RetypeCore

/// The port against the specification: every row the Python daemon exported
/// (tools/export_golden.py) must come out the same here.
final class GoldenTests: XCTestCase {
    static let golden = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("golden")

    static func rows(_ name: String) -> [[String: Any]] {
        let url = golden.appendingPathComponent(name)
        guard let text = try? String(contentsOf: url, encoding: .utf8) else { return [] }
        return text.split(separator: "\n").compactMap {
            try? JSONSerialization.jsonObject(with: Data($0.utf8)) as? [String: Any]
        }
    }

    static let speller: RecordedSpeller = {
        let url = golden.appendingPathComponent("spell.jsonl")
        return RecordedSpeller(jsonl: (try? String(contentsOf: url, encoding: .utf8)) ?? "")
    }()

    /// export_golden.EXCLUDED.
    static let excluded: [String: Set<String>] = [
        "en": ["vs"], "thai": ["ฟหก"], "de": ["yeit"], "fr": ["qvec"], "it": [],
    ]

    /// The golden context → a Decider and PolicyContext in the same state.
    static func setUp(_ ctx: [String: Any]) -> (Decider, PolicyContext) {
        var decider = Decider()
        decider.setLastForeignSource(ctx["last_foreign"] as? String)
        decider.recompute(source: ctx["source"] as? String,
                          enabledPairs: ctx["pairs_on"] as? [String] ?? [])
        let personalWords = ctx["personal"] as? [String] ?? []
        let policy = PolicyContext(
            langs: ctx["langs"] as? [String] ?? [],
            personal: PersonalIndex(words: personalWords, lexicon: .shared),
            exclusions: (ctx["excluded"] as? Bool ?? false) ? excluded : [:],
            speller: speller)
        return (decider, policy)
    }

    func testDecideMatchesPython() {
        let rows = Self.rows("decide.jsonl")
        XCTAssertGreaterThan(rows.count, 20000, "golden/decide.jsonl missing")
        var failures: [String] = []
        var cache: [String: (Decider, PolicyContext)] = [:]
        for row in rows {
            let ctx = row["ctx"] as! [String: Any]
            let key = String(describing: ctx.sorted { $0.key < $1.key })
            if cache[key] == nil { cache[key] = Self.setUp(ctx) }
            let (decider, policy) = cache[key]!
            let run = row["run"] as! String
            let decision = decider.decide(run, switchIndex: row["switch_idx"] as! Int,
                                          mode: row["mode"] as! String, policy)
            let got = decision.map { [$0.suggestion, $0.word, $0.recordMode] }
            let want = row["out"] as? [String]
            if got != want {
                failures.append("\(ctx["source"] ?? "-") \(ctx["pairs_on"] ?? []) " +
                                "\(ctx["langs"] ?? []) run=\(run) " +
                                "want=\(want ?? []) got=\(got ?? [])")
            }
        }
        XCTAssertEqual(failures.count, 0,
                       "\(failures.count)/\(rows.count) differ:\n"
                       + failures.prefix(25).joined(separator: "\n"))
        XCTAssertEqual(Self.speller.unrecorded.count, 0,
                       "asked what Python never asked: \(Self.speller.unrecorded.prefix(10))")
    }

    func testPhraseMatchesPython() {
        let rows = Self.rows("phrase.jsonl")
        XCTAssertGreaterThan(rows.count, 4000)
        let policies = Policies()
        var failures: [String] = []
        for row in rows {
            let thai = row["thai"] as! String
            let got = policies.validThaiPhrase(thai)
            let want = row["out"] as? String
            if got != want {
                failures.append("\(thai) want=\(want ?? "nil") got=\(got ?? "nil") "
                                + "pieces=\(Newmm.segment(thai, lexicon: .shared))")
            }
        }
        XCTAssertEqual(failures.count, 0,
                       "\(failures.count)/\(rows.count) differ:\n"
                       + failures.prefix(20).joined(separator: "\n"))
    }
}
