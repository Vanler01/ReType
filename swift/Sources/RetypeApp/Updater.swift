import Foundation
import RetypeCore

/// updater.py's network part: the Wiktionary internet-slang list, at most once
/// per 24 h. The only network access in the app; it sends nothing typed.
enum Updater {
    static let interval: TimeInterval = 86_400
    static let categories = ["English_internet_slang", "English_text_messaging_abbreviations",
                             "English_internet_abbreviations"]

    static func runIfDue(dataDir: URL, onDone: @escaping () -> Void) {
        let metaURL = dataDir.appendingPathComponent("meta.json")
        var meta = JSONStore.read(metaURL)
        let last = meta["last_update"] as? Double ?? 0
        guard Date().timeIntervalSince1970 - last >= interval else { return }
        DispatchQueue.global(qos: .utility).async {
            Log.info("updater: refreshing EN internet-slang list")
            var words = Set<String>()
            for category in categories { words.formUnion(fetch(category)) }
            if !words.isEmpty {
                try? words.sorted().joined(separator: "\n")
                    .write(to: dataDir.appendingPathComponent("en_internet.txt"),
                           atomically: true, encoding: .utf8)
                meta["en_slang_count"] = words.count
            }
            meta["last_update"] = Date().timeIntervalSince1970
            try? JSONStore.write(metaURL, meta)
            if words.isEmpty {
                Log.warning("updater: EN internet fetch failed — kept the previous list")
            } else {
                Log.info("updater: done — EN internet: \(words.count) words")
                DispatchQueue.main.async(execute: onDone)
            }
        }
    }

    private static func fetch(_ category: String) -> [String] {
        let base = "https://en.wiktionary.org/w/api.php?action=query&list=categorymembers"
            + "&cmtitle=Category:\(category)&cmlimit=500&format=json"
        var words: [String] = []
        var url = base
        while let u = URL(string: url) {
            var request = URLRequest(url: u, timeoutInterval: 8)
            request.setValue("Retype/1.0", forHTTPHeaderField: "User-Agent")
            guard let data = syncData(request),
                  let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
            else { break }
            let members = (json["query"] as? [String: Any])?["categorymembers"]
                as? [[String: Any]] ?? []
            for m in members where (m["ns"] as? Int) == 0 {
                let t = ((m["title"] as? String) ?? "").lowercased()
                    .trimmingCharacters(in: .whitespaces)
                let bare = t.replacingOccurrences(of: "-", with: "")
                    .replacingOccurrences(of: "'", with: "").replacingOccurrences(of: ".", with: "")
                if (1...12).contains(t.pyCount) && bare.pyIsAlpha { words.append(t) }
            }
            guard let cont = (json["continue"] as? [String: Any])?["cmcontinue"] as? String,
                  let escaped = cont.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed)
            else { break }
            url = base + "&cmcontinue=\(escaped)"
        }
        return words
    }

    private static func syncData(_ request: URLRequest) -> Data? {
        let done = DispatchSemaphore(value: 0)
        var result: Data?
        URLSession.shared.dataTask(with: request) { data, response, _ in
            if (response as? HTTPURLResponse)?.statusCode == 200 { result = data }
            done.signal()
        }.resume()
        _ = done.wait(timeout: .now() + 10)
        return result
    }
}

