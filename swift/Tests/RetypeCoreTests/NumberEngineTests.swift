import XCTest
@testable import RetypeCore

/// 0.8.0: the number typed just before Ctrl+Opt+N, and which languages read it.
final class NumberEngineTests: XCTestCase {
    private func engine() -> Engine {
        Engine(decider: Decider(), context: PolicyContext(langs: [], speller: AccentTests.FakeSpeller([:])))
    }

    /// Types `text` key by key (\u{8} = Backspace), then presses Ctrl+Opt+N.
    private func typedThenN(_ text: String, _ e: inout Engine,
                            env: Engine.Environment = .init()) -> (Bool, [Engine.Effect]) {
        for ch in text {
            let code = ch == "\u{8}" ? Engine.kcBackspace : (ch == " " ? Engine.kcSpace : 8)
            _ = e.handle(.keyDown(keycode: code, chars: String(ch), flags: [], synthetic: false), env)
        }
        return e.handle(.keyDown(keycode: Engine.kcN, chars: "n", flags: [.control, .option],
                                 synthetic: false), env)
    }

    private func typed(_ effects: [Engine.Effect]) -> String? {
        for case .openNumbers(let t) in effects { return t }
        return nil
    }

    func testCtrlOptNOpensWithTheDigitsJustTyped() {
        var e = engine()
        let (pass, effects) = typedThenN("abc 1,234.50", &e)
        XCTAssertFalse(pass, "the shortcut must not reach the app")
        XCTAssertEqual(typed(effects), "1,234.50")
    }

    func testThaiDigitsMinusAndBackspace() {
        var e = engine()
        XCTAssertEqual(typed(typedThenN("-๙๒๐", &e).1), "-๙๒๐")
        var e2 = engine()
        XCTAssertEqual(typed(typedThenN("9200\u{8}", &e2).1), "920")
        var e3 = engine()
        XCTAssertEqual(typed(typedThenN("5-3", &e3).1), "3", "a dash after digits is no minus")
        var e4 = engine()
        XCTAssertEqual(typed(typedThenN("x -7", &e4).1), "-7")
    }

    func testDigitsClearOnLettersSpaceClickAndShortcuts() {
        var e = engine()
        XCTAssertEqual(typed(typedThenN("12a", &e).1), "")
        var e2 = engine()
        XCTAssertEqual(typed(typedThenN("12 ", &e2).1), "")
        var e3 = engine()
        _ = typedThenN("12", &e3)
        _ = e3.handle(.mouseDown, .init())
        XCTAssertEqual(typed(typedThenN("", &e3).1), "")
        var e4 = engine()
        _ = typedThenN("12", &e4)
        _ = e4.handle(.keyDown(keycode: 9, chars: "v", flags: [.command], synthetic: false), .init())
        XCTAssertEqual(typed(typedThenN("", &e4).1), "")
    }

    func testNothingIsKeptInAPasswordField() {
        var e = engine()
        let env = Engine.Environment(inSecureContext: { true })
        let (pass, effects) = typedThenN("1234", &e, env: env)
        XCTAssertTrue(pass, "in a password field the shortcut goes to the app untouched")
        XCTAssertTrue(effects.isEmpty)
        XCTAssertEqual(e.digits, "")
    }

    func testDigitsAreCapped() {
        var e = engine()
        let t = typed(typedThenN(String(repeating: "1", count: 60), &e).1) ?? ""
        XCTAssertEqual(t.count, Engine.maxDigits)
    }

    func testTypedValueDropsTrailingPunctuation() {
        XCTAssertEqual(NumberWords.typedValue("920,"), "920")
        XCTAssertEqual(NumberWords.typedValue("3."), "3")
        XCTAssertEqual(NumberWords.typedValue(" ฿1 234 567 "), "1234567")
        XCTAssertEqual(NumberWords.typedValue("1'234.5"), "1234.5")
        XCTAssertEqual(NumberWords.spell(NumberWords.typedValue("1,234."), lang: "en"),
                       "one thousand, two hundred and thirty-four")
    }

    func testChoicesFromSettings() {
        let raw: [Any] = [["code": "en", "on": false], ["code": "th"], ["code": "xx"],
                          ["code": "en", "on": true], "junk"]
        XCTAssertEqual(NumberWords.choices(fromSetting: raw),
                       [.init(code: "en", on: false), .init(code: "th", on: true)])
        XCTAssertNil(NumberWords.choices(fromSetting: nil))
        XCTAssertEqual(NumberWords.choices(fromSetting: [Any]()), [])
    }

    func testDefaultChoicesFollowTheMac() {
        XCTAssertEqual(NumberWords.defaultChoices(preferred: ["th-TH", "en-US", "zh-Hans-CN", "th"]),
                       [.init(code: "th", on: true), .init(code: "en", on: true),
                        .init(code: "zh", on: true)])
        XCTAssertEqual(NumberWords.defaultChoices(preferred: ["it-IT"]), [.init(code: "en", on: true)])
    }

    func testReadingsFollowOrderAndSkipOff() {
        let r = NumberWords.readings("920", [.init(code: "en", on: true), .init(code: "ja", on: false),
                                             .init(code: "th", on: true)], financial: false)
        XCTAssertEqual(r.map(\.code), ["en", "th"])
        XCTAssertEqual(r.map(\.text), ["nine hundred and twenty", "เก้าร้อยยี่สิบ"])
    }

    func testSettingRoundTrip() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("retype-num-\(UUID())")
        defer { try? FileManager.default.removeItem(at: dir) }
        let url = dir.appendingPathComponent("settings.json")
        try JSONStore.write(url, ["accept_key": "enter"])
        let list: [NumberWords.Choice] = [.init(code: "ko", on: true), .init(code: "th", on: false)]
        try SettingsFile.saveNumberLanguages(list, to: url)
        let s = SettingsFile(url: url)
        XCTAssertEqual(s.numberLanguages, list)
        XCTAssertEqual(s.acceptKey, "enter", "other keys stay")
    }

    /// Fuzz + timing (commit-gate): odd strings never crash and never come back
    /// as digits; one reading of all nine languages stays far under a frame.
    func testFuzzAndSpeed() {
        var rng = SystemRandomNumberGenerator()
        let alphabet = Array("0123456789012345.,-๑๙ ฿a\u{0301}'")
        var calls = 0
        let start = DispatchTime.now().uptimeNanoseconds
        for _ in 0..<3000 {
            let len = Int.random(in: 0...24, using: &rng)
            let input = String((0..<len).map { _ in alphabet.randomElement(using: &rng)! })
            for lang in NumberWords.languages.map(\.code) {
                for fin in [false, true] {
                    calls += 1
                    if let out = NumberWords.spell(input, lang: lang, financial: fin) {
                        XCTAssertFalse(out.contains { $0.isASCII && $0.isNumber }, "\(lang) \(input)")
                    }
                }
            }
        }
        let us = Double(DispatchTime.now().uptimeNanoseconds - start) / 1000 / Double(calls)
        print(String(format: "NUMBERS-BENCH %d calls, %.1f µs per reading", calls, us))
        XCTAssertLessThan(us * 18, 16_000, "all nine languages × 2 modes must fit in a frame")
    }
}
