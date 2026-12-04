import Foundation

/// The user's own words (personal.py) — the lookup side. The file-backed store
/// (personal_dict.json, add/remove) is in PersonalStore.swift.
public struct PersonalIndex: Sendable {
    public static let latin = "latin"
    public static let thai = "th"

    /// twin → (word, lang); the first word to claim a twin keeps it.
    private var byTwin: [String: (String, String)] = [:]
    public private(set) var latinWords: Set<String> = []
    public private(set) var thaiWords: Set<String> = []

    public static let empty = PersonalIndex(entries: [])

    /// `entries` as stored: (word, lang, twins).
    public init(entries: [(word: String, lang: String, twins: [String])]) {
        for entry in entries {
            if entry.lang == Self.latin { latinWords.insert(entry.word.pyLower) }
            if entry.lang == Self.thai { thaiWords.insert(entry.word) }
            for twin in entry.twins where byTwin[twin] == nil {
                byTwin[twin] = (entry.word, entry.lang)
            }
        }
    }

    /// Built from words alone, twins computed as `add` would (typebench's
    /// _FakeDictionary — what the golden contexts use).
    public init(words: [String], lexicon: Lexicon) {
        self.init(entries: words.map { word in
            let lang = Self.detectLang(word)
            return (word, lang, Self.twins(for: word, lang: lang, lexicon: lexicon))
        })
    }

    /// personal.detect_lang.
    public static func detectLang(_ word: String) -> String {
        word.unicodeScalars.contains(where: \.isThai) ? thai : latin
    }

    /// personal._case_variants.
    static func caseVariants(_ word: String) -> [String] {
        var out: [String] = []
        for variant in [word, word.pyLower, word.pyUpper, word.pyCapitalize]
        where !variant.isEmpty && !out.contains(variant) {
            out.append(variant)
        }
        return out
    }

    /// personal.twins_for.
    public static func twins(for word: String, lang: String, lexicon: Lexicon) -> [String] {
        var twins: [String] = []
        for variant in caseVariants(word) {
            let twin: String?
            if lang == thai {
                twin = lexicon.thaiToEnglish(variant)
            } else {
                let chars = variant.pyChars
                twin = chars.allSatisfy { lexicon.tables.kedmaneeFull[$0] != nil }
                    ? chars.map { lexicon.tables.kedmaneeFull[$0]! }.joined() : nil
            }
            if let twin, !twin.isEmpty, !twins.contains(twin) { twins.append(twin) }
        }
        return twins
    }

    /// personal.check_twins: (blocking, warning).
    public static func checkTwins(_ twins: [String], lang: String,
                                  lexicon: Lexicon) -> ([String], [String]) {
        if lang == thai {
            return (twins.filter { lexicon.isEnglishWord($0) }, [])
        }
        let valid = twins.filter { lexicon.isValidThaiWord($0) }
        let blocking = valid.filter { lexicon.isCommonThaiWord($0) }
        return (blocking, valid.filter { !blocking.contains($0) })
    }

    /// personal.lookup: the user's word for what was typed, if the direction fits.
    public func lookup(_ typed: String, mode: String) -> String? {
        guard let (word, lang) = byTwin[typed] else { return nil }
        let wanted = mode == "thai" ? Self.latin : Self.thai
        return lang == wanted ? word : nil
    }
}
