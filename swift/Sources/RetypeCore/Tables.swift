import Foundation

/// One foreign layout a Latin pair covers (pairs.Layout).
public struct Layout: Sendable, Equatable {
    public let source: String
    public let name: String
    let toForeign: [String: String]
    let toUS: [String: String]
    public var toForeignPublic: [String: String] { toForeign }
    public var toUSPublic: [String: String] { toUS }
}

/// One Latin pair (pairs._LatinPolicy's data): en-de, en-fr, en-it.
public struct LatinPair: Sendable {
    public let id: String
    public let code: String
    let minLen: Int
    let shortAllow: Set<String>
    public let layouts: [Layout]
    public let extraChars: Set<String>

    public var sources: Set<String> { Set(layouts.map(\.source)) }

    func layout(for source: String?) -> Layout? {
        guard let source else { return nil }
        return layouts.first { $0.source == source }
    }
}

/// Every key table and constant, exported from the Python daemon by
/// tools/export_golden.py (tables.json) — one source of truth, never retyped.
public struct Tables: Sendable {
    let enToThai: [String: String]
    let thaiToEn: [String: String]
    let kedmaneeFull: [String: String]
    let fullToEn: [String: String]
    let fullToUS: [String: [String: String]]
    /// Every foreign layout's full image, US key → what it types (keyboard_map.*_FULL).
    public let fullImages: [String: [String: String]]
    public let thaiKeyChars: [String: Set<String>]
    let thaiBadStart: Set<String>
    let thaiNonConsonant: Set<String>
    let commonWordMinFreq: Int
    let chatWords: Set<String>
    let enInternet: Set<String>
    let phraseMinLen: Int
    let maxPhraseLen: Int
    public let latinPairs: [LatinPair]
    let enSources: Set<String>
    public let mixedMargin: Double
    public let outputWritesSpaces: [String: Bool]

    /// For tools outside the module (retype-bench).
    public var enToThaiKeys: Set<String> { Set(enToThai.keys) }
    public var kedmaneeFullPublic: [String: String] { kedmaneeFull }

    public static let shared: Tables = {
        guard let url = Bundle.module.url(forResource: "tables", withExtension: "json",
                                          subdirectory: "Resources"),
              let data = try? Data(contentsOf: url),
              let tables = try? Tables(json: data) else {
            fatalError("RetypeCore: Resources/tables.json missing or unreadable")
        }
        return tables
    }()

    init(json data: Data) throws {
        guard let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw CocoaError(.fileReadCorruptFile)
        }
        func map(_ key: String) -> [String: String] { root[key] as? [String: String] ?? [:] }
        func set(_ key: String) -> Set<String> { Set(root[key] as? [String] ?? []) }
        enToThai = map("EN_TO_THAI")
        thaiToEn = map("THAI_TO_EN")
        kedmaneeFull = map("KEDMANEE_FULL")
        fullToEn = map("FULL_TO_EN")
        fullToUS = root["FULL_TO_US"] as? [String: [String: String]] ?? [:]
        fullImages = root["FULL"] as? [String: [String: String]] ?? [:]
        thaiKeyChars = (root["THAI_KEY_CHARS"] as? [String: [String]] ?? [:]).mapValues(Set.init)
        thaiBadStart = set("THAI_BAD_START")
        thaiNonConsonant = set("THAI_NON_CONSONANT")
        commonWordMinFreq = root["COMMON_WORD_MIN_FREQ"] as? Int ?? 2000
        chatWords = set("CHAT_WORDS")
        enInternet = set("EN_INTERNET")
        phraseMinLen = root["PHRASE_MIN_LEN"] as? Int ?? 5
        maxPhraseLen = root["MAX_PHRASE_LEN"] as? Int ?? 40
        mixedMargin = root["MIXED_MARGIN"] as? Double ?? 0.3
        outputWritesSpaces = root["OUTPUT_WRITES_SPACES"] as? [String: Bool] ?? [:]
        let sources = root["SOURCES"] as? [String: [String]] ?? [:]
        enSources = Set(sources["en"] ?? [])
        let allow = root["SHORT_ALLOW"] as? [String: [String]] ?? [:]
        let pairs = root["LATIN_PAIRS"] as? [[String: Any]] ?? []
        latinPairs = pairs.map { pair in
            let code = pair["code"] as? String ?? ""
            let layouts = (pair["layouts"] as? [[String: Any]] ?? []).map { l in
                Layout(source: l["source"] as? String ?? "", name: l["name"] as? String ?? "",
                       toForeign: l["to_foreign"] as? [String: String] ?? [:],
                       toUS: l["to_us"] as? [String: String] ?? [:])
            }
            return LatinPair(id: pair["id"] as? String ?? "", code: code,
                             minLen: pair["min_len"] as? Int ?? 4,
                             shortAllow: Set(allow[code] ?? []), layouts: layouts,
                             extraChars: Set(pair["extra_chars"] as? [String] ?? []))
        }
    }
}
