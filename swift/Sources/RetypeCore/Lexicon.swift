import Foundation

/// Word lists and the Kedmanee key mapping (keyboard_map.py + lexicon.py).
public final class Lexicon: Sendable {
    public let tables: Tables
    /// PyThaiNLP `thai_words()` — keyboard_map._THAI_CORPUS.
    let thaiWords: Set<String>
    /// Thai National Corpus frequencies — keyboard_map._THAI_FREQ.
    let thaiFreq: [String: Int]
    /// /usr/share/dict/words, lower-cased — lexicon.english_words().
    let englishWords: Set<String>
    /// Longest Thai word, in scalars — bounds newmm's prefix search.
    let maxThaiWordLen: Int

    public static let shared = Lexicon()

    public init(tables: Tables = .shared,
                englishWordsFile: String = "/usr/share/dict/words") {
        self.tables = tables
        let words = Lexicon.resourceLines("thai_words", ext: "txt")
        thaiWords = Set(words)
        maxThaiWordLen = words.map(\.pyCount).max() ?? 0
        var freq: [String: Int] = [:]
        for line in Lexicon.resourceLines("tnc_freq", ext: "tsv") {
            let parts = line.split(separator: "\t", omittingEmptySubsequences: false)
            if parts.count == 2, let n = Int(parts[1]) { freq[String(parts[0])] = n }
        }
        thaiFreq = freq
        if let text = try? String(contentsOfFile: englishWordsFile, encoding: .utf8) {
            englishWords = Set(text.split(whereSeparator: \.isNewline)
                .map { $0.trimmingCharacters(in: .whitespaces).pyLower }
                .filter { !$0.isEmpty })
        } else {
            englishWords = []
        }
    }

    private static func resourceLines(_ name: String, ext: String) -> [String] {
        guard let url = Bundle.module.url(forResource: name, withExtension: ext,
                                          subdirectory: "Resources"),
              let text = try? String(contentsOf: url, encoding: .utf8) else { return [] }
        return text.split(separator: "\n").map(String.init)
    }

    // ── keyboard_map ─────────────────────────────────────────────────────────

    func isAllMappable(_ word: String) -> Bool {
        !word.isEmpty && word.pyChars.allSatisfy { tables.thaiToEn[$0] != nil }
    }

    func isAllEnMappable(_ word: String) -> Bool {
        !word.isEmpty && word.pyChars.allSatisfy { tables.enToThai[$0] != nil }
    }

    func thaiToEnglish(_ word: String) -> String? {
        var out = ""
        for ch in word.pyChars {
            guard let key = tables.thaiToEn[ch] else { return nil }
            out += key
        }
        return out
    }

    func englishToThai(_ word: String) -> String? {
        var out = ""
        for ch in word.pyChars {
            guard let thai = tables.enToThai[ch] else { return nil }
            out += thai
        }
        return out
    }

    func isValidThaiWord(_ word: String) -> Bool {
        let chars = word.pyChars
        guard chars.count >= 2 else { return false }
        if !thaiWords.isEmpty { return thaiWords.contains(word) }
        // Structural fallback (no corpus bundled) — as keyboard_map.py.
        if tables.thaiBadStart.contains(chars[0]) { return false }
        if chars.count >= 3 {
            var consecutive = 0
            for ch in chars {
                if tables.thaiNonConsonant.contains(ch) {
                    consecutive = 0
                } else {
                    consecutive += 1
                    if consecutive > 2 { return false }
                }
            }
        }
        return true
    }

    func isCommonThaiWord(_ word: String) -> Bool {
        if tables.chatWords.contains(word) { return true }
        if thaiFreq.isEmpty { return true }
        return (thaiFreq[word] ?? 0) >= tables.commonWordMinFreq
    }

    /// keyboard_map.to_us_keys: what US keys typed `text` on `layout`.
    func toUSKeys(_ text: String, layout: String) -> String {
        guard let table = tables.fullToUS[layout] else { return text }
        return text.pyChars.map { table[$0] ?? $0 }.joined()
    }

    // ── lexicon ──────────────────────────────────────────────────────────────

    /// lexicon.is_english_word.
    func isEnglishWord(_ word: String, minLen: Int = 3) -> Bool {
        word.pyCount >= minLen && englishWords.contains(word.pyLower)
    }
}
