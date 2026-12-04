import Foundation

/// What the three access checks said on one probe (v0.7.5).
///
/// The host fills this from `CGPreflightListenEventAccess`,
/// `CGPreflightPostEventAccess` and `AXIsProcessTrusted`; RetypeCore only sees
/// the booleans, so the decision table below stays testable without Quartz.
public struct TapAccess: Equatable, Sendable {
    public var listen: Bool
    public var post: Bool
    public var trusted: Bool

    public init(listen: Bool, post: Bool, trusted: Bool) {
        self.listen = listen
        self.post = post
        self.trusted = trusted
    }

    /// Accessibility and post access gate the tap. `listen` (Input Monitoring) is
    /// not required: Retype is only ever granted Accessibility, so demanding it
    /// could keep the tap down forever while the menu says "needs Accessibility".
    public var ok: Bool { trusted && post }

    public static let granted = TapAccess(listen: true, post: true, trusted: true)
    public static let denied = TapAccess(listen: false, post: false, trusted: false)
}

/// What the host should do next with the event taps.
public enum TapAction: Equatable, Sendable {
    case none
    /// Create both taps, then call `didInstall(_:)`.
    case install
    /// Disable and invalidate both taps, remove sources, then call `didTeardown()`.
    case teardown
    /// `tapEnable(true)` on the key tap.
    case reenable
}

/// v0.7.5: decides when the event taps may exist.
///
/// Revoking Accessibility while an active tap is installed froze the whole
/// machine, so the host drops the taps at the first sign of change and only
/// reinstalls once a probe passes after a settle delay. Pure state machine:
/// time comes in as `now`, effects go out as `TapAction`. Never reads a clock.
public struct TapGuard: Sendable {
    /// `disableBurstLimit` disables within `disableBurstWindow` seconds is a burst.
    public static let disableBurstLimit = 3
    public static let disableBurstWindow: TimeInterval = 10
    /// Wait after an accessibility change notification before reinstalling.
    public static let settleDelay: TimeInterval = 2
    /// Wait after a burst teardown before reinstalling.
    public static let cooldown: TimeInterval = 30
    /// Longest wait between install retries (1, 2, 4 … seconds, then this).
    public static let maxBackoff: TimeInterval = 60
    /// Wait after a fresh (out-of-process) check said access is gone although
    /// this process still reads it as granted.
    public static let staleHold: TimeInterval = 5

    public private(set) var installed: Bool = false
    /// Consecutive failed installs; a failing probe does not reset it, a success does.
    public private(set) var installFailures: Int = 0
    private var holdUntil: TimeInterval = -.infinity
    private var disables: [TimeInterval] = []

    public init() {}

    /// A hold only ever grows; it never blocks a teardown, only an install.
    private mutating func hold(_ delay: TimeInterval, now: TimeInterval) {
        holdUntil = max(holdUntil, now + delay)
    }

    /// 1 s timer tick, and the start-up check.
    public mutating func onProbe(_ access: TapAccess, now: TimeInterval) -> TapAction {
        if installed { return access.ok ? .none : .teardown }
        return access.ok && now >= holdUntil ? .install : .none
    }

    /// The `com.apple.accessibility.api` distributed notification.
    public mutating func onAccessibilityChanged(now: TimeInterval) -> TapAction {
        hold(Self.settleDelay, now: now)
        return installed ? .teardown : .none
    }

    /// The tap reported tapDisabledByTimeout / tapDisabledByUserInput.
    public mutating func onTapDisabled(_ access: TapAccess, now: TimeInterval) -> TapAction {
        guard installed else { return .none }
        guard access.ok else { return .teardown }
        disables.removeAll { now - $0 >= Self.disableBurstWindow }
        disables.append(now)
        if disables.count >= Self.disableBurstLimit {
            hold(Self.cooldown, now: now)
            return .teardown
        }
        return .reenable
    }

    /// A fresh check in a new process said no while this process's own probe said yes:
    /// `AXIsProcessTrusted` is cached per process and stays true after the app is
    /// removed (−) from the Accessibility list. Tears down if installed; holds installs.
    public mutating func onFreshProbeDenied(now: TimeInterval) -> TapAction {
        hold(Self.staleHold, now: now)
        return installed ? .teardown : .none
    }

    /// Host reports the result of an `.install`. A failure backs off exponentially so a
    /// tap that cannot be created is not retried (and logged) every second.
    public mutating func didInstall(_ ok: Bool, now: TimeInterval) {
        installed = ok
        if ok {
            installFailures = 0
        } else {
            installFailures += 1
            hold(min(Self.maxBackoff, pow(2, Double(installFailures - 1))), now: now)
        }
    }

    /// Host reports a `.teardown` finished. Keeps any hold; forgets the disables.
    public mutating func didTeardown() {
        installed = false
        disables.removeAll()
    }
}
