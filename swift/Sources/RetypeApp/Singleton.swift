import Foundation
import RetypeCore

/// main._claim_singleton / procutil.is_our_daemon: one daemon at a time —
/// Python or Swift. A start kills whichever instance the PID file names,
/// but only after confirming that process really is one of ours.
enum Singleton {
    static let bundleExecs = ["/Retype.app/Contents/MacOS/Retype",
                              "/RetypeSwift.app/Contents/MacOS/RetypeSwift",
                              "/ENTHswap.app/Contents/MacOS/ENTHswap"]

    static func isOurDaemon(_ pid: Int32) -> Bool {
        let ps = Process()
        ps.executableURL = URL(fileURLWithPath: "/bin/ps")
        ps.arguments = ["-o", "command=", "-p", String(pid)]
        let pipe = Pipe()
        ps.standardOutput = pipe
        ps.standardError = FileHandle.nullDevice
        do { try ps.run() } catch { return false }
        ps.waitUntilExit()
        let out = String(data: pipe.fileHandleForReading.readDataToEndOfFile(),
                         encoding: .utf8) ?? ""
        let tokens = out.split(whereSeparator: \.isWhitespace).map(String.init)
        guard let first = tokens.first else { return false }
        if bundleExecs.contains(where: { first.hasSuffix($0) }) { return true }
        // Swift built by `swift build` and run directly.
        if first.hasSuffix("/RetypeApp") { return true }
        guard (first as NSString).lastPathComponent.lowercased().hasPrefix("python") else {
            return false
        }
        return tokens.dropFirst().contains { t in
            t.hasSuffix("/main.py") && t.contains("retype")
                || ["retype", "ENTHswap"].contains((t as NSString).lastPathComponent)
        }
    }

    static func claim(dataDir: URL) {
        try? FileManager.default.createDirectory(at: dataDir, withIntermediateDirectories: true)
        let pidFile = dataDir.appendingPathComponent("daemon.pid")
        let lockPath = dataDir.appendingPathComponent("daemon.lock").path
        let fd = open(lockPath, O_CREAT | O_RDWR, 0o644)
        guard fd >= 0 else { return }
        defer { flock(fd, LOCK_UN); close(fd) }
        flock(fd, LOCK_EX)
        if let text = try? String(contentsOf: pidFile, encoding: .utf8),
           let old = Int32(text.trimmingCharacters(in: .whitespacesAndNewlines)),
           old != getpid(), isOurDaemon(old) {
            kill(old, SIGTERM)
            usleep(400_000)
            kill(old, SIGKILL)
            Log.info("replaced the previous instance")
        }
        try? String(getpid()).write(to: pidFile, atomically: true, encoding: .utf8)
    }

    static func release(dataDir: URL) {
        let pidFile = dataDir.appendingPathComponent("daemon.pid")
        if let text = try? String(contentsOf: pidFile, encoding: .utf8),
           text.trimmingCharacters(in: .whitespacesAndNewlines) == String(getpid()) {
            try? FileManager.default.removeItem(at: pidFile)
        }
    }
}
