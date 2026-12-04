import XCTest
@testable import RetypeCore

/// Whole key sequences through the Engine, against what the Python callback
/// did with them (golden/typing.jsonl, produced through tools/typebench.py):
/// the text the document ends up with, every popup offered, and every
/// backspace/insert the daemon injected.
final class TypingGoldenTests: XCTestCase {
    /// typebench._SPECIAL / _OTHER_KEY.
    static let special: [String: Int] = [" ": 49, "\n": 36, "\t": 48, "\u{8}": 51, "\u{1b}": 53]
    static let otherKey = 8

    /// typebench.Document: plain text, backspace removes Python characters.
    struct Document {
        var scalars: [Unicode.Scalar] = []
        mutating func insert(_ text: String) { scalars.append(contentsOf: text.unicodeScalars) }
        mutating func backspace(_ n: Int) { scalars.removeLast(min(n, scalars.count)) }
        var text: String { var v = String.UnicodeScalarView(); v.append(contentsOf: scalars); return String(v) }
    }

    func testTypingMatchesPython() {
        let rows = GoldenTests.rows("typing.jsonl")
        XCTAssertGreaterThan(rows.count, 140, "golden/typing.jsonl missing")
        var failures: [String] = []
        for row in rows {
            let ctx = row["ctx"] as! [String: Any]
            let options = row["options"] as? [String: Any] ?? [:]
            let settings = row["settings"] as? [String: Any] ?? [:]
            let (decider, policy) = GoldenTests.setUp(ctx)
            var engine = Engine(decider: decider, context: policy, settings: .init(
                acceptKey: settings["accept_key"] as? String ?? "space",
                dismissBackspace: settings["dismiss_bs"] as? Bool ?? false))
            let secure = options["secure"] as? Bool ?? false
            let env = Engine.Environment(ownWindowFocused: options["panel_open"] as? Bool ?? false,
                                         inSecureContext: { secure })
            var doc = Document()
            var popups: [String] = []
            var ops: [[String]] = []

            func apply(_ effects: [Engine.Effect]) {
                for effect in effects {
                    switch effect {
                    case .backspaces(let n, _):
                        ops.append(["bs", String(n)]); doc.backspace(n)
                    case .text(let t):
                        ops.append(["text", t]); doc.insert(t)
                    case .showOverlay(let s):
                        // main._show_overlay's checks, then the overlay.
                        if engine.overlayIsCurrent(s) {
                            if secure { apply(engine.cancelPending()) } else { popups.append(s) }
                        }
                    case .checkAccent(let word):
                        apply(engine.maybeAccent(word, env))
                    default:
                        break
                    }
                }
            }

            let keys = row["keys"] as! String
            for key in keys.pyChars {
                let event = Engine.Event.keyDown(keycode: Self.special[key] ?? Self.otherKey,
                                                 chars: key, flags: [], synthetic: false)
                let (pass, effects) = engine.handle(event, env)
                apply(effects)   // typebench runs callAfter work inside the callback
                if pass {
                    if key == "\u{8}" { doc.backspace(1) } else if key != "\u{1b}" { doc.insert(key) }
                }
            }
            let wantOps = (row["ops"] as? [[Any]] ?? []).map { $0.map { "\($0)" } }
            let want = (row["text"] as! String, row["popups"] as? [String] ?? [], wantOps)
            if doc.text != want.0 || popups != want.1 || ops != want.2 {
                failures.append("keys=\(keys.debugDescription) ctx=\(ctx["source"] ?? "-") "
                    + "want=(\(want.0.debugDescription), \(want.1), \(want.2)) "
                    + "got=(\(doc.text.debugDescription), \(popups), \(ops))")
            }
        }
        XCTAssertEqual(failures.count, 0, "\(failures.count)/\(rows.count) differ:\n"
                       + failures.prefix(15).joined(separator: "\n"))
    }
}
