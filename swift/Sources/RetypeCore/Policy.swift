import Foundation

/// What the suggestion policies read besides the word itself: the pieces of
/// daemon state pairs.py reaches for as module globals (tracker, personal,
/// spell, _EN_CACHED, main._LANGS).
public struct PolicyContext {
    public var langs: [String]
    public var personal: PersonalIndex
    /// Learned exclusions per bucket — "en", "thai", "de", "fr", "it"
    /// (updater.UserTracker; the words are what was typed, not the swap).
    public var exclusions: [String: Set<String>]
    public var speller: Speller
    /// Internet-slang cache (updater.load_en_internet_cache).
    public var enCached: Set<String>

    public init(langs: [String] = [], personal: PersonalIndex = .empty,
                exclusions: [String: Set<String>] = [:], speller: Speller,
                enCached: Set<String> = []) {
        self.langs = langs
        self.personal = personal
        self.exclusions = exclusions
        self.speller = speller
        self.enCached = enCached
    }

    func excluded(_ word: String, bucket: String) -> Bool {
        exclusions[bucket]?.contains(word) ?? false
    }
}

/// pairs.py — en-th's policy and the Latin pairs'.
public struct Policies {
    let lexicon: Lexicon
    var tables: Tables { lexicon.tables }

    public init(lexicon: Lexicon = .shared) { self.lexicon = lexicon }

    // ── shared checks ────────────────────────────────────────────────────────

    func isRealEnglishWord(_ word: String) -> Bool {
        word.pyCount >= 3 && lexicon.englishWords.contains(word.pyLower)
    }

    func plausibleEnglishCase(_ word: String) -> Bool {
        word.pyIsLower || word.pyIsUpper
            || (word.pyPrefix(1).pyIsUpper && word.pySuffix(from: 1).pyIsLower)
    }

    func hasLetterKey(_ word: String) -> Bool {
        // Only reached for all-Kedmanee-mappable words, which are ASCII.
        word.unicodeScalars.contains { scalar in
            let v = scalar.value | 0x20   // ASCII lower-case
            return scalar.isASCII && v >= 0x61 && v <= 0x7A
        }
    }

    /// Dictionary words, abbreviations, the slang cache, the user's own words.
    func isKnownLatin(_ lowered: String, _ ctx: PolicyContext) -> Bool {
        lexicon.englishWords.contains(lowered) || tables.enInternet.contains(lowered)
            || ctx.enCached.contains(lowered) || ctx.personal.latinWords.contains(lowered)
    }

    /// pairs._is_intentional_english.
    func isIntentionalEnglish(_ word: String, _ ctx: PolicyContext, thai: String) -> Bool {
        if isKnownLatin(word.pyLower, ctx) { return true }
        let foreign = ctx.langs.contains { lang in
            ctx.speller.knows(word, lang) || ctx.speller.knows(word.pyCapitalize, lang)
        }
        if !foreign { return false }
        return !(!thai.isEmpty && lexicon.isValidThaiWord(thai) && lexicon.isCommonThaiWord(thai))
    }

    /// pairs._valid_thai_phrase.
    func validThaiPhrase(_ thai: String) -> String? {
        let pieces = Newmm.segment(thai, lexicon: lexicon)
        if pieces.count < 2 { return nil }
        for piece in pieces {
            if !lexicon.isValidThaiWord(piece) { return nil }
            if piece.pyCount == 2 && !lexicon.isCommonThaiWord(piece) { return nil }
        }
        return thai
    }

    // ── en-th ────────────────────────────────────────────────────────────────

    /// pairs._EnThPolicy.suggest. `word` is the US keys; `typed` what reached
    /// the screen on a foreign Latin layout.
    public func enTh(_ word: String, mode: String, _ ctx: PolicyContext,
                     typed: String? = nil) -> String? {
        let typed = (typed?.isEmpty == false) ? typed! : word
        if let own = ctx.personal.lookup(word, mode: mode), !own.isEmpty { return own }

        if mode == "thai" && ctx.personal.thaiWords.contains(word) { return nil }

        if mode == "thai" && lexicon.isAllMappable(word) {
            if lexicon.isValidThaiWord(word) { return nil }
            if ctx.excluded(word, bucket: "thai") { return nil }
            if let eng = lexicon.thaiToEnglish(word), !eng.isEmpty, eng.pyIsAlpha,
               plausibleEnglishCase(eng), isRealEnglishWord(eng) {
                return eng
            }
        }

        let length = word.pyCount
        if mode == "en" && length >= 2 && length <= tables.maxPhraseLen
            && lexicon.isAllEnMappable(word) {
            if ctx.excluded(typed, bucket: "en") { return nil }
            if !hasLetterKey(word) { return nil }
            if let thai = lexicon.englishToThai(word), !thai.isEmpty,
               !isIntentionalEnglish(typed, ctx, thai: thai) {
                if lexicon.isValidThaiWord(thai) {
                    if length == 2 && !lexicon.isCommonThaiWord(thai) { return nil }
                    return thai
                }
                if length >= tables.phraseMinLen, let phrase = validThaiPhrase(thai) {
                    return phrase
                }
            }
        }
        return nil
    }

    // ── Latin pairs ──────────────────────────────────────────────────────────

    /// pairs._LatinPolicy.suggest.
    public func latin(_ pair: LatinPair, _ word: String, activeSource: String?,
                      preferredSource: String?, _ ctx: PolicyContext) -> String? {
        if let layout = pair.layout(for: activeSource) {
            return meantEnglish(pair, word, layout, ctx)
        }
        let layout = pair.layout(for: preferredSource) ?? pair.layouts[0]
        return meantForeign(pair, word, layout, ctx)
    }

    func meantEnglish(_ pair: LatinPair, _ word: String, _ layout: Layout,
                      _ ctx: PolicyContext) -> String? {
        if ctx.speller.knows(word, pair.code) || ctx.speller.knows(word.pyCapitalize, pair.code) {
            return nil
        }
        if isKnownLatin(word.pyLower, ctx) { return nil }
        let swapped = word.pyChars.map { layout.toUS[$0] ?? $0 }.joined()
        if swapped == word { return nil }
        if ctx.excluded(word, bucket: pair.code) { return nil }
        guard isRealEnglishWord(swapped), plausibleEnglishCase(swapped) else { return nil }
        return swapped
    }

    func meantForeign(_ pair: LatinPair, _ word: String, _ layout: Layout,
                      _ ctx: PolicyContext) -> String? {
        if isKnownLatin(word.pyLower, ctx) { return nil }
        if !word.unicodeScalars.contains(where: \.pyIsAlpha) { return nil }
        let swapped = word.pyChars.map { layout.toForeign[$0] ?? $0 }.joined()
        if swapped == word { return nil }
        if swapped.pyCount < pair.minLen && !pair.shortAllow.contains(swapped.pyLower) {
            return nil
        }
        if ctx.excluded(word, bucket: pair.code) { return nil }
        if !plausibleEnglishCase(swapped) { return nil }
        if ctx.speller.knows(swapped, pair.code) { return swapped }
        let capitalized = swapped.pyCapitalize
        if ctx.speller.knows(capitalized, pair.code) { return capitalized }
        return nil
    }
}
