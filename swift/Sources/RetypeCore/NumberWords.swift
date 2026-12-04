import Foundation

/// A number read out in words, in one language (num-to-text's converter.py, ported).
///
/// Thai, Japanese, Chinese, English (British, num2words' style) and Russian
/// decimals are written out here, rule for rule; German, French, Spanish,
/// Korean and Russian whole numbers use the spell-out rules that ship with
/// macOS (`NumberFormatter`) — Vanler's choice after the side-by-side run
/// (2026-12-03): macOS is the more correct German and Spanish, and modern
/// (1990) French. Two deliberate differences from num-to-text: Chinese puts
/// 零 where a whole 4-digit group is skipped (一亿零一千), and Korean 0 is 영.
/// Financial mode reads an amount of baht: main unit + satang (two places,
/// rounded half up), and Thai whole amounts end in ถ้วน, as on a cheque.
/// Nothing here logs: a typed number can be an account or a phone number.
public enum NumberWords {
    /// One language the popup can show.
    public struct Language: Equatable, Sendable {
        public let code: String, name: String
        public let unit: String, subUnit: String
        let negative: String
        /// Between the whole part and the digits after the point; nil: read the
        /// decimal as a fraction (Russian: три целых четырнадцать сотых).
        let point: String?
        /// Words for 0–9 after the point; nil: spell each digit out.
        let digits: [String]?
        /// No space between words (Thai, Japanese, Chinese).
        let tight: Bool
    }

    public static let languages: [Language] = [
        Language(code: "th", name: "ภาษาไทย", unit: "บาท", subUnit: "สตางค์", negative: "ลบ",
                 point: "จุด", digits: ["ศูนย์"] + Array(thaiOnes.dropFirst()), tight: true),
        Language(code: "en", name: "English", unit: "baht", subUnit: "satang", negative: "minus ",
                 point: " point ", digits: nil, tight: false),
        Language(code: "de", name: "Deutsch", unit: "Baht", subUnit: "Satang", negative: "minus ",
                 point: " Komma ", digits: nil, tight: false),
        Language(code: "ja", name: "日本語", unit: "バーツ", subUnit: "サタン", negative: "マイナス",
                 point: "点", digits: ["〇"] + Array(jaOnes.dropFirst()), tight: true),
        Language(code: "zh", name: "中文", unit: "铢", subUnit: "萨当", negative: "负",
                 point: "点", digits: zhDigits.map(String.init), tight: true),
        Language(code: "fr", name: "Français", unit: "baht", subUnit: "satang", negative: "moins ",
                 point: " virgule ", digits: nil, tight: false),
        Language(code: "es", name: "Español", unit: "baht", subUnit: "satang", negative: "menos ",
                 point: " punto ", digits: nil, tight: false),
        Language(code: "ko", name: "한국어", unit: "바트", subUnit: "사탕", negative: "마이너스 ",
                 point: " 점 ", digits: nil, tight: false),
        Language(code: "ru", name: "Русский", unit: "бат", subUnit: "сатанг", negative: "минус ",
                 point: nil, digits: nil, tight: false),
    ]

    public static func language(_ code: String) -> Language? {
        languages.first { $0.code == code }
    }

    /// Longest integer part read; beyond it a "number" is more likely an ID.
    public static let maxIntDigits = 18

    /// A number as typed or selected: sign, digits before and after the point.
    public struct Parsed: Equatable, Sendable {
        public let negative: Bool
        public let whole: UInt64
        public let decimals: String
    }

    /// converter.py's `_NUMBER` after stripping spaces and commas; Thai digits
    /// count as digits (Python's `\d` takes them too). nil when it is not a number.
    public static func parse(_ text: String) -> Parsed? {
        var s = text.trimmingCharacters(in: .whitespacesAndNewlines).replacingOccurrences(of: ",", with: "")
        s = String(s.map { c -> Character in
            if let v = thaiDigitValue(c) { return Character(String(v)) }
            return c
        })
        var chars = Substring(s)
        let negative = chars.first == "-"
        if negative { chars = chars.dropFirst() }
        let pieces = chars.split(separator: ".", omittingEmptySubsequences: false)
        guard pieces.count == 1 || pieces.count == 2,
              let intPart = pieces.first, !intPart.isEmpty, intPart.allSatisfy(isASCIIDigit)
        else { return nil }
        let dec = pieces.count == 2 ? String(pieces[1]) : ""
        if pieces.count == 2 && (dec.isEmpty || !dec.allSatisfy(isASCIIDigit)) { return nil }
        let significant = intPart.drop { $0 == "0" }
        guard significant.count <= maxIntDigits, let whole = UInt64(significant.isEmpty ? "0" : significant)
        else { return nil }
        return Parsed(negative: negative, whole: whole, decimals: dec)
    }

    /// `value` read out in `code`'s language, or nil when it cannot be.
    public static func spell(_ value: String, lang code: String, financial: Bool = false) -> String? {
        guard let p = parse(value), let lang = language(code) else { return nil }
        return spell(p, lang, financial: financial)
    }

    public static func spell(_ p: Parsed, _ lang: Language, financial: Bool) -> String? {
        let isZero = p.whole == 0 && p.decimals.allSatisfy { $0 == "0" }
        let prefix = p.negative && !isZero ? lang.negative : ""     // "-0" is just zero
        let sep = lang.tight ? "" : " "

        if financial {
            var whole = p.whole
            let d = Array((p.decimals + "000").prefix(3))
            var cents = Int(String(d[0...1]))!
            if d[2] >= "5" { cents += 1 }                            // half up
            if cents == 100 { whole += 1; cents = 0 }
            var parts: [String] = []
            if whole != 0 || cents == 0 {
                guard let text = intText(whole, lang) else { return nil }
                parts.append(text + sep + lang.unit)
            }
            if cents != 0 {
                guard let text = intText(UInt64(cents), lang) else { return nil }
                parts.append(text + sep + lang.subUnit)
            } else if lang.code == "th" {
                parts[parts.count - 1] += "ถ้วน"
            }
            // Less than half a satang is zero: no minus (num-to-text said "minus zero").
            let money = whole == 0 && cents == 0 ? "" : prefix
            return money + parts.joined(separator: sep)
        }

        guard let whole = intText(p.whole, lang) else { return nil }
        if p.decimals.isEmpty { return prefix + whole }
        guard let point = lang.point else {
            guard let text = russianDecimal(p) else { return nil }
            return prefix + text
        }
        var words: [String] = []
        for c in p.decimals {
            let v = Int(String(c))!
            if let table = lang.digits { words.append(table[v]) }
            else if let w = intText(UInt64(v), lang) { words.append(w) }
            else { return nil }
        }
        return prefix + whole + point + words.joined(separator: lang.digits == nil ? " " : "")
    }

    // ── whole numbers ────────────────────────────────────────────────────────

    static func intText(_ n: UInt64, _ lang: Language) -> String? {
        switch lang.code {
        case "th": return thai(n)
        case "ja": return japanese(n)
        case "zh": return chinese(n)
        case "en": return english(n)
        case "ko" where n == 0: return "영"          // macOS says 공, the digit as on a phone
        default: return spellOut(NSDecimalNumber(string: String(n)), lang.code)   // exact past 2^53
        }
    }

    static let thaiOnes = ["", "หนึ่ง", "สอง", "สาม", "สี่", "ห้า", "หก", "เจ็ด", "แปด", "เก้า"]
    static let thaiPlaces = ["", "สิบ", "ร้อย", "พัน", "หมื่น", "แสน"]

    /// 0–999,999. `inLarger`: this part follows ล้าน, so a final 1 is still เอ็ด.
    static func thaiUnderMillion(_ n: UInt64, inLarger: Bool) -> String {
        if n == 0 { return "ศูนย์" }
        var out = ""
        var rest = n
        for pos in stride(from: 5, through: 0, by: -1) {
            let place = UInt64(pow(10.0, Double(pos)))
            let d = Int(rest / place)
            rest %= place
            if d == 0 { continue }
            let word: String
            if pos == 1 && d == 1 { word = "" }                       // สิบ, not หนึ่งสิบ
            else if pos == 1 && d == 2 { word = "ยี่" }
            else if pos == 0 && d == 1 && (n > 10 || inLarger) { word = "เอ็ด" }
            else { word = thaiOnes[d] }
            out += word + thaiPlaces[pos]
        }
        return out
    }

    /// Thai has no word above ล้าน: the millions are read as a number, then ล้าน.
    static func thai(_ n: UInt64, inLarger: Bool = false) -> String {
        if n == 0 { return "ศูนย์" }
        if n < 1_000_000 { return thaiUnderMillion(n, inLarger: inLarger) }
        var out = thai(n / 1_000_000, inLarger: inLarger) + "ล้าน"
        let rest = n % 1_000_000
        if rest != 0 { out += thaiUnderMillion(rest, inLarger: true) }
        return out
    }

    static let jaOnes = ["", "一", "二", "三", "四", "五", "六", "七", "八", "九"]
    static let jaLarge = ["", "万", "億", "兆", "京"]

    /// `leading`: the most significant group. Only there is 1000 a bare 千
    /// (千, 千万); after a larger group it is 一千 (一万一千, 百万一千), as written
    /// in Japanese — num-to-text dropped the 一 everywhere (一万千).
    static func japaneseUnder10000(_ n: UInt64, leading: Bool = true) -> String {
        var out = ""
        for (div, unit) in [(UInt64(1000), "千"), (100, "百"), (10, "十")] {
            let d = Int(n / div % 10)
            let keepOne = d == 1 && div == 1000 && !leading
            if d != 0 { out += (d == 1 && !keepOne ? "" : jaOnes[d]) + unit }
        }
        let ones = Int(n % 10)
        if ones != 0 { out += jaOnes[ones] }
        return out
    }

    static func japanese(_ n: UInt64) -> String {
        if n == 0 { return "零" }
        var parts: [String] = []
        var rest = n
        for unit in jaLarge {
            let chunk = rest % 10_000
            rest /= 10_000
            if chunk != 0 { parts.append(japaneseUnder10000(chunk, leading: rest == 0) + unit) }
            if rest == 0 { break }
        }
        return parts.reversed().joined()
    }

    static let zhDigits = Array("零一二三四五六七八九")
    static let zhSections = ["", "万", "亿", "万亿", "亿亿"]

    /// 0–9999; `isFirst` allows the 十X shorthand.
    static func chineseSection(_ x: UInt64, isFirst: Bool) -> String {
        if x == 0 { return "" }
        var parts: [String] = []
        var needZero = false
        var rest = x
        for (pos, unit) in [(3, "千"), (2, "百"), (1, "十"), (0, "")] {
            let div = UInt64(pow(10.0, Double(pos)))
            let d = Int(rest / div)
            rest %= div
            if d != 0 {
                var prefix = String(zhDigits[d])
                if pos == 1 && d == 1 && isFirst && parts.isEmpty { prefix = "" }
                if needZero { parts.append("零"); needZero = false }
                parts.append(prefix + unit)
            } else if !parts.isEmpty {
                needZero = true
            }
        }
        return parts.joined()
    }

    static func chinese(_ n: UInt64) -> String {
        if n == 0 { return "零" }
        var sections: [UInt64] = []
        var rest = n
        while rest != 0 { sections.append(rest % 10_000); rest /= 10_000 }
        var out = ""
        var skipped = false        // a whole group of zeros since the last words
        for i in stride(from: sections.count - 1, through: 0, by: -1) {
            let s = sections[i]
            let part = chineseSection(s, isFirst: i == sections.count - 1)
            if part.isEmpty {
                skipped = !out.isEmpty
                continue
            }
            // 零 before a small group (一万零一) or after a skipped one (一亿零一千);
            // num-to-text only did the first.
            if !out.isEmpty && (s < 1000 || skipped) { out += "零" }
            out += part + zhSections[i]
            skipped = false
        }
        return out
    }

    // ── English: num2words' algorithm (lang_EN + base), British style ──────────

    private static let enCards: [(UInt64, String)] = [
        (1_000_000_000_000_000_000, "quintillion"), (1_000_000_000_000_000, "quadrillion"),
        (1_000_000_000_000, "trillion"), (1_000_000_000, "billion"), (1_000_000, "million"),
        (1000, "thousand"), (100, "hundred"), (90, "ninety"), (80, "eighty"),
        (70, "seventy"), (60, "sixty"), (50, "fifty"), (40, "forty"), (30, "thirty"),
        (20, "twenty"), (19, "nineteen"), (18, "eighteen"), (17, "seventeen"),
        (16, "sixteen"), (15, "fifteen"), (14, "fourteen"), (13, "thirteen"),
        (12, "twelve"), (11, "eleven"), (10, "ten"), (9, "nine"), (8, "eight"),
        (7, "seven"), (6, "six"), (5, "five"), (4, "four"), (3, "three"), (2, "two"),
        (1, "one"), (0, "zero"),
    ]

    /// num2words' nested split: a pair of (words, value) or a list of them.
    private indirect enum EnNode { case pair(String, UInt64), list([EnNode]) }

    private static func enSplit(_ value: UInt64) -> [EnNode] {
        for (elem, word) in enCards where elem <= value {
            let (div, mod): (UInt64, UInt64) = value == 0 ? (1, 0) : (value / elem, value % elem)
            var out: [EnNode] = []
            if div == 1 {
                out.append(.pair("one", 1))
            } else if div == value {                    // elem 1: never reached (1–20 are cards)
                return [.pair(word, div * elem)]
            } else {
                out.append(.list(enSplit(div)))
            }
            out.append(.pair(word, elem))
            if mod != 0 { out.append(.list(enSplit(mod))) }
            return out
        }
        return []
    }

    private static func enMerge(_ l: (String, UInt64), _ r: (String, UInt64)) -> (String, UInt64) {
        if l.1 == 1 && r.1 < 100 { return r }
        if 100 > l.1 && l.1 > r.1 { return ("\(l.0)-\(r.0)", l.1 + r.1) }
        if l.1 >= 100 && 100 > r.1 { return ("\(l.0) and \(r.0)", l.1 + r.1) }
        if r.1 > l.1 { return ("\(l.0) \(r.0)", l.1 * r.1) }
        return ("\(l.0), \(r.0)", l.1 + r.1)
    }

    private static func enClean(_ start: [EnNode]) -> (String, UInt64) {
        var val = start
        var out = val
        while val.count != 1 {
            out = []
            if case .pair(let a, let an) = val[0], case .pair(let b, let bn) = val[1] {
                let m = enMerge((a, an), (b, bn))
                out.append(.pair(m.0, m.1))
                if val.count > 2 { out.append(.list(Array(val[2...]))) }
            } else {
                for elem in val {
                    if case .list(let inner) = elem {
                        if inner.count == 1 { out.append(inner[0]) }
                        else { let c = enClean(inner); out.append(.pair(c.0, c.1)) }
                    } else {
                        out.append(elem)
                    }
                }
            }
            val = out
        }
        switch out[0] {
        case .pair(let w, let n): return (w, n)
        case .list(let inner): return enClean(inner)
        }
    }

    static func english(_ n: UInt64) -> String { enClean(enSplit(n)).0 }

    // ── Russian decimals: num2words' lang_RU (feminine, целая/целых, -ая/-ых) ──

    private static let ruFractionStems: [Int: String] = [
        1: "десят", 2: "сот", 3: "тысячн", 4: "десятитысячн", 5: "стотысячн",
        6: "миллионн", 7: "десятимиллионн", 8: "стомиллионн", 9: "миллиардн",
        10: "десятимиллиардн", 11: "стомиллиардн", 12: "триллионн",
        13: "десятитриллионн", 14: "стотриллионн", 15: "квадриллионн",
        16: "десятиквадриллионн", 17: "стоквадриллионн", 18: "квинтиллионн",
    ]

    /// Russian cardinal in the feminine (одна, две), as num2words reads целая parts.
    private static func russianFeminine(_ n: UInt64) -> String? {
        guard var words = spellOut(NSDecimalNumber(string: String(n)), "ru") else { return nil }
        if n % 100 / 10 != 1 {                          // 11–19 keep their form
            if n % 10 == 1, words.hasSuffix("один") { words = String(words.dropLast(4)) + "одна" }
            if n % 10 == 2, words.hasSuffix("два") { words = String(words.dropLast(3)) + "две" }
        }
        return words
    }

    static func russianDecimal(_ p: Parsed) -> String? {
        let dec = p.decimals
        // num2words gets str(Decimal), which turns 0.0000001 into "1E-7" and fails.
        if p.whole == 0 {
            let lead = dec.prefix { $0 == "0" }.count
            let adjusted = lead == dec.count ? -dec.count : -(lead + 1)
            if adjusted < -6 { return nil }
        }
        guard let stem = ruFractionStems[dec.count], let right = UInt64(dec),
              let leftWords = russianFeminine(p.whole), let rightWords = russianFeminine(right)
        else { return nil }
        let w = p.whole
        let pointWord = w % 100 >= 11 && w % 100 <= 14 ? "целых" : (w % 10 == 1 ? "целая" : "целых")
        let singular = dec.hasSuffix("1") && !dec.hasSuffix("11")
        return "\(leftWords) \(pointWord) \(rightWords) \(stem)\(singular ? "ая" : "ых")"
    }

    // ── helpers ──────────────────────────────────────────────────────────────

    /// NSCache is thread-safe, and a configured NumberFormatter only formats.
    nonisolated(unsafe) private static let formatters: NSCache<NSString, NumberFormatter> = NSCache()

    static func spellOut(_ n: NSNumber, _ code: String) -> String? {
        let f: NumberFormatter
        if let cached = formatters.object(forKey: code as NSString) { f = cached } else {
            f = NumberFormatter()
            f.numberStyle = .spellOut
            f.locale = Locale(identifier: code)
            formatters.setObject(f, forKey: code as NSString)
        }
        // macOS puts soft hyphens (U+00AD) inside long words (German, Spanish): drop them.
        // Past its range macOS falls back to digits ("1.000.000…"): that is no reading.
        guard let text = f.string(from: n)?.replacingOccurrences(of: "\u{00AD}", with: ""),
              !text.contains(where: \.isNumber) else { return nil }
        return text
    }

    /// One plain 0–9, nothing combined with it (a Character compare lets "5\u{0301}" in).
    private static func isASCIIDigit(_ c: Character) -> Bool {
        c.asciiValue.map { (48...57).contains($0) } ?? false
    }

    private static func thaiDigitValue(_ c: Character) -> Int? {
        guard let u = c.unicodeScalars.first, c.unicodeScalars.count == 1,
              (0x0E50...0x0E59).contains(u.value) else { return nil }
        return Int(u.value - 0x0E50)
    }

    // ── which languages the popup shows (settings.json "number_languages") ──

    /// One row of the popup's language list, in the order shown.
    public struct Choice: Equatable, Sendable {
        public var code: String
        public var on: Bool
        public init(code: String, on: Bool) { self.code = code; self.on = on }
    }

    /// The saved list, or nil when there is none (or it is not a list): known
    /// codes only, each once, in the saved order.
    public static func choices(fromSetting raw: Any?) -> [Choice]? {
        guard let list = raw as? [Any] else { return nil }
        var seen: Set<String> = []
        var out: [Choice] = []
        for item in list {
            guard let d = item as? [String: Any], let code = d["code"] as? String,
                  language(code) != nil, seen.insert(code).inserted else { continue }
            out.append(Choice(code: code, on: d["on"] as? Bool ?? true))
        }
        return out
    }

    /// No saved list: the Mac's preferred languages we can read, else English.
    public static func defaultChoices(preferred: [String]) -> [Choice] {
        var seen: Set<String> = []
        var out: [Choice] = []
        for tag in preferred {
            let code = String(tag.prefix { $0 != "-" && $0 != "_" }).lowercased()
            if language(code) != nil, seen.insert(code).inserted {
                out.append(Choice(code: code, on: true))
            }
        }
        return out.isEmpty ? [Choice(code: "en", on: true)] : out
    }

    public static func settingValue(_ choices: [Choice]) -> [[String: Any]] {
        choices.map { ["code": $0.code, "on": $0.on] }
    }

    /// Text typed just before Ctrl+Opt+N, made readable: trailing commas and
    /// points dropped ("920," and "3." are 920 and 3).
    /// Also used on selected text: spaces, apostrophes and a "฿" are dropped too.
    public static func typedValue(_ typed: String) -> String {
        var s = Substring(typed.trimmingCharacters(in: .whitespacesAndNewlines))
        if s.first == "฿" { s = s.dropFirst() }
        if s.last == "฿" { s = s.dropLast() }
        while let last = s.last, last == "," || last == "." { s = s.dropLast() }
        // Digit groups written with spaces or apostrophes: 1 234 567, 1'234.
        return String(s.filter { !$0.isWhitespace && $0 != "'" && $0 != "’" })
    }

    /// Every turned-on language's reading, in order; languages that cannot
    /// read the value are left out.
    public static func readings(_ value: String, _ choices: [Choice],
                                financial: Bool) -> [(code: String, text: String)] {
        choices.filter(\.on).compactMap { c in
            spell(value, lang: c.code, financial: financial).map { (c.code, $0) }
        }
    }
}
