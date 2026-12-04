import XCTest
@testable import RetypeCore

/// v0.7.7: the fresh (out-of-process) access check's decisions.
final class FreshGateTests: XCTestCase {
    func testInstalledNoTearsDown() {
        var g = FreshGate()
        g.didInstall()
        XCTAssertEqual(g.onAnswer(false, startedAt: g.generation, installed: true), .teardown)
    }

    func testWaitingYesInstallsAndNoHolds() {
        var g = FreshGate()
        XCTAssertEqual(g.onAnswer(true, startedAt: 0, installed: false), .install)
        XCTAssertEqual(g.onAnswer(false, startedAt: 0, installed: false), .hold)
    }

    func testInstalledYesAndInstalledNilDoNothing() {
        var g = FreshGate()
        g.didInstall()
        XCTAssertEqual(g.onAnswer(true, startedAt: g.generation, installed: true), .none)
        for _ in 0..<10 {
            XCTAssertEqual(g.onAnswer(nil, startedAt: g.generation, installed: true), .none)
        }
    }

    /// A "yes" from a check started while the taps were up (before a removal tore them
    /// down) must not put them back.
    func testYesFromBeforeATeardownIsIgnored() {
        var g = FreshGate()
        g.didInstall()
        let started = g.generation
        g.didTeardown()
        XCTAssertEqual(g.onAnswer(true, startedAt: started, installed: false), .none)
    }

    /// A "no" from before the current taps went in must not take them down.
    func testNoFromBeforeAnInstallIsIgnored() {
        var g = FreshGate()
        let started = g.generation
        g.didInstall()
        XCTAssertEqual(g.onAnswer(false, startedAt: started, installed: true), .none)
    }

    func testFallbackAfterLimitNoAnswersOnlyWithoutAChange() {
        var g = FreshGate()
        for _ in 1..<FreshGate.noAnswerLimit {
            XCTAssertEqual(g.onAnswer(nil, startedAt: 0, installed: false), .none)
        }
        XCTAssertEqual(g.onAnswer(nil, startedAt: 0, installed: false), .fallback)
    }

    /// After a change notification the in-process answer may be the frozen "yes" of a
    /// removal: never fall back to it.
    func testNoFallbackOnceAChangeWasSeen() {
        var g = FreshGate()
        g.didSeeChange()
        for _ in 0..<(FreshGate.noAnswerLimit * 3) {
            XCTAssertEqual(g.onAnswer(nil, startedAt: 0, installed: false), .none)
        }
    }

    func testAnAnswerResetsTheNoAnswerCount() {
        var g = FreshGate()
        for _ in 1..<FreshGate.noAnswerLimit {
            _ = g.onAnswer(nil, startedAt: 0, installed: false)
        }
        _ = g.onAnswer(false, startedAt: 0, installed: false)
        XCTAssertEqual(g.onAnswer(nil, startedAt: 0, installed: false), .none)
        XCTAssertEqual(g.noAnswers, 1)
    }
}
