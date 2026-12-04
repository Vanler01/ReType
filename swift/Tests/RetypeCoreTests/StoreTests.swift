import XCTest
@testable import RetypeCore

/// The files are shared with the Python daemon: what one writes, the other
/// must read. These check the Swift side against the Python formats.
final class StoreTests: XCTestCase {
    var dir: URL!

    override func setUp() {
        dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("retype-store-\(UUID().uuidString)")
    }

    override func tearDown() { try? FileManager.default.removeItem(at: dir) }

    func testWritesAreAtomicAndPrivate() throws {
        let url = dir.appendingPathComponent("x.json")
        try JSONStore.write(url, ["a": 1])
        try JSONStore.write(url, ["a": 2])
        XCTAssertEqual(JSONStore.read(url)["a"] as? Int, 2)
        let mode = try FileManager.default.attributesOfItem(atPath: url.path)[.posixPermissions]
        XCTAssertEqual(mode as? Int, 0o600)
        let leftovers = try FileManager.default.contentsOfDirectory(atPath: dir.path)
        XCTAssertEqual(leftovers, ["x.json"])
    }

    func testDamagedFileReadsAsEmpty() throws {
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let url = dir.appendingPathComponent("bad.json")
        try "{not json".write(to: url, atomically: true, encoding: .utf8)
        XCTAssertTrue(JSONStore.read(url).isEmpty)
    }

    func testTrackerLearnsAfterTwoDismissalsAndForgetsOnAccept() {
        let url = dir.appendingPathComponent("user_learned.json")
        let tracker = TrackerStore(url: url)
        tracker.recordDismiss("vs", mode: "en")
        XCTAssertFalse(tracker.exclusions("en").contains("vs"))
        tracker.recordDismiss("vs", mode: "en")
        XCTAssertTrue(TrackerStore(url: url).exclusions("en").contains("vs"))   // persisted
        tracker.recordAccept("vs", mode: "en")
        XCTAssertFalse(TrackerStore(url: url).exclusions("en").contains("vs"))
    }

    func testTrackerReadsAPythonFile() throws {
        let url = dir.appendingPathComponent("user_learned.json")
        try JSONStore.write(url, ["dismissed_en": ["x": 1], "en_exclusions": ["vs"],
                                  "dismissed_th": [:], "th_exclusions": ["ฟหก"]])
        let tracker = TrackerStore(url: url)
        XCTAssertEqual(tracker.exclusions("en"), ["vs"])
        XCTAssertEqual(tracker.exclusions("thai"), ["ฟหก"])
        XCTAssertEqual(tracker.exclusions("fr"), [])      // bucket added later
    }

    func testHistoryIsCappedNewestFirstAndFlushedOnlyWhenDirty() {
        let url = dir.appendingPathComponent("history.json")
        let history = HistoryStore(url: url)
        XCTAssertFalse(history.flush())
        for i in 0..<305 {
            history.record(typed: "w\(i)", suggested: "s", mode: "en", action: "accepted")
        }
        history.record(typed: "", suggested: "s", mode: "en", action: "accepted")  // ignored
        XCTAssertEqual(history.entries.count, 300)
        XCTAssertEqual(history.entries.first?["typed"] as? String, "w304")
        XCTAssertTrue(history.flush())
        XCTAssertEqual(HistoryStore(url: url).entries.count, 300)
    }

    func testPersonalAddComputesTwinsAndBlocksEverydayTwins() {
        let store = PersonalStore(url: dir.appendingPathComponent("personal_dict.json"))
        let added = store.add("Maccy")
        XCTAssertTrue(added.added)
        XCTAssertTrue(added.twins.contains("?ฟแแั"))
        XCTAssertEqual(store.index.lookup("?ฟแแั", mode: "thai"), "Maccy")
        XCTAssertEqual(store.add("maccy").reason, "already added")
        // "8o" is typed คน — an everyday word, so it needs a second insistence.
        let blocked = store.add("8o")
        XCTAssertFalse(blocked.added)
        XCTAssertEqual(blocked.conflicts, ["คน"])
        XCTAssertTrue(store.add("8o", force: true).added)
        // "so" → หน is a word but a rare one: added, with a warning (as Python).
        let warned = store.add("so")
        XCTAssertTrue(warned.added)
        XCTAssertEqual(warned.warnings, ["หน", "ฆน"])
        XCTAssertTrue(store.remove("Maccy"))
        XCTAssertNil(PersonalStore(url: store.url).index.lookup("?ฟแแั", mode: "thai"))
    }

    func testSettingsDefaultsAndPythonKeys() throws {
        let url = dir.appendingPathComponent("settings.json")
        XCTAssertEqual(SettingsFile(url: url), SettingsFile())
        try JSONStore.write(url, ["accept_key": "enter", "dismiss_bs": true,
                                  "languages": ["fr"], "enabled_pairs": ["en-de"],
                                  "disabled_pairs": ["en-fr"], "configured": true])
        let s = SettingsFile(url: url)
        XCTAssertEqual(s.acceptKey, "enter")
        XCTAssertTrue(s.dismissBackspace)
        XCTAssertEqual(s.languages, ["fr"])
        XCTAssertEqual(s.enabledPairs, ["en-de"])
        XCTAssertEqual(s.disabledPairs, ["en-fr"])
    }

    func testDataDirectoryFollowsTheLaunchAgentVariable() {
        XCTAssertEqual(Paths.dataDirectory(environment: ["RETYPE_DATA_DIR": "/tmp/r"]).path, "/tmp/r")
        XCTAssertEqual(Paths.dataDirectory(environment: ["ENTH_DATA_DIR": "/tmp/o"]).path, "/tmp/o")
        let none = URL(fileURLWithPath: "/nonexistent/com.user.retype.plist")
        XCTAssertTrue(Paths.dataDirectory(environment: [:], launchAgentPlist: none).path
            .hasSuffix("Library/Application Support/Retype"))
    }

    /// Opened by hand (no RETYPE_DATA_DIR): the installed LaunchAgent's directory.
    func testDataDirectoryFallsBackToTheLaunchAgentPlist() throws {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("retype-plist-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        let plist = dir.appendingPathComponent("com.user.retype.plist")
        let root: [String: Any] = ["Label": "com.user.retype",
                                   "EnvironmentVariables": ["RETYPE_DATA_DIR": "/tmp/agent"]]
        try PropertyListSerialization.data(fromPropertyList: root, format: .xml, options: 0)
            .write(to: plist)
        XCTAssertEqual(Paths.dataDirectory(environment: [:], launchAgentPlist: plist).path,
                       "/tmp/agent")
        // The environment still wins.
        XCTAssertEqual(Paths.dataDirectory(environment: ["RETYPE_DATA_DIR": "/tmp/r"],
                                           launchAgentPlist: plist).path, "/tmp/r")
        // A plist without the variable falls through.
        try PropertyListSerialization.data(fromPropertyList: ["Label": "x"], format: .xml,
                                           options: 0).write(to: plist)
        XCTAssertNil(Paths.launchAgentDataDir(plist))
    }

    private func agentPlist(_ root: [String: Any]) throws -> URL {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("retype-agent-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let plist = dir.appendingPathComponent("com.user.retype.plist")
        try PropertyListSerialization.data(fromPropertyList: root, format: .xml, options: 0)
            .write(to: plist)
        return plist
    }

    func testLaunchAgentDataDirEdgeCases() throws {
        let empty = try agentPlist(["EnvironmentVariables": ["RETYPE_DATA_DIR": ""]])
        XCTAssertNil(Paths.launchAgentDataDir(empty))
        let old = try agentPlist(["EnvironmentVariables": ["ENTH_DATA_DIR": "/tmp/old"]])
        XCTAssertEqual(Paths.launchAgentDataDir(old), "/tmp/old")
        let broken = old.deletingLastPathComponent().appendingPathComponent("broken.plist")
        try Data("not a plist".utf8).write(to: broken)
        XCTAssertNil(Paths.launchAgentDataDir(broken))
    }

    /// v0.7.7: hand off only to a Swift agent — a Python agent would step aside for the
    /// Swift copy that is still quitting, leaving nothing running.
    func testShouldHandOffOnlyToASwiftAgentFromAHandOpenedCopy() throws {
        let swift = try agentPlist(["ProgramArguments":
            ["/Users/x/retype/swift/dist/RetypeSwift.app/Contents/MacOS/RetypeSwift"]])
        let python = try agentPlist(["ProgramArguments":
            ["/opt/homebrew/bin/python3", "/Users/x/retype/main.py"]])
        let missing = URL(fileURLWithPath: "/nonexistent/com.user.retype.plist")
        XCTAssertTrue(Paths.shouldHandOff(environment: [:], plist: swift))
        XCTAssertFalse(Paths.shouldHandOff(environment: [:], plist: python))
        XCTAssertFalse(Paths.shouldHandOff(environment: [:], plist: missing))
        for key in ["RETYPE_DATA_DIR", "ENTH_DATA_DIR", "RETYPE_SMOKE", "RETYPE_NO_HANDOFF"] {
            XCTAssertFalse(Paths.shouldHandOff(environment: [key: "1"], plist: swift), key)
        }
        XCTAssertTrue(Paths.shouldHandOff(environment: ["RETYPE_NO_HANDOFF": ""], plist: swift))
    }

    func testStartedByHand() {
        XCTAssertTrue(Paths.startedByHand(environment: [:]))
        XCTAssertTrue(Paths.startedByHand(environment: ["RETYPE_DATA_DIR": ""]))
        for key in ["RETYPE_DATA_DIR", "ENTH_DATA_DIR", "RETYPE_SMOKE", "RETYPE_NO_HANDOFF"] {
            XCTAssertFalse(Paths.startedByHand(environment: [key: "1"]), key)
        }
    }
}
