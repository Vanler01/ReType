import Foundation

/// Which layout pairs are live, and what to offer for a run of keys —
/// main._recompute_active_pair, main._get_suggestion and main._decide.
public struct Decider {
    public let policies: Policies
    var lexicon: Lexicon { policies.lexicon }
    var tables: Tables { lexicon.tables }

    public private(set) var activeSource: String?
    public private(set) var activePairs: [LatinPair] = []
    /// The foreign Latin layout that is active, whether or not its pair is on.
    public private(set) var activeLayout: Layout?
    /// Where muscle memory comes from once the user is back on US/ABC.
    public private(set) var lastForeignSource: String?
    /// What the buffer must keep beyond Kedmanee's own keys.
    public private(set) var activeExtraChars: Set<String> = []

    public init(policies: Policies = Policies()) { self.policies = policies }

    /// main._pairs_on: turned on by hand, or by the layout being in the input
    /// menu — unless turned off by hand.
    public func pairsOn(enabled: [String], disabled: [String],
                        installed: Set<String>) -> [String] {
        var on = enabled.filter { !disabled.contains($0) }
        for pair in tables.latinPairs where !on.contains(pair.id) && !disabled.contains(pair.id) {
            if !pair.sources.isDisjoint(with: installed) { on.append(pair.id) }
        }
        return on
    }

    /// main._effective_langs: named languages, then the ones enabled pairs imply.
    public func effectiveLangs(_ langs: [String], enabledPairs: [String]) -> [String] {
        var out = langs
        for pair in tables.latinPairs where enabledPairs.contains(pair.id)
            && !out.contains(pair.code) {
            out.append(pair.code)
        }
        return out
    }

    /// main._recompute_active_pair.
    public mutating func recompute(source: String?, enabledPairs: [String]) {
        activeSource = source
        var latin = tables.latinPairs.filter { enabledPairs.contains($0.id) }
        let own = latin.filter { pair in source.map { pair.sources.contains($0) } ?? false }
        activeLayout = tables.latinPairs.lazy.compactMap { $0.layout(for: source) }.first
        if activeLayout != nil { lastForeignSource = source }
        if let first = own.first {
            activePairs = [first]
        } else if let source, tables.enSources.contains(source) {
            let last = lastForeignSource
            latin = stableSorted(latin) { a, b in
                let aFirst = last.map { a.sources.contains($0) } ?? false
                let bFirst = last.map { b.sources.contains($0) } ?? false
                return aFirst && !bFirst
            }
            activePairs = latin
        } else {
            activePairs = []
        }
        var extra = Set<String>()
        for pair in activePairs { extra.formUnion(pair.extraChars) }
        if let layout = activeLayout { extra.formUnion(tables.thaiKeyChars[layout.name] ?? []) }
        activeExtraChars = extra
    }

    /// Restore the muscle-memory source (tests, and the daemon at start).
    public mutating func setLastForeignSource(_ source: String?) { lastForeignSource = source }

    /// main._get_suggestion: en-th, reading keys through a foreign layout.
    public func enThSuggestion(_ word: String, mode: String, _ ctx: PolicyContext) -> String? {
        if mode == "en", let layout = activeLayout {
            let keys = lexicon.toUSKeys(word, layout: layout.name)
            return policies.enTh(keys, mode: mode, ctx, typed: word)
        }
        return policies.enTh(word, mode: mode, ctx)
    }

    public struct Decision: Equatable, Sendable {
        public let suggestion: String
        /// What it replaces — the tail, or the whole run for a mixed reading.
        public let word: String
        /// The direction it is recorded under: "en", "thai", "de", "fr", "it".
        public let recordMode: String
    }

    /// main._decide.
    public func decide(_ run: String, switchIndex: Int, mode: String,
                       _ ctx: PolicyContext) -> Decision? {
        let tail = run.pySuffix(from: switchIndex)
        var plain = enThSuggestion(tail, mode: mode, ctx)
        var recordMode = mode
        var latinHit = false
        if plain == nil && mode == "en" {
            for pair in activePairs {
                if let hit = policies.latin(pair, tail, activeSource: activeSource,
                                            preferredSource: lastForeignSource, ctx) {
                    plain = hit
                    recordMode = pair.code
                    latinHit = true
                    break
                }
            }
        }
        if switchIndex <= 0 || latinHit || activeLayout != nil {
            return plain.map { Decision(suggestion: $0, word: tail, recordMode: recordMode) }
        }
        if let candidate = Mixed.best(run, personalLatin: ctx.personal.latinWords,
                                      personalThai: ctx.personal.thaiWords, lexicon: lexicon) {
            let floor = plain != nil ? Mixed.plainScore(tail) : 0.0
            if candidate.score >= floor + tables.mixedMargin {
                return Decision(suggestion: candidate.text, word: run,
                                recordMode: candidate.lang == Mixed.en ? "thai" : "en")
            }
        }
        return plain.map { Decision(suggestion: $0, word: tail, recordMode: recordMode) }
    }
}
