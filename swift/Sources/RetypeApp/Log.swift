import Foundation
import RetypeCore

/// logutil.py: ~/Library/Logs/retype.log, rotated at 512 KB × 3.
/// Rule for every caller: counts, modes and outcomes — never a word, a
/// character, or anything else the user typed.
enum Log {
    static let maxBytes = 512 * 1024
    static let backups = 3
    private static let queue = DispatchQueue(label: "retype.log")
    private static let formatter: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd HH:mm:ss,SSS"
        return f
    }()

    static func info(_ message: String) { write("INFO", message) }
    static func warning(_ message: String) { write("WARNING", message) }

    private static func write(_ level: String, _ message: String) {
        let line = "\(formatter.string(from: Date())) \(level) retype-swift: \(message)\n"
        queue.async {
            let url = Paths.logFile
            try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(),
                                                     withIntermediateDirectories: true)
            rotateIfNeeded(url)
            if let handle = try? FileHandle(forWritingTo: url) {
                handle.seekToEndOfFile()
                handle.write(Data(line.utf8))
                try? handle.close()
            } else {
                try? Data(line.utf8).write(to: url)
            }
            if isatty(STDERR_FILENO) != 0 { FileHandle.standardError.write(Data(line.utf8)) }
        }
    }

    private static func rotateIfNeeded(_ url: URL) {
        let attrs = try? FileManager.default.attributesOfItem(atPath: url.path)
        let size = attrs?[.size] as? Int ?? 0
        guard size >= maxBytes else { return }
        let fm = FileManager.default
        try? fm.removeItem(atPath: url.path + ".\(backups)")
        for i in stride(from: backups - 1, through: 1, by: -1) {
            try? fm.moveItem(atPath: url.path + ".\(i)", toPath: url.path + ".\(i + 1)")
        }
        try? fm.moveItem(atPath: url.path, toPath: url.path + ".1")
    }
}
