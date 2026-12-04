import XCTest
@testable import RetypeCore

/// Swift readings against num-to-text's (golden/numbers.jsonl, from
/// tools/gen_numbers_golden.py). Hand-written languages must match every case;
/// macOS-spelled ones (de/es/fr) may only differ as much as on 2026-12-03.
final class NumberWordsGoldenTests: XCTestCase {
    struct Case: Decodable {
        let lang: String, financial: Bool, input: String
        let expected: String?
    }

    static let cases: [Case] = {
        let url = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("golden/numbers.jsonl")
        let text = (try? String(contentsOf: url, encoding: .utf8)) ?? ""
        let decoder = JSONDecoder()
        return text.split(separator: "\n").compactMap {
            try? decoder.decode(Case.self, from: Data($0.utf8))
        }
    }()

    /// (lang, financial) → (total, mismatches, first examples)
    static func compare() -> [String: (Int, Int, [String])] {
        var out: [String: (Int, Int, [String])] = [:]
        for c in cases {
            let key = "\(c.lang)\(c.financial ? " 💰" : "")"
            let got = NumberWords.spell(c.input, lang: c.lang, financial: c.financial)
            var entry = out[key] ?? (0, 0, [])
            entry.0 += 1
            if got != c.expected {
                entry.1 += 1
                if entry.2.count < 5 {
                    entry.2.append("\"\(c.input)\": swift=\(got ?? "nil") | python=\(c.expected ?? "nil")")
                }
            }
            out[key] = entry
        }
        return out
    }

    func testGoldenLoaded() {
        XCTAssertGreaterThan(Self.cases.count, 20_000)
    }

    /// Cases where Swift deliberately reads differently from num-to-text.
    static func allowedDifference(_ c: Case, _ got: String?) -> Bool {
        guard let got, let want = c.expected else { return false }
        // Chinese: 零 where a whole 4-digit group is skipped (num-to-text drops it).
        if c.lang == "zh" { return got.replacingOccurrences(of: "零", with: "")
            == want.replacingOccurrences(of: "零", with: "") && got.count > want.count }
        // Japanese: 一千 after a larger group (一万一千; num-to-text: 一万千).
        if c.lang == "ja" { return got.replacingOccurrences(of: "一千", with: "千") == want
            && got != want }
        // Russian: num2words says "одна миллион" (wrong gender on миллион).
        if c.lang == "ru" { return want.contains("одна миллион") && got.contains("один миллион") }
        return false
    }

    /// th/ja/zh/en/ko/ru: every case matches num-to-text (bar the deliberate fixes).
    func testExactLanguagesMatchEveryCase() {
        var checked = 0
        for c in Self.cases where ["th", "ja", "zh", "en", "ko", "ru"].contains(c.lang) {
            let got = NumberWords.spell(c.input, lang: c.lang, financial: c.financial)
            checked += 1
            if got != c.expected && !Self.allowedDifference(c, got) {
                XCTFail("\(c.lang)\(c.financial ? " 💰" : "") \"\(c.input)\": "
                    + "swift=\(got ?? "nil") python=\(c.expected ?? "nil")")
            }
        }
        XCTAssertGreaterThan(checked, 15_000)
    }

    /// de/es/fr follow macOS (Vanler, 2026-12-03); differences must not grow.
    func testMacOSLanguagesStayWithinBaseline() {
        let result = Self.compare()
        for (key, limit) in ["de": 4, "de 💰": 4, "es": 31, "es 💰": 31, "fr": 97, "fr 💰": 97] {
            let (total, bad, examples) = result[key] ?? (0, Int.max, [])
            XCTAssertGreaterThan(total, 0, key)
            XCTAssertLessThanOrEqual(bad, limit, "\(key): \(examples.joined(separator: "; "))")
        }
    }

    /// Validator findings (2026-12-03): no crash, no digits passed off as words.
    func testOddInputIsRefusedNotCrashed() {
        XCTAssertNil(NumberWords.spell("1.5\u{0301}", lang: "en"))
        XCTAssertNil(NumberWords.spell("1\u{0301}", lang: "th", financial: true))
        for lang in ["de", "es", "fr", "ko", "ru"] {
            XCTAssertNil(NumberWords.spell("999999999999999999.999", lang: lang, financial: true), lang)
        }
        XCTAssertEqual(NumberWords.spell("999999999999999999.999", lang: "th", financial: true),
                       "หนึ่งล้านล้านล้านบาทถ้วน")
    }

    /// Readings checked by hand, incl. where macOS beats num2words.
    func testKnownReadings() {
        let cases: [(String, String, Bool, String)] = [
            ("920", "th", false, "เก้าร้อยยี่สิบ"),
            ("21", "th", false, "ยี่สิบเอ็ด"),
            ("101", "th", false, "หนึ่งร้อยเอ็ด"),
            ("1234.50", "th", true, "หนึ่งพันสองร้อยสามสิบสี่บาทห้าสิบสตางค์"),
            ("100", "th", true, "หนึ่งร้อยบาทถ้วน"),
            ("920", "en", false, "nine hundred and twenty"),
            ("1100", "en", false, "one thousand, one hundred"),
            ("101000", "de", false, "einhunderteintausend"),
            ("101000", "es", false, "ciento un mil"),
            ("21", "fr", false, "vingt-et-un"),
            ("0", "ko", false, "영"),
            ("1000", "ja", false, "千"),
            ("11000", "ja", false, "一万一千"),
            ("1001000", "ja", false, "百万一千"),
            ("10001000", "ja", false, "千万一千"),
            ("11000", "ja", true, "一万一千バーツ"),
            ("100001000", "zh", false, "一亿零一千"),
            ("10001", "zh", false, "一万零一"),
            ("21.5", "ru", false, "двадцать одна целая пять десятых"),
            ("1000000.75", "ru", false, "один миллион целых семьдесят пять сотых"),
            ("-0.5", "en", false, "minus zero point five"),
            ("-0.004", "en", true, "zero baht"),
            ("-0.004", "th", true, "ศูนย์บาทถ้วน"),
        ]
        for (input, lang, fin, want) in cases {
            XCTAssertEqual(NumberWords.spell(input, lang: lang, financial: fin), want, "\(lang) \(input)")
        }
    }

    /// The report Vanler reads (stdout); fails nothing.
    func testReportEveryLanguage() {
        let result = Self.compare()
        print("NUMBERS-REPORT begin")
        for key in result.keys.sorted() {
            let (total, bad, examples) = result[key]!
            print(String(format: "NUMBERS-REPORT %@ %d/%d match", key, total - bad, total))
            for e in examples { print("NUMBERS-REPORT   \(e)") }
        }
        print("NUMBERS-REPORT end")
    }
}
