import Foundation

/// One word typed across two layouts (mixed.py): "vำพหรนื" is "version".
public enum Mixed {
    static let en = "en", th = "th"
    static let minLength = 4
    static let maxCandidates = 8
    public static let maxRun = 40
    static let basePersonal = 1.2
    static let baseDictionary = 1.0
    static let baseCommonBonus = 0.3
    static let lengthWeight = 0.5
    static let switchPenalty = 0.15
    static let boundaryPenalty = 0.5

    public struct Candidate: Equatable, Sendable {
        public let text: String
        public let lang: String
        public let score: Double
    }

    /// mixed.scripts: the run split into same-script pieces.
    static func scripts(_ run: String) -> [(String, String)] {
        var pieces: [(String, String)] = []
        for scalar in run.unicodeScalars {
            let script = scalar.isThai ? th : en
            if let last = pieces.last, last.0 == script {
                pieces[pieces.count - 1].1 += String(scalar)
            } else {
                pieces.append((script, String(scalar)))
            }
        }
        return pieces
    }

    static func switches(_ run: String) -> Int { max(0, scripts(run).count - 1) }

    /// mixed.to_thai.
    static func toThai(_ run: String, lexicon: Lexicon) -> String? {
        var out = ""
        for scalar in run.unicodeScalars {
            let ch = String(scalar)
            if scalar.isThai {
                out += ch
            } else if let thai = lexicon.tables.enToThai[ch] {
                out += thai
            } else {
                return nil
            }
        }
        return out
    }

    /// mixed.to_english: every reading while few, else an even stride.
    static func toEnglish(_ run: String, lexicon: Lexicon) -> [String] {
        var perChar: [[String]] = []
        for scalar in run.unicodeScalars {
            let ch = String(scalar)
            if scalar.isThai {
                guard let key = lexicon.tables.thaiToEn[ch] else { return [] }
                perChar.append([key])
                continue
            }
            var options = [ch]
            if let other = lexicon.tables.fullToEn[ch], other != ch { options.append(other) }
            perChar.append(options)
        }
        let total = perChar.reduce(1) { $0 * $1.count }
        let picks: [Int]
        if total <= maxCandidates {
            picks = Array(0..<total)
        } else {
            let step = total / maxCandidates
            picks = (0..<maxCandidates).map { $0 * step }
        }
        return picks.map { index in
            var rest = index
            var chars: [String] = []
            for options in perChar.reversed() {
                let choice = rest % options.count
                rest /= options.count
                chars.append(options[choice])
            }
            return chars.reversed().joined()
        }
    }

    static func isWord(_ script: String, _ text: String, personalLatin: Set<String>,
                       personalThai: Set<String>, lexicon: Lexicon) -> Bool {
        if script == en {
            return lexicon.isEnglishWord(text) || personalLatin.contains(text.pyLower)
        }
        return lexicon.isValidThaiWord(text) || personalThai.contains(text)
    }

    static func boundary(_ run: String, personalLatin: Set<String>, personalThai: Set<String>,
                         lexicon: Lexicon) -> Bool {
        let pieces = scripts(run)
        guard pieces.count >= 2 else { return false }
        for i in 0..<(pieces.count - 1) {
            let (ls, left) = pieces[i], (rs, right) = pieces[i + 1]
            if isWord(ls, left, personalLatin: personalLatin, personalThai: personalThai,
                      lexicon: lexicon),
               isWord(rs, right, personalLatin: personalLatin, personalThai: personalThai,
                      lexicon: lexicon) {
                return true
            }
        }
        return false
    }

    /// mixed.has_letterless_piece.
    static func hasLetterlessPiece(_ run: String) -> Bool {
        scripts(run).contains { script, text in
            script == en && !text.unicodeScalars.contains(where: \.pyIsAlpha)
        }
    }

    static func plausibleCase(_ word: String) -> Bool {
        word.pyIsLower || word.pyIsUpper
            || (word.pyPrefix(1).pyIsUpper && word.pySuffix(from: 1).pyIsLower)
    }

    /// mixed.candidates: every reading that spells a real word, best first.
    static func candidates(_ run: String, personalLatin: Set<String>, personalThai: Set<String>,
                           lexicon: Lexicon) -> [Candidate] {
        let length = run.pyCount
        guard minLength <= length, length <= maxRun, switches(run) > 0 else { return [] }
        let ownWordsOnly = hasLetterlessPiece(run)
        let penalty = switchPenalty * Double(switches(run) - 1)
            + (boundary(run, personalLatin: personalLatin, personalThai: personalThai,
                        lexicon: lexicon) ? boundaryPenalty : 0.0)
        let lengthBonus = lengthWeight * Double(min(length, 8)) / 8
        var found: [Candidate] = []
        for text in toEnglish(run, lexicon: lexicon) {
            let base: Double
            if personalLatin.contains(text.pyLower) {
                base = basePersonal
            } else if ownWordsOnly {
                continue
            } else if lexicon.isEnglishWord(text) && plausibleCase(text) {
                base = baseDictionary
            } else {
                continue
            }
            found.append(Candidate(text: text, lang: en, score: base + lengthBonus - penalty))
        }
        if let thai = toThai(run, lexicon: lexicon) {
            if personalThai.contains(thai) {
                found.append(Candidate(text: thai, lang: th,
                                       score: basePersonal + lengthBonus - penalty))
            } else if ownWordsOnly {
                // nothing
            } else if lexicon.isValidThaiWord(thai) {
                let base = baseDictionary
                    + (lexicon.isCommonThaiWord(thai) ? baseCommonBonus : 0.0)
                found.append(Candidate(text: thai, lang: th, score: base + lengthBonus - penalty))
            }
        }
        return stableSorted(found) { a, b in
            if a.score != b.score { return a.score > b.score }
            return a.text.pyCount < b.text.pyCount
        }
    }

    /// mixed.plain_score.
    static func plainScore(_ text: String) -> Double {
        baseDictionary + lengthWeight * Double(min(text.pyCount, 8)) / 8
    }

    /// mixed.best.
    public static func best(_ run: String, personalLatin: Set<String> = [],
                            personalThai: Set<String> = [],
                            lexicon: Lexicon = .shared) -> Candidate? {
        candidates(run, personalLatin: personalLatin, personalThai: personalThai,
                   lexicon: lexicon).first
    }
}
