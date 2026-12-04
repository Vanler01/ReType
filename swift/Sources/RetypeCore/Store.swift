import Foundation

// The daemon's files, in the exact format the Python daemon reads and writes
// (paths.py, jsonstore.py, history.py, personal.py, updater.UserTracker,
// settings.py) — the two share DATA_DIR, so switching between them loses
// nothing the user taught either one.

public enum Paths {
    public static let envVar = "RETYPE_DATA_DIR"
    public static let oldEnvVar = "ENTH_DATA_DIR"

    /// paths._data_dir for a bundled app: the environment first (the
    /// LaunchAgent sets it), then the installed LaunchAgent's setting, else
    /// Application Support/Retype.
    public static func dataDirectory(environment: [String: String] =
                                     ProcessInfo.processInfo.environment,
                                     launchAgentPlist: URL = Paths.launchAgentPlist) -> URL {
        if let dir = environment[envVar] ?? environment[oldEnvVar], !dir.isEmpty {
            return URL(fileURLWithPath: (dir as NSString).expandingTildeInPath)
        }
        // Opened by hand (Finder, Spotlight): use the LaunchAgent's data directory, or
        // the words and history would live in two places (seen 11 Oct 2026).
        if let dir = launchAgentDataDir(launchAgentPlist) {
            return URL(fileURLWithPath: (dir as NSString).expandingTildeInPath)
        }
        return FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Retype")
    }

    public static var launchAgentPlist: URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/LaunchAgents/com.user.retype.plist")
    }

    /// RETYPE_DATA_DIR from the installed LaunchAgent (install.sh writes it), or nil.
    public static func launchAgentDataDir(_ plist: URL) -> String? {
        guard let env = plistRoot(plist)?["EnvironmentVariables"] as? [String: Any],
              let dir = (env[envVar] ?? env[oldEnvVar]) as? String, !dir.isEmpty
        else { return nil }
        return dir
    }

    /// The native app's executable, as a LaunchAgent names it.
    public static let swiftExecSuffix = "/RetypeSwift.app/Contents/MacOS/RetypeSwift"

    /// A copy opened by hand should start the LaunchAgent's copy and quit — only when that
    /// agent runs RetypeSwift (handing off to a Python agent would leave nothing running:
    /// it steps aside for the Swift copy that is still quitting), and never for a copy
    /// launchd started (data-dir variable set), a smoke run, or `RETYPE_NO_HANDOFF`.
    public static func shouldHandOff(environment: [String: String], plist: URL) -> Bool {
        guard startedByHand(environment: environment) else { return false }
        guard let program = plistRoot(plist)?["ProgramArguments"] as? [String],
              let exe = program.first else { return false }
        return exe.hasSuffix(swiftExecSuffix)
    }

    /// Opened by a person (Finder, Spotlight), not by launchd (which sets the data-dir
    /// variable), a smoke run, or a run that asked for no hand-off.
    public static func startedByHand(environment: [String: String]) -> Bool {
        let set = { (key: String) in !(environment[key] ?? "").isEmpty }
        return !(set(envVar) || set(oldEnvVar) || set("RETYPE_SMOKE") || set("RETYPE_NO_HANDOFF"))
    }

    private static func plistRoot(_ plist: URL) -> [String: Any]? {
        guard let data = try? Data(contentsOf: plist) else { return nil }
        return (try? PropertyListSerialization.propertyList(from: data, format: nil))
            as? [String: Any]
    }

    public static var logFile: URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Logs/retype.log")
    }
}

/// jsonstore.py: atomic, 0600 — these files hold words the user typed.
public enum JSONStore {
    public static func read(_ url: URL) -> [String: Any] {
        guard let data = try? Data(contentsOf: url), !data.isEmpty,
              let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
        else { return [:] }
        return object
    }

    public static func write(_ url: URL, _ object: [String: Any]) throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(),
                                                withIntermediateDirectories: true)
        let data = try JSONSerialization.data(withJSONObject: object,
                                              options: [.prettyPrinted, .sortedKeys,
                                                        .withoutEscapingSlashes])
        let tmp = url.deletingLastPathComponent()
            .appendingPathComponent(".\(url.lastPathComponent).\(UUID().uuidString).tmp")
        do {
            try data.write(to: tmp)
            try FileManager.default.setAttributes([.posixPermissions: 0o600],
                                                  ofItemAtPath: tmp.path)
            // rename(2) is atomic within one filesystem, like os.replace.
            if rename(tmp.path, url.path) != 0 {
                throw CocoaError(.fileWriteUnknown)
            }
        } catch {
            try? FileManager.default.removeItem(at: tmp)
            throw error
        }
    }

    public static func mtime(_ url: URL) -> Double {
        let attrs = try? FileManager.default.attributesOfItem(atPath: url.path)
        return (attrs?[.modificationDate] as? Date)?.timeIntervalSince1970 ?? 0
    }
}

/// updater.load_en_internet_cache: the Wiktionary slang list, lower-cased.
public func loadEnInternetCache(_ url: URL) -> Set<String> {
    guard let text = try? String(contentsOf: url, encoding: .utf8) else { return [] }
    return Set(text.split(whereSeparator: \.isNewline)
        .map { $0.trimmingCharacters(in: .whitespaces).pyLower }.filter { !$0.isEmpty })
}

/// settings.py — only what the daemon reads.
public struct SettingsFile: Equatable {
    public var acceptKey = "space"
    public var dismissBackspace = false
    public var historyEnabled = true
    public var languages: [String] = []
    public var enabledPairs: [String] = []
    public var disabledPairs: [String] = []
    /// Ctrl+Opt+N's languages in order; nil: none saved (use the Mac's).
    public var numberLanguages: [NumberWords.Choice]?
    /// The numbers popup's key; nil: none saved or not allowed (Ctrl+Opt+N).
    public var numberHotkey: Engine.Hotkey?

    public init() {}

    public init(url: URL) {
        let d = JSONStore.read(url)
        acceptKey = d["accept_key"] as? String ?? "space"
        dismissBackspace = d["dismiss_bs"] as? Bool ?? false
        historyEnabled = d["history_enabled"] as? Bool ?? true
        languages = d["languages"] as? [String] ?? []
        enabledPairs = d["enabled_pairs"] as? [String] ?? []
        disabledPairs = d["disabled_pairs"] as? [String] ?? []
        numberLanguages = NumberWords.choices(fromSetting: d["number_languages"])
        numberHotkey = Engine.Hotkey.from(setting: d["number_hotkey"])
    }

    /// Saves Ctrl+Opt+N's language list, keeping every other key as it is.
    public static func saveNumberLanguages(_ choices: [NumberWords.Choice], to url: URL) throws {
        var d = JSONStore.read(url)
        d["number_languages"] = NumberWords.settingValue(choices)
        try JSONStore.write(url, d)
    }

    /// Saves the numbers popup's key, keeping every other key as it is.
    public static func saveNumberHotkey(_ key: Engine.Hotkey, to url: URL) throws {
        var d = JSONStore.read(url)
        d["number_hotkey"] = key.settingValue
        try JSONStore.write(url, d)
    }
}

/// history.py: answered suggestions, newest first, capped; written off the tap.
public final class HistoryStore {
    public static let maxEntries = 300
    public let url: URL
    public private(set) var entries: [[String: Any]]
    private var dirty = false

    public init(url: URL) {
        self.url = url
        let loaded = JSONStore.read(url)["entries"] as? [[String: Any]] ?? []
        entries = Array(loaded.prefix(Self.maxEntries))
    }

    public func record(typed: String, suggested: String, mode: String, action: String,
                       now: Date = Date()) {
        guard !typed.isEmpty, !suggested.isEmpty else { return }
        entries.insert(["ts": Int(now.timeIntervalSince1970), "typed": typed,
                        "suggested": suggested, "mode": mode, "action": action], at: 0)
        if entries.count > Self.maxEntries { entries.removeLast(entries.count - Self.maxEntries) }
        dirty = true
    }

    @discardableResult
    public func flush() -> Bool {
        guard dirty else { return false }
        dirty = false
        return (try? JSONStore.write(url, ["version": 1, "entries": entries])) != nil
    }

    public func clear() {
        entries = []
        dirty = false
        try? JSONStore.write(url, ["version": 1, "entries": []])
    }

    /// history.filter_entries.
    public static func filter(_ entries: [[String: Any]], _ query: String) -> [[String: Any]] {
        let q = query.trimmingCharacters(in: .whitespaces).pyLower
        guard !q.isEmpty else { return entries }
        return entries.filter { e in
            ((e["typed"] as? String) ?? "").pyLower.contains(q)
                || ((e["suggested"] as? String) ?? "").pyLower.contains(q)
        }
    }
}

/// updater.UserTracker: dismissed counts and learned exclusions per bucket.
public final class TrackerStore {
    public static let dismissThreshold = 2
    /// mode → (dismissed key, exclusions key).
    static let buckets: [String: (String, String)] = [
        "en": ("dismissed_en", "en_exclusions"),
        "thai": ("dismissed_th", "th_exclusions"),
        "th": ("dismissed_th", "th_exclusions"),
        "de": ("dismissed_de", "de_exclusions"),
        "fr": ("dismissed_fr", "fr_exclusions"),
        "it": ("dismissed_it", "it_exclusions"),
    ]
    public let url: URL
    private var data: [String: Any]

    public init(url: URL) {
        self.url = url
        var d = JSONStore.read(url)
        if d.isEmpty {
            d = ["dismissed_en": [String: Int](), "dismissed_th": [String: Int](),
                 "en_exclusions": [String](), "th_exclusions": [String]()]
        }
        for (dismissKey, excKey) in Self.buckets.values {
            if d[dismissKey] == nil { d[dismissKey] = [String: Int]() }
            if d[excKey] == nil { d[excKey] = [String]() }
        }
        data = d
    }

    private func save() { try? JSONStore.write(url, data) }

    public func exclusions(_ bucket: String) -> Set<String> {
        guard let (_, key) = Self.buckets[bucket] else { return [] }
        return Set(data[key] as? [String] ?? [])
    }

    /// Every bucket, as PolicyContext.exclusions wants them.
    public var allExclusions: [String: Set<String>] {
        ["en": exclusions("en"), "thai": exclusions("thai"), "de": exclusions("de"),
         "fr": exclusions("fr"), "it": exclusions("it")]
    }

    public func recordDismiss(_ word: String, mode: String) {
        guard let (key, exc) = Self.buckets[mode] else { return }
        var counts = data[key] as? [String: Int] ?? [:]
        counts[word, default: 0] += 1
        data[key] = counts
        var list = data[exc] as? [String] ?? []
        if counts[word]! >= Self.dismissThreshold && !list.contains(word) {
            list.append(word)
            data[exc] = list
        }
        save()
    }

    public func exclude(_ word: String, mode: String) {
        guard let (_, exc) = Self.buckets[mode], !word.isEmpty else { return }
        var list = data[exc] as? [String] ?? []
        if !list.contains(word) {
            list.append(word)
            data[exc] = list
            save()
        }
    }

    public func recordAccept(_ word: String, mode: String) {
        guard let (key, exc) = Self.buckets[mode] else { return }
        var changed = false
        var list = data[exc] as? [String] ?? []
        if let i = list.firstIndex(of: word) { list.remove(at: i); data[exc] = list; changed = true }
        var counts = data[key] as? [String: Int] ?? [:]
        if counts.removeValue(forKey: word) != nil { data[key] = counts; changed = true }
        if changed { save() }
    }
}

/// personal.py's file side: entries, add/remove, reload when the CLI wrote it.
public final class PersonalStore {
    public let url: URL
    public private(set) var entries: [[String: Any]] = []
    private var mtime: Double = 0
    public private(set) var index = PersonalIndex.empty

    public init(url: URL) {
        self.url = url
        reload()
    }

    public func reload() {
        entries = (JSONStore.read(url)["entries"] as? [[String: Any]] ?? [])
            .filter { !(($0["word"] as? String) ?? "").isEmpty }
        mtime = JSONStore.mtime(url)
        rebuild()
    }

    @discardableResult
    public func reloadIfChanged() -> Bool {
        guard JSONStore.mtime(url) != mtime else { return false }
        reload()
        return true
    }

    private func rebuild() {
        index = PersonalIndex(entries: entries.map {
            (($0["word"] as? String) ?? "", ($0["lang"] as? String) ?? "",
             ($0["twins"] as? [String]) ?? [])
        })
    }

    public struct AddResult {
        public var word: String, lang: String
        public var twins: [String] = [], conflicts: [String] = [], warnings: [String] = []
        public var added = false, reason = ""
    }

    /// personal.PersonalDict.add.
    public func add(_ raw: String, force: Bool = false, lexicon: Lexicon = .shared,
                    now: Date = Date()) -> AddResult {
        let word = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        let lang = PersonalIndex.detectLang(word)
        var result = AddResult(word: word, lang: lang)
        if word.pyCount < 2 { result.reason = "too short"; return result }
        if entries.contains(where: { (($0["word"] as? String) ?? "").pyLower == word.pyLower }) {
            result.reason = "already added"; return result
        }
        result.twins = PersonalIndex.twins(for: word, lang: lang, lexicon: lexicon)
        if result.twins.isEmpty { result.reason = "cannot be typed on the other layout"; return result }
        (result.conflicts, result.warnings) = PersonalIndex.checkTwins(result.twins, lang: lang,
                                                                      lexicon: lexicon)
        if !result.conflicts.isEmpty && !force {
            result.reason = "twin is an everyday word"; return result
        }
        var entry: [String: Any] = ["word": word, "lang": lang, "twins": result.twins,
                                    "added": Int(now.timeIntervalSince1970)]
        if !result.conflicts.isEmpty { entry["forced"] = true }
        entries.append(entry)
        save()
        result.added = true
        return result
    }

    @discardableResult
    public func remove(_ word: String) -> Bool {
        let kept = entries.filter { ($0["word"] as? String) != word }
        guard kept.count != entries.count else { return false }
        entries = kept
        save()
        return true
    }

    private func save() {
        try? JSONStore.write(url, ["version": 1, "entries": entries])
        mtime = JSONStore.mtime(url)
        rebuild()
    }
}
