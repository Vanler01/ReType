import AppKit
import RetypeCore
import RetypeMac

/// main.py's glue: the event tap, keystroke injection, the stores, polling,
/// and carrying out what the Engine asks for.
final class Daemon {
    static let synthMark: Int64 = 0x454E_5448            // "ENTH", as main._SYNTH_MARK
    static let pollSeconds: TimeInterval = 5
    /// A tap callback slower than this is counted (never what was typed).
    static let slowCallbackMs = 50

    let dataDir: URL
    let history: HistoryStore
    let tracker: TrackerStore
    let personal: PersonalStore
    let speller = LiveSpeller()
    var engine: Engine
    var settingsFile: SettingsFile
    private var settingsMtime: Double = 0
    private var installed: Set<String> = []
    private var enabledPairs: [String] = []
    private var paused = false
    /// RETYPE_SMOKE: no permission prompt.
    var smoke = false
    private(set) lazy var tapHost = TapHost(
        handler: { [unowned self] in self.handle($0, $1) },
        onMouseDown: { [unowned self] in
            // A click outside the number popup closes it; one on it picks a line.
            if self.numberPanel.visible && !self.numberPanel.frame.contains(NSEvent.mouseLocation) {
                self.closeNumbers()
            }
            let env = self.environment()
            self.perform(self.engine.handle(.mouseDown, env).1, env)
        },
        onStateChange: { [unowned self] up in
            self.statusBar.set(up ? (self.paused ? .paused : .running) : .noPermission)
            if !up {
                // The taps are gone: nothing may stay pending or on screen.
                self.perform(self.engine.cancelPending(), self.environment())
                self.overlay.hide()
                self.closeNumbers()
            }
        })
    private var slowCallbacks = 0
    private var slowMaxMs = 0
    private var watcher: InputSource.Watcher?
    let overlay = Overlay()
    let numberPanel = NumberPanel()
    /// The number on the popup (typed or selected), only while it is open.
    private var numberValue: String?
    private var numberFinancial = false
    let statusBar = StatusBar()
    lazy var window: SwapWindow = makeWindow()

    init(dataDir: URL) {
        self.dataDir = dataDir
        history = HistoryStore(url: dataDir.appendingPathComponent("history.json"))
        tracker = TrackerStore(url: dataDir.appendingPathComponent("user_learned.json"))
        personal = PersonalStore(url: dataDir.appendingPathComponent("personal_dict.json"))
        settingsFile = SettingsFile(url: dataDir.appendingPathComponent("settings.json"))
        let context = PolicyContext(
            speller: speller,
            enCached: loadEnInternetCache(dataDir.appendingPathComponent("en_internet.txt")))
        engine = Engine(decider: Decider(), context: context)
        applySettings()
    }

    private var settingsURL: URL { dataDir.appendingPathComponent("settings.json") }

    // ── state from files ────────────────────────────────────────────────────

    /// main._refresh_external: CLI edits, and layouts added to the input menu.
    func refreshExternal() {
        if personal.reloadIfChanged() { Log.info("personal dictionary reloaded") }
        let stamp = JSONStore.mtime(settingsURL)
        let nowInstalled = InputSource.enabled()
        if stamp != settingsMtime || nowInstalled != installed {
            settingsMtime = stamp
            installed = nowInstalled
            settingsFile = SettingsFile(url: settingsURL)
            applySettings()
        }
        syncContext()
        recomputeLayout()
    }

    private func applySettings() {
        let decider = engine.decider
        let pairs = decider.pairsOn(enabled: settingsFile.enabledPairs,
                                    disabled: settingsFile.disabledPairs, installed: installed)
        if pairs != enabledPairs {
            enabledPairs = pairs
            Log.info("pairs: \(pairs.count) enabled beyond en-th")
        }
        let langs = decider.effectiveLangs(settingsFile.languages, enabledPairs: enabledPairs)
        if langs != engine.context.langs {
            engine.context.langs = langs
            speller.forget()
            tapHost.suspended { speller.warmUp(langs: langs) }
            Log.info("languages: \(langs.count) turned on")
        }
        engine.settings = Engine.Settings(acceptKey: settingsFile.acceptKey,
                                          dismissBackspace: settingsFile.dismissBackspace,
                                          historyEnabled: settingsFile.historyEnabled,
                                          numbersHotkey: settingsFile.numberHotkey ?? .numbersDefault)
    }

    /// The policies read the tracker and the personal words live in Python.
    private func syncContext() {
        engine.context.personal = personal.index
        engine.context.exclusions = tracker.allExclusions
    }

    func recomputeLayout() {
        engine.decider.recompute(source: InputSource.current(), enabledPairs: enabledPairs)
    }

    // ── the tap ─────────────────────────────────────────────────────────────

    func start() {
        Singleton.claim(dataDir: dataDir)
        refreshExternal()
        statusBar.onPause = { [weak self] in self?.setPaused($0) }
        statusBar.onOpen = { [weak self] in self?.window.show($0) }
        statusBar.onQuit = { [weak self] in self?.quit() }
        numberPanel.onPick = { [weak self] _ in self?.pickNumber() }
        // Switching apps (also by gesture, with no click or key) forgets the digits.
        NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didActivateApplicationNotification, object: nil, queue: .main
        ) { [weak self] _ in
            self?.engine.forgetDigits()
            self?.closeNumbers()
        }
        watcher = InputSource.Watcher { [weak self] in self?.recomputeLayout() }
        // Warm the dictionaries before any key waits on them.
        speller.warmUp(langs: engine.context.langs)
        // RETYPE_SMOKE_STALE_NO (smoke only): this process's own answer stays "no", as after a
        // grant made while it runs; the fresh check must still bring the taps up.
        let staleNo = smoke && ProcessInfo.processInfo.environment["RETYPE_SMOKE_STALE_NO"] != nil
        // RETYPE_SMOKE_REMOVED (smoke only): the fresh check says "no" while this process
        // still says "yes", as after a removal (−); the taps must come down.
        let removed = smoke && ProcessInfo.processInfo.environment["RETYPE_SMOKE_REMOVED"] != nil
        tapHost.start(probe: staleNo ? { .denied } : Accessibility.probe,
                      freshProbe: removed ? { false } : { Accessibility.freshProbe() })
        if !tapHost.installed {
            let granted = Accessibility.probe().ok
            Log.warning(granted
                ? "event taps not up yet — retrying"
                : "event taps not up yet — waiting for Accessibility")
            statusBar.set(.noPermission)
            if !smoke && !granted { Accessibility.requestTrust() }
        }
        Timer.scheduledTimer(withTimeInterval: Self.pollSeconds, repeats: true) { [weak self] _ in
            self?.refreshExternal()
            self?.history.flush()
            self?.logSlowCallbacks()
        }
        Updater.runIfDue(dataDir: dataDir) { [weak self] in
            guard let self else { return }
            self.engine.context.enCached =
                loadEnInternetCache(self.dataDir.appendingPathComponent("en_internet.txt"))
        }
        Log.info("running (Swift) — personal dictionary: \(personal.entries.count) words · "
                 + "history: \(history.entries.count) entries")
    }

    private func logSlowCallbacks() {
        guard slowCallbacks > 0 else { return }
        Log.warning("slow tap callbacks: \(slowCallbacks) (max \(slowMaxMs) ms)")
        slowCallbacks = 0
        slowMaxMs = 0
    }

    fileprivate func handle(_ type: CGEventType, _ event: CGEvent) -> Unmanaged<CGEvent>? {
        let began = DispatchTime.now().uptimeNanoseconds
        defer {
            let ms = Int((DispatchTime.now().uptimeNanoseconds - began) / 1_000_000)
            if ms > Self.slowCallbackMs {
                slowCallbacks += 1
                slowMaxMs = max(slowMaxMs, ms)
            }
        }
        if numberPanel.visible, type == .keyDown,
           event.getIntegerValueField(.eventSourceUserData) != Self.synthMark,
           numberPanelKey(event) {
            return nil
        }
        let engineEvent: Engine.Event
        switch type {
        case .tapDisabledByTimeout, .tapDisabledByUserInput:
            // Our own tapEnable(false) echoes back here; only a real disable resets the engine.
            guard tapHost.tapDisabled() else { return Unmanaged.passUnretained(event) }
            engineEvent = .tapDisabled
        case .keyDown:
            let synthetic = event.getIntegerValueField(.eventSourceUserData) == Self.synthMark
            var length = 0
            var buffer = [UniChar](repeating: 0, count: 8)
            event.keyboardGetUnicodeString(maxStringLength: 8, actualStringLength: &length,
                                           unicodeString: &buffer)
            let chars = String(utf16CodeUnits: buffer, count: length)
            var flags: Engine.Flags = []
            if event.flags.contains(.maskCommand) { flags.insert(.command) }
            if event.flags.contains(.maskControl) { flags.insert(.control) }
            if event.flags.contains(.maskAlternate) { flags.insert(.option) }
            if event.flags.contains(.maskShift) { flags.insert(.shift) }
            engineEvent = .keyDown(keycode: Int(event.getIntegerValueField(.keyboardEventKeycode)),
                                   chars: chars, flags: flags, synthetic: synthetic)
        default:
            engineEvent = .other
        }
        let env = environment()
        let (pass, effects) = engine.handle(engineEvent, env)
        perform(effects, env)
        return pass ? Unmanaged.passUnretained(event) : nil
    }

    private func environment() -> Engine.Environment {
        let windowFocused = isWindowLoaded && window.focused
        return Engine.Environment(paused: paused, ownWindowFocused: windowFocused,
                                  inSecureContext: Accessibility.inSecureContext)
    }

    private var isWindowLoaded = false
    private func makeWindow() -> SwapWindow {
        isWindowLoaded = true
        let w = SwapWindow()
        w.entries = { [weak self] in self?.history.entries ?? [] }
        w.words = { [weak self] in self?.personal.entries ?? [] }
        w.addWord = { [weak self] word, force in
            guard let self else { return nil }
            let r = self.personal.add(word, force: force)
            self.syncContext()
            return r
        }
        w.removeWord = { [weak self] in self?.personal.remove($0); self?.syncContext() }
        w.neverSuggest = { [weak self] in self?.tracker.exclude($0, mode: $1); self?.syncContext() }
        w.clearHistory = { [weak self] in self?.history.clear() }
        w.numberChoices = { [weak self] in self?.numberChoices ?? [] }
        w.saveNumberChoices = { [weak self] list in
            guard let self else { return false }
            do {
                try SettingsFile.saveNumberLanguages(list, to: self.settingsURL)
                self.settingsFile.numberLanguages = list
                return true
            } catch {
                Log.warning("could not save number languages: \(error.localizedDescription)")
                return false
            }
        }
        w.numberHotkey = { [weak self] in self?.engine.settings.numbersHotkey ?? .numbersDefault }
        w.saveNumberHotkey = { [weak self] key in
            guard let self else { return false }
            do {
                try SettingsFile.saveNumberHotkey(key, to: self.settingsURL)
                self.settingsFile.numberHotkey = key
                self.engine.settings.numbersHotkey = key
                Log.info("numbers hotkey: \(key.name)")
                return true
            } catch {
                Log.warning("could not save numbers hotkey: \(error.localizedDescription)")
                return false
            }
        }
        return w
    }

    // ── effects ─────────────────────────────────────────────────────────────

    private func perform(_ effects: [Engine.Effect], _ env: Engine.Environment) {
        for effect in effects {
            switch effect {
            case .backspaces(let n, let erased):
                let front = NSWorkspace.shared.frontmostApplication?.bundleIdentifier
                Injector.backspaces(Erase.presses(erased, count: n, cluster: Erase.byCluster(front)))
            case .text(let t): Injector.text(t)
            case .showOverlay(let s):
                DispatchQueue.main.async { [weak self] in self?.showOverlay(s) }
            case .hideOverlay: overlay.hide()
            case .recordAccept(let w, let m): tracker.recordAccept(w, mode: m); syncContext()
            case .recordDismiss(let w, let m): tracker.recordDismiss(w, mode: m); syncContext()
            case .recordHistory(let t, let s, let m, let a):
                history.record(typed: t, suggested: s, mode: m, action: a)
            case .checkAccent(let word):
                DispatchQueue.main.async { [weak self] in
                    guard let self else { return }
                    let env = self.environment()
                    self.perform(self.engine.maybeAccent(word, env), env)
                }
            case .openHistory:
                DispatchQueue.main.async { [weak self] in self?.window.show(SwapWindow.history) }
            case .openNumbers(let typed):
                DispatchQueue.main.async { [weak self] in self?.openNumbers(typed: typed) }
            case .reenableTap:
                break  // TapHost decides whether the tap may come back
            case .refreshLayout:
                DispatchQueue.main.async { [weak self] in self?.recomputeLayout() }
            }
        }
    }

    /// main._show_overlay: still current, still not a password field.
    private func showOverlay(_ suggestion: String) {
        guard engine.overlayIsCurrent(suggestion) else { return }
        if Accessibility.inSecureContext() {
            perform(engine.cancelPending(), environment())
            return
        }
        let accept = engine.settings.acceptKey == "enter" ? "Enter" : "Space"
        let dismiss = engine.settings.dismissBackspace ? "Esc/BS" : "Esc"
        overlay.show(suggestion, hint: "\(accept)=accept  \(dismiss)=dismiss",
                     caret: Accessibility.caretRect())
    }

    // ── Ctrl+Opt+N: the number in words ────────────────────────────────────

    var numberChoices: [NumberWords.Choice] {
        settingsFile.numberLanguages
            ?? NumberWords.defaultChoices(preferred: Locale.preferredLanguages)
    }

    /// The selection if it is a number, else what was just typed. Nothing here
    /// is logged or written anywhere.
    func openNumbers(typed: String) {
        if Accessibility.inSecureContext() { return }
        openNumbers(typed: typed, selection: Accessibility.selectedText(secureChecked: true))
    }

    /// Smoke runs call this directly with a made-up selection.
    func openNumbers(typed: String, selection: String?) {
        let candidates = [selection, typed].compactMap { $0 }
            .filter { $0.count <= 64 }.map(NumberWords.typedValue)
        numberValue = candidates.first { NumberWords.parse($0) != nil }
        numberFinancial = false
        showNumbers(keepPlace: false)
    }

    private func showNumbers(keepPlace: Bool) {
        let choices = numberChoices
        let rows = numberValue.map {
            NumberWords.readings($0, choices, financial: numberFinancial)
        } ?? []
        let note: String
        if numberValue == nil {
            note = "No number — type or select one, then \(engine.settings.numbersHotkey.name)"
        } else if !choices.contains(where: \.on) {
            note = "No language is on — menu: Number Languages…"
        } else {
            note = "Too long to read"
        }
        let header = numberValue.map {
            "\($0)  ·  \(numberFinancial ? "baht" : "number")  ·  ↑↓ Enter copy  ·  "
                + "Tab \(numberFinancial ? "number" : "baht")  ·  Esc"
        } ?? "Numbers  ·  Esc"
        numberPanel.show(header: header, rows: rows, note: note,
                         caret: keepPlace ? nil : Accessibility.caretRect(), keepPlace: keepPlace)
    }

    /// A key while the number popup is up; true = it was the popup's (swallowed).
    /// Any other key closes the popup and goes on as usual.
    private func numberPanelKey(_ event: CGEvent) -> Bool {
        let kc = Int(event.getIntegerValueField(.keyboardEventKeycode))
        let f = event.flags
        let mods = f.contains(.maskCommand) || f.contains(.maskControl) || f.contains(.maskAlternate)
        let ctrlOpt = f.contains(.maskControl) && f.contains(.maskAlternate)
            && !f.contains(.maskCommand)
        if numberValue == nil {                 // only a note: Return etc. are the app's
            if kc == 53 && !mods { closeNumbers(); return true }
            closeNumbers()
            return false
        }
        switch kc {
        case 126 where !mods: numberPanel.move(-1)                  // ↑
        case 125 where !mods: numberPanel.move(1)                   // ↓
        case 36 where !mods, 76 where !mods: pickNumber()           // Return, Enter
        case 48 where !mods, 3 where ctrlOpt:                       // Tab, Ctrl+Opt+F
            numberFinancial.toggle()
            if numberValue != nil { showNumbers(keepPlace: true) }
        case 53 where !mods: closeNumbers()                         // Esc
        default:
            closeNumbers()
            return false
        }
        return true
    }

    /// Tab, for smoke snapshots of baht mode.
    func toggleNumbersFinancialForSmoke() {
        numberFinancial.toggle()
        showNumbers(keepPlace: true)
    }

    /// Copies the chosen reading (without its tag) and closes the popup.
    private func pickNumber() {
        if let text = numberPanel.selectedText {
            NSPasteboard.general.clearContents()
            NSPasteboard.general.setString(text, forType: .string)
        }
        closeNumbers()
    }

    func closeNumbers() {
        numberPanel.hide()
        numberValue = nil
    }

    func setPaused(_ value: Bool) {
        paused = value
        if value {
            perform(engine.pause(), environment())
            closeNumbers()
        } else {
            recomputeLayout()
        }
        Log.info("suggestions \(value ? "paused" : "resumed")")
    }

    /// Counts and states only — nothing the user typed.
    func smokeReport() -> String {
        let active = engine.decider.activePairs.map(\.id)
        let probe = engine.decider.decide("c]t", switchIndex: 0, mode: "en", engine.context)
        return "smoke: tap=\(tapHost.installed) trusted=\(Accessibility.trusted) "
            + "source=\(engine.decider.activeSource ?? "-") pairs_on=\(enabledPairs) "
            + "active_pairs=\(active) langs=\(engine.context.langs) "
            + "personal=\(personal.entries.count) history=\(history.entries.count) "
            + "probe=\(probe?.suggestion ?? "-")"
    }

    func quit() {
        tapHost.stop()
        history.flush()
        Singleton.release(dataDir: dataDir)
    }
}

/// main._post_backspaces / _post_text: tagged so the tap passes them straight through.
enum Injector {
    private static func source() -> CGEventSource? {
        let src = CGEventSource(stateID: .hidSystemState)
        src?.userData = Daemon.synthMark
        return src
    }

    static func backspaces(_ n: Int) {
        guard n > 0, let src = source() else { return }
        for _ in 0..<n {
            CGEvent(keyboardEventSource: src, virtualKey: 51, keyDown: true)?.post(tap: .cghidEventTap)
            CGEvent(keyboardEventSource: src, virtualKey: 51, keyDown: false)?.post(tap: .cghidEventTap)
        }
    }

    static func text(_ text: String) {
        guard let src = source() else { return }
        for scalar in text.unicodeScalars {
            let units = Array(String(scalar).utf16)
            for down in [true, false] {
                let event = CGEvent(keyboardEventSource: src, virtualKey: 0, keyDown: down)
                event?.keyboardSetUnicodeString(stringLength: units.count, unicodeString: units)
                event?.post(tap: .cghidEventTap)
            }
        }
    }
}
