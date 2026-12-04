import Foundation

/// macOS's dictionaries for the languages that have no word list here
/// (lexicon.SpellChecker). The live one wraps NSSpellChecker in RetypeApp;
/// the tests replay the answers Python recorded (golden/spell.jsonl).
public protocol Speller: AnyObject {
    func knows(_ word: String, _ lang: String) -> Bool
    func accented(_ word: String, _ lang: String) -> String?
}

/// lexicon.SpellChecker's rules around the service, which the live speller
/// must apply before asking macOS anything.
public enum SpellRules {
    /// lexicon._SPELLABLE: letters, joined by an apostrophe or hyphen.
    static let spellable: NSRegularExpression = {
        // swiftlint:disable:next force_try
        try! NSRegularExpression(pattern: "^[^\\W\\d_]+(?:['\\u2019-][^\\W\\d_]+)*$")
    }()

    public static func isSpellable(_ word: String) -> Bool {
        let range = NSRange(word.startIndex..., in: word)
        return spellable.firstMatch(in: word, range: range) != nil
    }

    /// An ALL-CAPS run is asked about capitalised (macOS calls every
    /// all-caps string correct — it reads them as acronyms).
    public static func queryForm(_ word: String) -> String {
        word.pyCount > 1 && word.pyIsUpper ? word.pyCapitalize : word
    }
}

/// Answers from golden/spell.jsonl. An unrecorded question is a divergence
/// from the specification — the port asked something Python never did — so
/// it is counted, and the tests fail on any.
public final class RecordedSpeller: Speller, @unchecked Sendable {
    private var knowsAnswers: [String: Bool] = [:]
    private var accentedAnswers: [String: String?] = [:]
    public private(set) var unrecorded: [String] = []

    public init(jsonl: String) {
        for line in jsonl.split(separator: "\n") {
            guard let row = try? JSONSerialization.jsonObject(with: Data(line.utf8))
                    as? [String: Any],
                  let kind = row["kind"] as? String, let word = row["word"] as? String,
                  let lang = row["lang"] as? String else { continue }
            let key = lang + "\u{1}" + word
            if kind == "knows" {
                knowsAnswers[key] = row["out"] as? Bool ?? false
            } else {
                accentedAnswers[key] = row["out"] as? String
            }
        }
    }

    public var recordedKnows: [(word: String, lang: String, answer: Bool)] {
        knowsAnswers.map { key, answer in
            let parts = key.split(separator: "\u{1}", maxSplits: 1).map(String.init)
            return (parts[1], parts[0], answer)
        }
    }

    public func knows(_ word: String, _ lang: String) -> Bool {
        let key = lang + "\u{1}" + word
        guard let answer = knowsAnswers[key] else {
            unrecorded.append("knows(\(word), \(lang))")
            return false
        }
        return answer
    }

    public func accented(_ word: String, _ lang: String) -> String? {
        let key = lang + "\u{1}" + word
        guard let answer = accentedAnswers[key] else {
            unrecorded.append("accented(\(word), \(lang))")
            return nil
        }
        return answer
    }
}
