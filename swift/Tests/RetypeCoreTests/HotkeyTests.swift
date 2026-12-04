import XCTest
@testable import RetypeCore

/// 0.8.1: the numbers popup's shortcut can be changed in Number Languages….
final class HotkeyTests: XCTestCase {
    private func engine(_ key: Engine.Hotkey) -> Engine {
        var e = Engine(decider: Decider(),
                       context: PolicyContext(langs: [], speller: AccentTests.FakeSpeller([:])))
        e.settings.numbersHotkey = key
        return e
    }

    private func press(_ e: inout Engine, _ kc: Int, _ chars: String, _ flags: Engine.Flags)
        -> (Bool, [Engine.Effect]) {
        e.handle(.keyDown(keycode: kc, chars: chars, flags: flags, synthetic: false), .init())
    }

    private func opens(_ r: (Bool, [Engine.Effect])) -> Bool {
        r.1.contains { if case .openNumbers = $0 { return true } else { return false } }
    }

    func testDefaultIsCtrlOptN() {
        let k = Engine.Settings().numbersHotkey
        XCTAssertEqual(k, .numbersDefault)
        XCTAssertEqual(k.symbol, "⌃⌥N")
        XCTAssertEqual(k.name, "Ctrl+Opt+N")
        XCTAssertNil(k.problem)
    }

    func testChangedKeyOpensAndOldOneDoesNot() {
        let key = Engine.Hotkey(keycode: 17, flags: [.control, .shift])   // ⌃⇧T
        var e = engine(key)
        for ch in "920" { _ = press(&e, 8, String(ch), []) }
        let r = press(&e, 17, "t", [.control, .shift])
        XCTAssertTrue(opens(r))
        XCTAssertFalse(r.0, "the new shortcut must not reach the app")
        if case .openNumbers(let t)? = r.1.last { XCTAssertEqual(t, "920") }
        var e2 = engine(key)
        let old = press(&e2, Engine.kcN, "n", [.control, .option])
        XCTAssertFalse(opens(old))
        XCTAssertTrue(old.0, "the old shortcut goes to the app again")
    }

    func testModifiersMustMatchExactly() {
        var e = engine(.numbersDefault)
        XCTAssertFalse(opens(press(&e, Engine.kcN, "n", [.control, .option, .shift])))
        XCTAssertFalse(opens(press(&e, Engine.kcN, "n", [.control])))
        XCTAssertTrue(opens(press(&e, Engine.kcN, "n", [.control, .option])))
    }

    func testShiftAloneStillTypes() {
        var e = engine(.numbersDefault)
        _ = press(&e, 18, "1", [])
        _ = press(&e, 19, "@", [.shift])   // Shift+2 types "@": not a digit, clears
        _ = press(&e, 20, "3", [])
        let r = press(&e, Engine.kcN, "n", [.control, .option])
        if case .openNumbers(let t)? = r.1.last { XCTAssertEqual(t, "3") } else { XCTFail() }
    }

    func testProblems() {
        let bad: [Engine.Hotkey] = [
            .init(keycode: 45, flags: [.option]),                 // types ˜
            .init(keycode: 45, flags: [.option, .shift]),
            .init(keycode: 45, flags: [.command]),                // app shortcut
            .init(keycode: 45, flags: [.command, .shift]),
            .init(keycode: 45, flags: []),
            .init(keycode: Engine.kcH, flags: [.control, .option]),
            .init(keycode: Engine.kcH, flags: [.control, .option, .shift]),
            .init(keycode: Engine.kcF, flags: [.control, .option]),
            .init(keycode: Engine.kcEscape, flags: [.control]),
            .init(keycode: Engine.kcReturn, flags: [.control]),
            .init(keycode: Engine.kcSpace, flags: [.control]),
            .init(keycode: 126, flags: [.control]),               // ↑ (Mission Control)
            .init(keycode: 8, flags: [.control]),                 // Ctrl+C (terminals)
            .init(keycode: 18, flags: [.control]),                // Ctrl+1
        ]
        for k in bad { XCTAssertNotNil(k.problem, k.name) }
        let good: [Engine.Hotkey] = [
            .numbersDefault,
            .init(keycode: 17, flags: [.control, .shift]),
            .init(keycode: 45, flags: [.command, .option]),
            .init(keycode: 122, flags: [.control]),                // ⌃F1
            .init(keycode: Engine.kcH, flags: [.control, .option, .command]),
        ]
        for k in good { XCTAssertNil(k.problem, k.name) }
    }

    func testSettingRoundTripAndBadValues() throws {
        let key = Engine.Hotkey(keycode: 17, flags: [.control, .option, .shift, .command])
        XCTAssertEqual(Engine.Hotkey.from(setting: key.settingValue), key)
        XCTAssertNil(Engine.Hotkey.from(setting: nil))
        XCTAssertNil(Engine.Hotkey.from(setting: "ctrl+n"))
        XCTAssertNil(Engine.Hotkey.from(setting: ["keycode": 45, "mods": ["hyper"]]))
        XCTAssertNil(Engine.Hotkey.from(setting: ["keycode": 45, "mods": ["option"]]),
                     "a disallowed key in the file falls back to the default")
        XCTAssertNil(Engine.Hotkey.from(setting: ["keycode": "45", "mods": ["control"]]))

        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("retype-hotkey-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        let url = dir.appendingPathComponent("settings.json")
        try JSONStore.write(url, ["accept_key": "enter", "number_languages": [["code": "th", "on": true]]])
        try SettingsFile.saveNumberHotkey(key, to: url)
        let s = SettingsFile(url: url)
        XCTAssertEqual(s.numberHotkey, key)
        XCTAssertEqual(s.acceptKey, "enter", "other keys are kept")
        XCTAssertEqual(s.numberLanguages?.map(\.code), ["th"])
        XCTAssertNil(SettingsFile().numberHotkey)
    }
}
