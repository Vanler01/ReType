import XCTest
@testable import RetypeCore

/// v0.7.4: with French on, typing "thai" in English offered "thaï".
final class AccentTests: XCTestCase {
    final class FakeSpeller: Speller {
        let accents: [String: String]
        init(_ accents: [String: String]) { self.accents = accents }
        func knows(_ word: String, _ lang: String) -> Bool { false }
        func accented(_ word: String, _ lang: String) -> String? { accents[word] }
    }

    private func engine(_ accents: [String: String]) -> Engine {
        Engine(decider: Decider(), context: PolicyContext(langs: ["fr", "de"], speller: FakeSpeller(accents)))
    }

    func testEnglishWordIsNeverAccented() {
        var e = engine(["thai": "thaï", "Thai": "Thaï", "THAI": "THAÏ", "facade": "façade"])
        for word in ["thai", "Thai", "THAI", "facade"] {
            XCTAssertTrue(e.maybeAccent(word, .init()).isEmpty, word)
        }
    }

    func testNonEnglishWordStillGetsItsAccents() {
        var e = engine(["etre": "être"])
        let effects = e.maybeAccent("etre", .init())
        XCTAssertEqual(effects.count, 1)
        if case .showOverlay(let s) = effects.first { XCTAssertEqual(s, "être") } else { XCTFail("no overlay") }
    }
}
