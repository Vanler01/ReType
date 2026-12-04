import Foundation

/// The key state machine — main._callback, _accept, _dismiss, _cancel_pending,
/// _resync_run and _maybe_accent — as a value type with no system calls.
/// The app feeds it events and carries out the effects it returns, in order,
/// before forwarding (or swallowing) the event; the tests do the same against
/// golden/typing.jsonl.
public struct Engine {
    // Key codes (US ANSI) — main._KC_*.
    public static let kcSpace = 49, kcEscape = 53, kcBackspace = 51
    public static let kcReturn = 36, kcTab = 48, kcH = 4, kcN = 45, kcF = 3
    /// The digits kept for Ctrl+Opt+N (a number is at most this long when typed).
    static let maxDigits = 40

    /// Suggestions recorded under this mode are accent offers, not swaps.
    public static let accentMode = "accent"
    static let accentMinLen = 4

    public struct Settings: Sendable {
        public var acceptKey: String = "space"      // "space" | "enter"
        public var dismissBackspace: Bool = false
        public var historyEnabled: Bool = true
        /// Opens the numbers popup (Ctrl+Opt+N unless changed in Number Languages…).
        public var numbersHotkey: Hotkey = .numbersDefault
        public init(acceptKey: String = "space", dismissBackspace: Bool = false,
                    historyEnabled: Bool = true, numbersHotkey: Hotkey = .numbersDefault) {
            self.acceptKey = acceptKey
            self.dismissBackspace = dismissBackspace
            self.historyEnabled = historyEnabled
            self.numbersHotkey = numbersHotkey
        }
    }

    public struct Flags: OptionSet, Sendable {
        public let rawValue: Int
        public init(rawValue: Int) { self.rawValue = rawValue }
        public static let command = Flags(rawValue: 1)
        public static let control = Flags(rawValue: 2)
        public static let option = Flags(rawValue: 4)
        /// Only hotkeys look at Shift; typing ignores it (chars already carry it).
        public static let shift = Flags(rawValue: 8)
    }

    public enum Event: Sendable {
        case keyDown(keycode: Int, chars: String, flags: Flags, synthetic: Bool)
        case mouseDown
        case tapDisabled
        case other
    }

    /// What the host must do, in this order, before it forwards or drops the key.
    public enum Effect: Equatable, Sendable {
        /// n code points, which were `erased` (the host turns them into presses: Erase).
        case backspaces(Int, erased: String)
        case text(String)
        case showOverlay(String)
        case hideOverlay
        case recordAccept(word: String, mode: String)
        case recordDismiss(word: String, mode: String)
        case recordHistory(typed: String, suggested: String, mode: String, action: String)
        /// Offer an accent for this word once the key is through (run loop).
        case checkAccent(String)
        case openHistory
        /// The numbers hotkey (Ctrl+Opt+N by default): read a number in words; `typed` is the run just typed.
        case openNumbers(typed: String)
        case reenableTap
        case refreshLayout
    }

    /// What the guards need from the system, asked only when reached (the
    /// secure-field check is Accessibility IPC).
    public struct Environment {
        public var paused: Bool
        public var ownWindowFocused: Bool
        public var inSecureContext: () -> Bool
        public init(paused: Bool = false, ownWindowFocused: Bool = false,
                    inSecureContext: @escaping () -> Bool = { false }) {
            self.paused = paused
            self.ownWindowFocused = ownWindowFocused
            self.inSecureContext = inSecureContext
        }
    }

    public var decider: Decider
    public var context: PolicyContext
    public var settings: Settings

    // main.py's module state
    public private(set) var buffer: [String] = []
    var bufferMode = ""
    var switchIndex = 0
    var gluedToLetter = false
    public private(set) var suggestion: String?
    var wordLength = 0
    var triggerLastChar = ""
    var triggerWord = ""
    var triggerMode = ""
    public private(set) var awaitingConfirm = false
    /// The number being typed (digits, one point, commas, a leading minus), for
    /// Ctrl+Opt+N. Held in memory only, like `buffer`; never logged or stored.
    public private(set) var digits = ""
    var justDismissed = false

    public init(decider: Decider, context: PolicyContext, settings: Settings = Settings()) {
        self.decider = decider
        self.context = context
        self.settings = settings
    }

    // ── helpers ──────────────────────────────────────────────────────────────

    static func script(_ ch: String) -> String {
        (ch.unicodeScalars.first?.isThai ?? false) ? "thai" : "en"
    }

    private mutating func clearBuffer() {
        buffer.removeAll(); bufferMode = ""; gluedToLetter = false; switchIndex = 0
    }

    /// Keeps `digits` in step with a key that goes on to the app.
    private mutating func trackDigits(_ keycode: Int, _ chars: String) {
        if keycode == Self.kcBackspace {
            if !digits.isEmpty { digits.removeLast() }
            return
        }
        guard keycode != Self.kcSpace, keycode != Self.kcReturn, keycode != Self.kcTab,
              keycode != Self.kcEscape, let ch = chars.unicodeScalars.first,
              chars.unicodeScalars.count == 1 else { digits = ""; return }
        let isDigit = ("0"..."9").contains(ch) || ("\u{0E50}"..."\u{0E59}").contains(ch)
        if isDigit || ch == "." || ch == "," || (ch == "-" && digits.isEmpty) {
            digits.unicodeScalars.append(ch)
            if digits.count > Self.maxDigits { digits.removeFirst(digits.count - Self.maxDigits) }
        } else if ch == "-" {
            digits = ""                         // 2024-12-03, 5-3: not a minus sign
        } else {
            digits = ""
        }
    }

    private mutating func clearSuggestion() {
        suggestion = nil; wordLength = 0; triggerLastChar = ""
        triggerWord = ""; triggerMode = ""
    }

    private func history(_ typed: String, _ suggested: String, _ mode: String,
                         _ action: String) -> [Effect] {
        // history.record ignores an empty word or suggestion.
        guard settings.historyEnabled, !typed.isEmpty, !suggested.isEmpty else { return [] }
        return [.recordHistory(typed: typed, suggested: suggested, mode: mode, action: action)]
    }

    /// main._cancel_pending: forget the word and any open suggestion, silently.
    public mutating func cancelPending() -> [Effect] {
        clearBuffer()
        digits = ""
        guard awaitingConfirm else { return [] }
        awaitingConfirm = false
        clearSuggestion()
        return [.hideOverlay]
    }

    /// main._accept.
    mutating func accept() -> [Effect] {
        guard let text = suggestion, !text.isEmpty else { return [] }
        let n = wordLength
        let (w, m) = (triggerWord, triggerMode)
        let writesSpaces = m == Self.accentMode
            ? true : (decider.lexicon.tables.outputWritesSpaces[m] ?? true)
        let gap = gluedToLetter && writesSpaces ? " " : ""
        let trailing = writesSpaces ? " " : ""
        buffer.removeAll(); bufferMode = ""
        clearSuggestion()
        awaitingConfirm = false; gluedToLetter = false
        var effects: [Effect] = [.hideOverlay]
        if !w.isEmpty {
            if m != Self.accentMode { effects.append(.recordAccept(word: w, mode: m)) }
            effects += history(w, text, m, "accepted")
        }
        effects.append(.backspaces(n, erased: m == Self.accentMode ? w + " " : w))
        effects.append(.text(gap + text + trailing))
        return effects
    }

    /// main._dismiss.
    mutating func dismiss() -> [Effect] {
        let (w, m) = (triggerWord, triggerMode)
        let offered = suggestion ?? ""
        clearSuggestion()
        awaitingConfirm = false
        justDismissed = true
        gluedToLetter = false
        var effects: [Effect] = []
        if !w.isEmpty {
            if m != Self.accentMode { effects.append(.recordDismiss(word: w, mode: m)) }
            effects += history(w, offered, m, "dismissed")
        }
        effects.append(.hideOverlay)
        return effects
    }

    /// main._resync_run: which script run the buffer ends with, after a backspace.
    private mutating func resyncRun() {
        guard let last = buffer.last else { bufferMode = ""; switchIndex = 0; return }
        bufferMode = Self.script(last)
        var start = buffer.count - 1
        while start > 0 && Self.script(buffer[start - 1]) == bufferMode { start -= 1 }
        switchIndex = start
        gluedToLetter = start > 0
    }

    // ── the callback ─────────────────────────────────────────────────────────

    /// Returns whether the event goes on to the app, and what to do first.
    public mutating func handle(_ event: Event, _ env: Environment) -> (pass: Bool, effects: [Effect]) {
        if case .tapDisabled = event {
            return (true, [.reenableTap] + cancelPending() + [.refreshLayout])
        }
        if env.paused { return (true, []) }
        if env.ownWindowFocused { return (true, cancelPending()) }
        if case .mouseDown = event { return (true, cancelPending()) }
        guard case let .keyDown(keycode, chars, flags, synthetic) = event else { return (true, []) }
        if synthetic { return (true, []) }
        if env.inSecureContext() { return (true, cancelPending()) }

        if keycode == Self.kcH && flags.contains(.control) && flags.contains(.option)
            && !flags.contains(.command) {
            return (false, [.openHistory])
        }
        if settings.numbersHotkey.matches(keycode: keycode, flags: flags) {
            let effects = awaitingConfirm ? dismiss() : []
            return (false, effects + [.openNumbers(typed: digits)])
        }
        if !flags.isDisjoint(with: [.command, .control, .option]) {
            var effects: [Effect] = []
            if awaitingConfirm { effects = dismiss() }
            clearBuffer()
            digits = ""
            return (true, effects)
        }
        trackDigits(keycode, chars)

        // ── popup visible ──
        if awaitingConfirm {
            if (keycode == Self.kcSpace && settings.acceptKey == "space")
                || (keycode == Self.kcReturn && settings.acceptKey == "enter") {
                return (false, accept())
            }
            if keycode == Self.kcEscape { return (false, dismiss()) }
            if keycode == Self.kcBackspace {
                if settings.dismissBackspace {
                    let last = triggerLastChar
                    var effects = dismiss()
                    if !last.isEmpty { effects.append(.text(last)) }
                    return (true, effects)
                }
                return (true, dismiss())
            }
            let effects = dismiss()
            clearBuffer()
            return (true, effects)
        }

        // ── normal mode ──
        if keycode == Self.kcSpace {
            if justDismissed {
                justDismissed = false
                clearBuffer()
                return (true, [])
            }
            let run = buffer.joined()
            let switchAtSpace = switchIndex
            let decision = decider.decide(run, switchIndex: switchIndex, mode: bufferMode, context)
            buffer.removeAll(); bufferMode = ""; switchIndex = 0
            if let decision {
                if decision.word.pyCount == run.pyCount && switchAtSpace > 0 {
                    gluedToLetter = false
                }
                suggestion = decision.suggestion
                wordLength = decision.word.pyCount
                triggerLastChar = decision.word.pyChars.last ?? ""
                triggerWord = decision.word
                triggerMode = decision.recordMode
                awaitingConfirm = true
                return (false, [.showOverlay(decision.suggestion)])
            }
            gluedToLetter = false
            var effects: [Effect] = []
            if !context.langs.isEmpty && run.pyCount >= Self.accentMinLen
                && run.pyIsASCII && run.pyIsAlpha {
                effects.append(.checkAccent(run))
            }
            return (true, effects)
        }
        if keycode == Self.kcBackspace {
            if !buffer.isEmpty {
                buffer.removeLast()
                resyncRun()
            } else {
                gluedToLetter = false
            }
            return (true, [])
        }
        if keycode == Self.kcReturn || keycode == Self.kcEscape || keycode == Self.kcTab {
            clearBuffer()
            return (true, [])
        }

        // ── accumulate ──
        guard let ch = chars.pyChars.first else { return (true, []) }
        let isThai = ch.unicodeScalars.first?.isThai ?? false
        let isEn = decider.lexicon.tables.enToThai[ch] != nil
        let isExtra = decider.activeExtraChars.contains(ch)
        if isThai || isEn || isExtra {
            justDismissed = false
            let script = Self.script(ch)
            if buffer.isEmpty {
                switchIndex = 0
                gluedToLetter = false
            } else if script != bufferMode {
                switchIndex = buffer.count
                gluedToLetter = true
            }
            buffer.append(ch)
            bufferMode = script
            if buffer.count > Mixed.maxRun {
                let dropped = buffer.count - Mixed.maxRun
                buffer.removeFirst(dropped)
                switchIndex = max(0, switchIndex - dropped)
            }
        } else {
            clearBuffer()
        }
        return (true, [])
    }

    /// main._maybe_accent — on the run loop, after the space went through.
    /// Returns the overlay to show, if an accent was found.
    public mutating func maybeAccent(_ word: String, _ env: Environment) -> [Effect] {
        if awaitingConfirm || !buffer.isEmpty || env.paused { return [] }
        if env.ownWindowFocused || env.inSecureContext() { return [] }
        // An English word is spelled right in English: French or German being
        // on must not turn "thai" into "thaï" (v0.7.4, main._maybe_accent).
        if decider.lexicon.isEnglishWord(word) { return [] }
        for lang in context.langs {
            guard let accented = context.speller.accented(word, lang),
                  !accented.isEmpty else { continue }
            suggestion = accented
            wordLength = word.pyCount + 1
            triggerLastChar = word.pyChars.last ?? ""
            triggerWord = word
            triggerMode = Self.accentMode
            awaitingConfirm = true
            return [.showOverlay(accented)]
        }
        return []
    }

    /// Whether a .showOverlay for `text` is still current (main._show_overlay's
    /// first check — the user may have answered it already).
    public func overlayIsCurrent(_ text: String) -> Bool {
        awaitingConfirm && suggestion == text
    }

    /// Another app came to the front: a number typed in the last one is not
    /// offered here.
    public mutating func forgetDigits() { digits = "" }

    /// Pausing drops the current word and any open popup (main.set_paused).
    public mutating func pause() -> [Effect] { cancelPending() }
}
