import AppKit
import RetypeCore

/// lexicon.SpellChecker over NSSpellChecker, with the same rules around it:
/// punctuation never reaches macOS, ALL-CAPS is asked capitalised, answers are
/// memoised (bounded), and accents come back only for the same letters.
public final class LiveSpeller: Speller {
    static let maxCached = 4000
    static let maxGuesses = 5
    private let checker = NSSpellChecker.shared
    private var known: [String: Bool] = [:]

    public init() {}

    public func knows(_ word: String, _ lang: String) -> Bool {
        guard SpellRules.isSpellable(word) else { return false }
        let query = SpellRules.queryForm(word)
        let key = lang + "\u{1}" + query
        if let cached = known[key] { return cached }
        let range = checker.checkSpelling(of: query, startingAt: 0, language: lang,
                                          wrap: false, inSpellDocumentWithTag: 0,
                                          wordCount: nil)
        let answer = range.length == 0
        if known.count >= Self.maxCached { known.removeAll() }
        known[key] = answer
        return answer
    }

    public func accented(_ word: String, _ lang: String) -> String? {
        guard SpellRules.isSpellable(word), !knows(word, lang) else { return nil }
        let shouted = word.pyCount > 1 && word.pyIsUpper
        let query = shouted ? SpellRules.queryForm(word) : word
        let guesses = checker.guesses(forWordRange: NSRange(location: 0,
                                                            length: (query as NSString).length),
                                      in: query, language: lang, inSpellDocumentWithTag: 0) ?? []
        let matches = guesses.prefix(Self.maxGuesses).filter { guess in
            Self.unaccented(guess).lowercased() == query.lowercased()
                && guess.lowercased() != query.lowercased()
        }
        guard var best = matches.first else { return nil }
        for guess in matches where guess.pyIsLower == query.pyIsLower {
            best = guess
            break
        }
        return shouted ? best.uppercased() : best
    }

    /// Load each language's dictionary now (one throwaway check per language),
    /// so the first real check inside the tap callback is not the slow one.
    /// Returns the milliseconds it took per language, in `langs` order. The
    /// answers are discarded: the memo cache is never touched.
    @discardableResult
    public func warmUp(langs: [String]) -> [Double] {
        langs.map { lang in
            let start = DispatchTime.now().uptimeNanoseconds
            _ = checker.checkSpelling(of: "hotel", startingAt: 0, language: lang,
                                      wrap: false, inSpellDocumentWithTag: 0,
                                      wordCount: nil)
            return Double(DispatchTime.now().uptimeNanoseconds - start) / 1_000_000
        }
    }

    public func forget() { known.removeAll() }

    /// lexicon.unaccented: NFD, combining marks dropped.
    static func unaccented(_ word: String) -> String {
        String(String.UnicodeScalarView(word.decomposedStringWithCanonicalMapping.unicodeScalars
            .filter { $0.properties.canonicalCombiningClass == .notReordered }))
    }
}
