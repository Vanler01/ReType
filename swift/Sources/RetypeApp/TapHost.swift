import AppKit
import ApplicationServices
import RetypeCore

/// Owns the two event taps and carries out what `TapGuard` decides. Revoking
/// Accessibility while an *active* tap exists froze input system-wide, so:
/// only `keyDown` rides the active tap, mouse clicks go to a listen-only one,
/// and both are torn down at the first sign that access changed.
/// All of it runs on the main run loop.
final class TapHost {
    static let probeInterval: TimeInterval = 1
    /// After launch, access is only ever judged by a new process (`freshProbe`), this
    /// often in 1 s ticks: this process's own answer is frozen at whatever it was when it
    /// started — still "yes" after a removal (−), still "no" after a grant (both seen
    /// 11 Oct 2026). The accessibility notification stays the fast path for a removal.
    static let freshTicksInstalled = 5
    static let freshTicksWaiting = 2
    private static let accessibilityNotification = "com.apple.accessibility.api"

    private let handler: (CGEventType, CGEvent) -> Unmanaged<CGEvent>?
    private let onMouseDown: () -> Void
    private let onStateChange: (Bool) -> Void
    private var guardState = TapGuard()
    private var probe: () -> TapAccess = Accessibility.probe
    private var freshProbe: () -> Bool? = { Accessibility.freshProbe() }
    private var fresh = FreshGate()
    /// Ticks since the last fresh check was started.
    private var sinceCheck = 0
    private var freshCheckRunning = false
    private var keyTap: CFMachPort?
    private var keySource: CFRunLoopSource?
    private var mouseTap: CFMachPort?
    private var mouseSource: CFRunLoopSource?
    private var timer: Timer?
    private var observer: ChangeObserver?
    private var started = false
    /// Depth of `suspended` calls: the 1 s tick must not read a deliberately
    /// disabled key tap as a dead one.
    private var suspendDepth = 0
    /// Log a failed install once per failure streak; reset by a success.
    private var installFailureLogged = false
    /// The missing mouse tap is reported once per run.
    private var mouseUnavailableLogged = false

    init(handler: @escaping (CGEventType, CGEvent) -> Unmanaged<CGEvent>?,
         onMouseDown: @escaping () -> Void,
         onStateChange: @escaping (_ installed: Bool) -> Void) {
        self.handler = handler
        self.onMouseDown = onMouseDown
        self.onStateChange = onStateChange
    }

    var installed: Bool { guardState.installed }

    private var now: TimeInterval { ProcessInfo.processInfo.systemUptime }

    /// Probe now (a new process's own answer is current), install if allowed, start the
    /// 1 s timer and the com.apple.accessibility.api observer. Both probes are injectable.
    func start(probe: @escaping () -> TapAccess = Accessibility.probe,
               freshProbe: @escaping () -> Bool? = { Accessibility.freshProbe() }) {
        guard !started else { return }
        started = true
        self.probe = probe
        self.freshProbe = freshProbe
        let obs = ChangeObserver { [weak self] in
            guard let self else { return }
            self.fresh.didSeeChange()
            self.apply(self.guardState.onAccessibilityChanged(now: self.now), reason: "changed")
        }
        DistributedNotificationCenter.default().addObserver(
            obs, selector: #selector(ChangeObserver.fire),
            name: Notification.Name(Self.accessibilityNotification), object: nil,
            suspensionBehavior: .deliverImmediately)
        observer = obs
        apply(guardState.onProbe(probe(), now: now), reason: "revoked")
        let timer = Timer(timeInterval: Self.probeInterval, repeats: true) { [weak self] _ in
            guard let self else { return }
            self.checkKeyTapAlive()
            self.sinceCheck += 1
            let every = self.installed ? Self.freshTicksInstalled : Self.freshTicksWaiting
            if self.sinceCheck >= every { self.checkFreshAccess() }
        }
        RunLoop.main.add(timer, forMode: .common)
        self.timer = timer
    }

    /// Run `body` with the key tap disabled (events pass untouched), then re-enable.
    func suspended(_ body: () -> Void) {
        guard installed else { body(); return }
        suspendDepth += 1
        setEnabled(false)
        defer {
            suspendDepth -= 1
            if installed {
                // Known window: a removal during `body` is only acted on once its
                // notification (queued on this run loop) runs, right after this. Rare:
                // only a language change suspends the taps.
                setEnabled(true)
                checkFreshAccess()
            }
        }
        body()
    }

    /// Called by Daemon.handle for the key tap's .tapDisabledByTimeout /
    /// .tapDisabledByUserInput. Runs inside the tap callback. Returns false for
    /// an echo of our own `tapEnable(false)` (install, `suspended`): macOS
    /// reports those too, after the fact, and they must not count as disables.
    @discardableResult
    func tapDisabled() -> Bool {
        guard let keyTap, isRealDisable(keyTap) else { return false }
        keyTapDisabled(inCallback: true)
        return true
    }

    /// A disable is real only if the tap is still off when the event arrives
    /// and we are not holding it off ourselves.
    private func isRealDisable(_ tap: CFMachPort) -> Bool {
        suspendDepth == 0 && !CGEvent.tapIsEnabled(tap: tap)
    }

    /// Key-tap disable (reported, or noticed by the tick). A disable can be the first sign
    /// of a removal, and this process cannot tell (its own answer is frozen), so the active
    /// tap is never simply re-enabled: it comes down, and goes back in only on a fresh
    /// "yes". The burst rule still sets the cooldown hold for repeated disables.
    private func keyTapDisabled(inCallback: Bool) {
        let burst = guardState.onTapDisabled(.granted, now: now) == .teardown
        let reason = burst ? "disable-burst" : "disabled"
        if inCallback {
            // Never invalidate a port from inside its own callback.
            DispatchQueue.main.async { [weak self] in
                guard let self, self.installed else { return }
                self.apply(.teardown, reason: reason)
            }
        } else {
            apply(.teardown, reason: reason)
        }
    }

    /// The mouse tap was disabled: it is listen-only, so it never counts toward
    /// the burst. Re-enable it alone while access holds, and cancel any
    /// suggestion, since a click may have been missed.
    private func mouseTapDisabled() {
        guard let mouseTap, isRealDisable(mouseTap) else { return }
        // Listen-only: it cannot hold input back, so it may simply come back.
        if installed { CGEvent.tapEnable(tap: mouseTap, enable: true) }
        onMouseDown()
    }

    /// H6: macOS can disable a tap without telling the callback.
    private func checkKeyTapAlive() {
        guard installed, suspendDepth == 0, let keyTap,
              !CGEvent.tapIsEnabled(tap: keyTap) else { return }
        keyTapDisabled(inCallback: false)
    }

    /// Ask a new process, off the main thread (the key tap must not wait on it), then act
    /// on main: installed + "no" → tear down; waiting + "yes" → install (after any hold).
    /// `FreshGate` decides: out-of-date answers are dropped, no answer never takes taps
    /// down, and the in-process fallback is only used before any access change was seen.
    private func checkFreshAccess() {
        guard started, !freshCheckRunning else { return }
        freshCheckRunning = true
        sinceCheck = 0
        let freshProbe = self.freshProbe
        let startedAt = fresh.generation
        DispatchQueue.global(qos: .utility).async { [weak self] in
            let answer = freshProbe()
            DispatchQueue.main.async {
                guard let self else { return }
                self.freshCheckRunning = false
                guard self.started else { return }
                self.freshAnswer(answer, startedAt: startedAt)
            }
        }
    }

    private func freshAnswer(_ answer: Bool?, startedAt: Int) {
        switch fresh.onAnswer(answer, startedAt: startedAt, installed: installed) {
        case .none:
            break
        case .teardown:
            apply(guardState.onFreshProbeDenied(now: now), reason: "revoked (fresh check)")
        case .install:
            apply(guardState.onProbe(.granted, now: now), reason: "granted")
        case .hold:
            _ = guardState.onFreshProbeDenied(now: now)
        case .fallback:
            Log.warning("fresh access check unavailable — trusting this process's own")
            apply(guardState.onProbe(probe(), now: now), reason: "revoked")
        }
    }

    /// Quiet: no warning, no status-bar change (the app is going away).
    func stop() {
        timer?.invalidate()
        timer = nil
        if let observer { DistributedNotificationCenter.default().removeObserver(observer) }
        observer = nil
        tearDownTaps()
        guardState.didTeardown()
        fresh.didTeardown()
        freshCheckRunning = false
        started = false
    }

    // ── actions ─────────────────────────────────────────────────────────────

    private func apply(_ action: TapAction, reason: String) {
        switch action {
        case .none:
            break
        case .install:
            let ok = installTaps()
            if ok { fresh.didInstall() }
            guardState.didInstall(ok, now: now)
            if ok {
                installFailureLogged = false
                let mouse = mouseTap == nil ? "unavailable" : "listen-only"
                Log.info("event taps installed (key active, mouse \(mouse))")
                onStateChange(true)
            } else if !installFailureLogged {
                installFailureLogged = true
                Log.warning("event taps could not be created — will keep retrying")
            }
        case .teardown:
            tearDownTaps()
            guardState.didTeardown()
            fresh.didTeardown()
            sinceCheck = 0
            Log.warning("event taps torn down: \(reason)")
            onStateChange(false)
        case .reenable:
            if let keyTap { CGEvent.tapEnable(tap: keyTap, enable: true) }
            Log.info("event tap re-enabled after a disable")
        }
    }

    private func setEnabled(_ on: Bool) {
        if let keyTap { CGEvent.tapEnable(tap: keyTap, enable: on) }
        if let mouseTap { CGEvent.tapEnable(tap: mouseTap, enable: on) }
    }

    private func installTaps() -> Bool {
        // passUnretained is safe: the Daemon (a global in main.swift) owns this
        // TapHost for the life of the process, and stop() invalidates both ports.
        let refcon = Unmanaged.passUnretained(self).toOpaque()
        let keyMask = CGEventMask(1) << CGEventMask(CGEventType.keyDown.rawValue)
        let mouseTypes: [CGEventType] = [.leftMouseDown, .rightMouseDown, .otherMouseDown]
        let mouseMask = mouseTypes.reduce(CGEventMask(0)) { $0 | (1 << CGEventMask($1.rawValue)) }
        // Mouse first and optional: without it clicks just don't cancel a suggestion.
        if let mouse = CGEvent.tapCreate(
            tap: .cgSessionEventTap, place: .headInsertEventTap, options: .listenOnly,
            eventsOfInterest: mouseMask, callback: mouseTapCallback, userInfo: refcon) {
            mouseTap = mouse
        } else if !mouseUnavailableLogged {
            mouseUnavailableLogged = true
            Log.warning("mouse tap unavailable — clicks will not cancel a suggestion")
        }
        guard let key = CGEvent.tapCreate(
            tap: .cgSessionEventTap, place: .headInsertEventTap, options: .defaultTap,
            eventsOfInterest: keyMask, callback: keyTapCallback, userInfo: refcon)
        else {
            tearDownTaps()
            return false
        }
        // An active tap comes back enabled; keep it off until its source is on the run loop.
        CGEvent.tapEnable(tap: key, enable: false)
        keyTap = key
        let main = CFRunLoopGetMain()
        keySource = CFMachPortCreateRunLoopSource(nil, key, 0)
        if let keySource { CFRunLoopAddSource(main, keySource, .commonModes) }
        if let mouseTap {
            mouseSource = CFMachPortCreateRunLoopSource(nil, mouseTap, 0)
            if let mouseSource { CFRunLoopAddSource(main, mouseSource, .commonModes) }
        }
        setEnabled(true)
        return true
    }

    /// Disable → remove source → invalidate → drop. Safe twice, safe half-built.
    private func tearDownTaps() {
        let main = CFRunLoopGetMain()
        for (tap, source) in [(keyTap, keySource), (mouseTap, mouseSource)] {
            if let tap { CGEvent.tapEnable(tap: tap, enable: false) }
            if let source { CFRunLoopRemoveSource(main, source, .commonModes) }
            if let tap { CFMachPortInvalidate(tap) }
        }
        keyTap = nil
        keySource = nil
        mouseTap = nil
        mouseSource = nil
    }

    fileprivate func handleKey(_ type: CGEventType, _ event: CGEvent) -> Unmanaged<CGEvent>? {
        handler(type, event)
    }

    fileprivate func handleMouse(_ type: CGEventType) {
        switch type {
        case .tapDisabledByTimeout, .tapDisabledByUserInput: mouseTapDisabled()
        default: onMouseDown()
        }
    }
}

/// The selector-based API is the only one that takes a suspension behavior.
private final class ChangeObserver: NSObject {
    private let body: () -> Void
    init(_ body: @escaping () -> Void) { self.body = body }
    @objc func fire() { body() }
}

/// C callbacks: the taps run on the main run loop, so the host is only ever
/// touched from the main thread.
private func keyTapCallback(proxy: CGEventTapProxy, type: CGEventType, event: CGEvent,
                            refcon: UnsafeMutableRawPointer?) -> Unmanaged<CGEvent>? {
    guard let refcon else { return Unmanaged.passUnretained(event) }
    return Unmanaged<TapHost>.fromOpaque(refcon).takeUnretainedValue().handleKey(type, event)
}

private func mouseTapCallback(proxy: CGEventTapProxy, type: CGEventType, event: CGEvent,
                              refcon: UnsafeMutableRawPointer?) -> Unmanaged<CGEvent>? {
    if let refcon {
        Unmanaged<TapHost>.fromOpaque(refcon).takeUnretainedValue().handleMouse(type)
    }
    return Unmanaged.passUnretained(event)
}
