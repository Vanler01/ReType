import XCTest
@testable import RetypeCore

/// v0.7.5: the pure decision table behind the tap host (INTERFACES.md, Agent A).
final class TapGuardTests: XCTestCase {
    private let ok = TapAccess.granted
    private let bad = TapAccess.denied

    /// A guard that is installed, as the host would leave it after a good install.
    private func installed(at now: TimeInterval = 0) -> TapGuard {
        var g = TapGuard()
        XCTAssertEqual(g.onProbe(ok, now: now), .install)
        g.didInstall(true, now: now)
        return g
    }

    /// C1: Input Monitoring (`listen`) no longer gates; Accessibility + post do.
    func testAccessOkNeedsTrustedAndPost() {
        XCTAssertTrue(TapAccess(listen: true, post: true, trusted: true).ok)
        XCTAssertTrue(TapAccess(listen: false, post: true, trusted: true).ok)
        XCTAssertFalse(TapAccess(listen: true, post: false, trusted: true).ok)
        XCTAssertFalse(TapAccess(listen: true, post: true, trusted: false).ok)
        XCTAssertTrue(TapAccess.granted.ok)
        XCTAssertFalse(TapAccess.denied.ok)
    }

    func testListenOffStillInstallsAndStaysInstalled() {
        let noListen = TapAccess(listen: false, post: true, trusted: true)
        var g = TapGuard()
        XCTAssertEqual(g.onProbe(noListen, now: 0), .install)
        g.didInstall(true, now: 0)
        XCTAssertEqual(g.onProbe(noListen, now: 1), .none)
    }

    func testStartsNotInstalled() {
        XCTAssertFalse(TapGuard().installed)
    }

    // MARK: decision table, one test per row

    func testRow1NotInstalledProbeOkInstalls() {
        var g = TapGuard()
        XCTAssertEqual(g.onProbe(ok, now: 0), .install)
    }

    func testRow2NotInstalledProbeBadNone() {
        var g = TapGuard()
        XCTAssertEqual(g.onProbe(bad, now: 0), .none)
    }

    func testRow3HoldingProbeOkNone() {
        var g = TapGuard()
        XCTAssertEqual(g.onAccessibilityChanged(now: 10), .none)
        XCTAssertEqual(g.onProbe(ok, now: 10), .none)
        XCTAssertEqual(g.onProbe(ok, now: 11.9), .none)
        XCTAssertEqual(g.onProbe(ok, now: 12), .install)
    }

    func testRow4InstalledProbeOkNone() {
        var g = installed()
        XCTAssertTrue(g.installed)
        XCTAssertEqual(g.onProbe(ok, now: 1), .none)
    }

    func testRow5InstalledProbeBadTeardown() {
        var g = installed()
        XCTAssertEqual(g.onProbe(bad, now: 1), .teardown)
    }

    func testRow6InstalledChangedTeardownAndHold() {
        var g = installed()
        XCTAssertEqual(g.onAccessibilityChanged(now: 5), .teardown)
        g.didTeardown()
        XCTAssertFalse(g.installed)
        XCTAssertEqual(g.onProbe(ok, now: 6), .none)
        XCTAssertEqual(g.onProbe(ok, now: 5 + TapGuard.settleDelay), .install)
    }

    func testRow7NotInstalledChangedNoneAndHold() {
        var g = TapGuard()
        XCTAssertEqual(g.onAccessibilityChanged(now: 5), .none)
        XCTAssertEqual(g.onProbe(ok, now: 6), .none)
        XCTAssertEqual(g.onProbe(ok, now: 7), .install)
    }

    func testRow8InstalledDisabledBadTeardown() {
        var g = installed()
        XCTAssertEqual(g.onTapDisabled(bad, now: 1), .teardown)
    }

    func testRow9DisabledOkUnderLimitReenables() {
        var g = installed()
        for i in 0..<(TapGuard.disableBurstLimit - 1) {
            XCTAssertEqual(g.onTapDisabled(ok, now: TimeInterval(i)), .reenable)
        }
    }

    func testRow10LimitthDisableTearsDownWithCooldown() {
        var g = installed()
        for i in 0..<(TapGuard.disableBurstLimit - 1) {
            XCTAssertEqual(g.onTapDisabled(ok, now: TimeInterval(i)), .reenable)
        }
        let t = TimeInterval(TapGuard.disableBurstLimit - 1)
        XCTAssertEqual(g.onTapDisabled(ok, now: t), .teardown)
        g.didTeardown()
        XCTAssertEqual(g.onProbe(ok, now: t + TapGuard.cooldown - 0.1), .none)
        XCTAssertEqual(g.onProbe(ok, now: t + TapGuard.cooldown), .install)
    }

    func testRow11NotInstalledDisabledNone() {
        var g = TapGuard()
        XCTAssertEqual(g.onTapDisabled(ok, now: 0), .none)
        XCTAssertEqual(g.onTapDisabled(bad, now: 0), .none)
        // and it started no hold
        XCTAssertEqual(g.onProbe(ok, now: 0), .install)
    }

    // MARK: extra rules

    func testHoldNeverBlocksTeardown() {
        var g = installed()
        XCTAssertEqual(g.onAccessibilityChanged(now: 5), .teardown)
        // still installed (host has not finished); a bad probe inside the hold still tears down
        XCTAssertEqual(g.onProbe(bad, now: 5.5), .teardown)
        XCTAssertEqual(g.onTapDisabled(bad, now: 5.6), .teardown)
        XCTAssertEqual(g.onAccessibilityChanged(now: 5.7), .teardown)
    }

    func testHoldsExtendWithMax() {
        var g = TapGuard()
        _ = g.onAccessibilityChanged(now: 0)            // hold until 2
        _ = g.onAccessibilityChanged(now: 1)            // hold until 3
        XCTAssertEqual(g.onProbe(ok, now: 2.5), .none)
        XCTAssertEqual(g.onProbe(ok, now: 3), .install)

        // a short hold never shortens a long (cooldown) one
        var h = installed()
        for i in 0..<TapGuard.disableBurstLimit {
            _ = h.onTapDisabled(ok, now: TimeInterval(i))
        }
        h.didTeardown()
        let end = TimeInterval(TapGuard.disableBurstLimit - 1) + TapGuard.cooldown
        _ = h.onAccessibilityChanged(now: 3)            // 3 + 2 << end
        XCTAssertEqual(h.onProbe(ok, now: 10), .none)
        XCTAssertEqual(h.onProbe(ok, now: end), .install)
    }

    func testOldDisablesAreForgotten() {
        var g = installed()
        XCTAssertEqual(g.onTapDisabled(ok, now: 0), .reenable)
        XCTAssertEqual(g.onTapDisabled(ok, now: 1), .reenable)
        // third one comes after the window for the first two
        XCTAssertEqual(g.onTapDisabled(ok, now: 1 + TapGuard.disableBurstWindow + 0.5), .reenable)
        // two more quickly: now three inside the window of the last
        XCTAssertEqual(g.onTapDisabled(ok, now: 12), .reenable)
        XCTAssertEqual(g.onTapDisabled(ok, now: 12.5), .teardown)
    }

    func testTeardownClearsDisableHistory() {
        var g = installed()
        XCTAssertEqual(g.onTapDisabled(ok, now: 0), .reenable)
        XCTAssertEqual(g.onTapDisabled(ok, now: 1), .reenable)
        XCTAssertEqual(g.onAccessibilityChanged(now: 2), .teardown)
        g.didTeardown()
        XCTAssertEqual(g.onProbe(ok, now: 4), .install)
        g.didInstall(true, now: 4)
        // two earlier disables must not count towards the burst now
        XCTAssertEqual(g.onTapDisabled(ok, now: 5), .reenable)
        XCTAssertEqual(g.onTapDisabled(ok, now: 6), .reenable)
        XCTAssertEqual(g.onTapDisabled(ok, now: 7), .teardown)
    }

    func testFailedInstallRetriesOnNextPassingProbe() {
        var g = TapGuard()
        XCTAssertEqual(g.onProbe(ok, now: 0), .install)
        g.didInstall(false, now: 0)
        XCTAssertFalse(g.installed)
        XCTAssertEqual(g.onProbe(bad, now: 1), .none)
        XCTAssertEqual(g.onProbe(ok, now: 2), .install)
    }

    func testDidInstallTrueSetsInstalled() {
        var g = TapGuard()
        _ = g.onProbe(ok, now: 0)
        g.didInstall(true, now: 0)
        XCTAssertTrue(g.installed)
    }

    func testDidTeardownKeepsHold() {
        var g = installed()
        XCTAssertEqual(g.onAccessibilityChanged(now: 10), .teardown)
        g.didTeardown()
        XCTAssertEqual(g.onProbe(ok, now: 11), .none)
    }

    func testDidTeardownAlsoClearsInstalledWithoutHold() {
        var g = installed()
        XCTAssertEqual(g.onProbe(bad, now: 1), .teardown)
        g.didTeardown()
        XCTAssertFalse(g.installed)
        XCTAssertEqual(g.onProbe(ok, now: 1), .install)   // no hold from a bad probe
    }

    // MARK: round 2 (C2, C3)

    func testDisableExactlyWindowOldIsForgotten() {
        var g = installed()
        XCTAssertEqual(g.onTapDisabled(ok, now: 0), .reenable)
        XCTAssertEqual(g.onTapDisabled(ok, now: 1), .reenable)
        // the one at 0 is exactly the window old: forgotten, so only 2 count
        XCTAssertEqual(g.onTapDisabled(ok, now: TapGuard.disableBurstWindow), .reenable)
        // one tick younger would have been the limit-th
        var h = installed()
        _ = h.onTapDisabled(ok, now: 0)
        _ = h.onTapDisabled(ok, now: 1)
        XCTAssertEqual(h.onTapDisabled(ok, now: TapGuard.disableBurstWindow - 0.01), .teardown)
    }

    func testInstallFailureBackoffSequenceCapAndReset() {
        var g = TapGuard()
        XCTAssertEqual(g.installFailures, 0)
        var now: TimeInterval = 0
        for (i, wait) in [1.0, 2, 4, 8, 16, 32, 60, 60].enumerated() {
            XCTAssertEqual(g.onProbe(ok, now: now), .install)
            g.didInstall(false, now: now)
            XCTAssertEqual(g.installFailures, i + 1)
            XCTAssertEqual(g.onProbe(ok, now: now + wait - 0.01), .none, "wait \(wait)")
            now += wait
            XCTAssertEqual(g.onProbe(ok, now: now), .install, "wait \(wait)")
        }
        // a failing probe does not reset the count
        _ = g.onProbe(bad, now: now)
        XCTAssertEqual(g.installFailures, 8)
        // success resets; the next failure starts at 1 s again
        g.didInstall(true, now: now)
        XCTAssertEqual(g.installFailures, 0)
        g.didTeardown()
        g.didInstall(false, now: now)
        XCTAssertEqual(g.installFailures, 1)
        XCTAssertEqual(g.onProbe(ok, now: now + 0.99), .none)
        XCTAssertEqual(g.onProbe(ok, now: now + 1), .install)
    }

    func testBackoffNeverShortensALongerHold() {
        var g = TapGuard()
        _ = g.onAccessibilityChanged(now: 0)          // hold until 2
        g.didInstall(false, now: 0)                   // backoff 1 s: still 2
        XCTAssertEqual(g.onProbe(ok, now: 1.5), .none)
        XCTAssertEqual(g.onProbe(ok, now: 2), .install)
    }

    func testChangedWhileInstalledThenGoodProbeBeforeTeardownIsNone() {
        var g = installed()
        XCTAssertEqual(g.onAccessibilityChanged(now: 5), .teardown)
        // host has not called didTeardown yet; a good probe must not ask for a second install
        XCTAssertEqual(g.onProbe(ok, now: 5.5), .none)
        XCTAssertEqual(g.onProbe(ok, now: 9), .none)
    }

    /// v0.7.6: removing the app (−) leaves this process's own probe saying "ok";
    /// a fresh check in a new process says no → tear down, and hold installs.
    func testFreshProbeDeniedTearsDownAndHolds() {
        var g = installed()
        XCTAssertEqual(g.onFreshProbeDenied(now: 10), .teardown)
        g.didTeardown()
        XCTAssertEqual(g.onProbe(ok, now: 12), .none)
        XCTAssertEqual(g.onProbe(ok, now: 10 + TapGuard.staleHold), .install)
    }

    func testFreshProbeDeniedWhileDownOnlyHolds() {
        var g = TapGuard()
        XCTAssertEqual(g.onFreshProbeDenied(now: 0), .none)
        XCTAssertFalse(g.installed)
        XCTAssertEqual(g.onProbe(ok, now: 1), .none)
        XCTAssertEqual(g.onProbe(ok, now: TapGuard.staleHold), .install)
    }

    /// The 5 s stale hold never shortens a longer one (here the 30 s burst cooldown).
    func testFreshProbeDeniedNeverShortensAHold() {
        var g = installed()
        XCTAssertEqual(g.onTapDisabled(ok, now: 1), .reenable)
        XCTAssertEqual(g.onTapDisabled(ok, now: 2), .reenable)
        XCTAssertEqual(g.onTapDisabled(ok, now: 3), .teardown)
        g.didTeardown()
        XCTAssertEqual(g.onFreshProbeDenied(now: 4), .none)
        XCTAssertEqual(g.onProbe(ok, now: 4 + TapGuard.staleHold), .none)
        XCTAssertEqual(g.onProbe(ok, now: 3 + TapGuard.cooldown), .install)
    }
}
