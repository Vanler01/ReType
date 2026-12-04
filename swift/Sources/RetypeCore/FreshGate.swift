import Foundation

/// What the host should do with one fresh-check answer (v0.7.7).
public enum FreshDecision: Equatable, Sendable {
    case none
    /// Access is gone: tear the taps down (and hold installs).
    case teardown
    /// Access is there: ask `TapGuard.onProbe(.granted)`, which applies any hold.
    case install
    /// Still no access while waiting: refresh the hold.
    case hold
    /// The child cannot answer and this process's own answer is still trustworthy:
    /// ask `TapGuard.onProbe` with the in-process probe.
    case fallback
}

/// v0.7.7: judges answers from the out-of-process access check (`--probe-access`).
///
/// This process's own Accessibility answer is frozen at launch, in both
/// directions (still "yes" after a removal, still "no" after a grant), so after
/// launch only a new process's answer counts. An answer is about the moment its
/// check started: if the taps went in or came down since, it is out of date.
/// Pure: the host feeds it events and carries out the decisions.
public struct FreshGate: Sendable {
    /// No-answers in a row (while waiting) before the in-process probe may decide.
    public static let noAnswerLimit = 3

    /// Bumped by every install and every teardown.
    public private(set) var generation = 0
    public private(set) var noAnswers = 0
    /// A `com.apple.accessibility.api` change was seen since launch: from then on
    /// the in-process answer may be stale, so it is never used as a fallback.
    public private(set) var changeSeen = false

    public init() {}

    public mutating func didInstall() { generation += 1 }
    public mutating func didTeardown() { generation += 1 }
    public mutating func didSeeChange() { changeSeen = true }

    /// `startedAt` is `generation` when the check was started.
    public mutating func onAnswer(_ answer: Bool?, startedAt: Int, installed: Bool) -> FreshDecision {
        guard startedAt == generation else { return .none }
        guard let answer else {
            guard !installed else { return .none }  // no answer never takes taps down
            noAnswers += 1
            guard noAnswers >= Self.noAnswerLimit, !changeSeen else { return .none }
            noAnswers = 0
            return .fallback
        }
        noAnswers = 0
        switch (installed, answer) {
        case (true, false): return .teardown
        case (false, true): return .install
        case (false, false): return .hold
        case (true, true): return .none
        }
    }
}
