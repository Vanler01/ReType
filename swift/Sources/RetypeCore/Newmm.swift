import Foundation

// PyThaiNLP's default word tokenizer ("newmm": maximal matching constrained by
// Thai Character Cluster boundaries), ported from pythainlp/tokenize/newmm.py
// and tcc_p.py (pythainlp 5.3.4, Apache-2.0, © PyThaiNLP Project).
//
// Apple's NLTokenizer was measured first and agreed with it on only 92.2% of
// the phrase decisions in golden/phrase.jsonl (2026-09-26) — it splits "หมาล่า"
// into "หมา" + "ล่า", for one — so the rule the Python daemon was tuned
// against is ported instead. Only what `word_tokenize(thai,
// keep_whitespace=False)` does for an all-Thai string is needed: the
// non-Thai and whitespace paths are kept only as far as `_onecut` uses them.

enum Newmm {
    /// tcc_p._RE_TCC with its placeholders expanded, in the same order —
    /// alternation is first-match, so order is behaviour.
    static let tccPattern: NSRegularExpression = {
        let rules = """
        เc็ck
        เcctาะk
        เccีtยะk
        เccีtย(?=[เ-ไก-ฮ]|$)k
        เcc็ck
        เcิc์ck
        เcิtck
        เcีtยะ?k
        เcืtอะ?k
        เc[ิีุู]tย(?=[เ-ไก-ฮ]|$)k
        เctา?ะ?k
        cัtวะk
        c[ัื]tc[ุิะ]?k
        c[ิุู]์
        c[ะ-ู]tk
        cรรc์
        c็
        ct[ะาำ]?k
        ck
        แc็c
        แcc์
        แctะ
        แcc็c
        แccc์
        โctะ
        [เ-ไ]ct
        ก็
        อึ
        หึ
        """
        let dSara = "อูอุ".replacingOccurrences(of: "อ", with: "")
        let expanded = rules.split(separator: "\n").map { rule in
            String(rule)
                .replacingOccurrences(of: "k", with: "(cc?[dิ]?[์])?")
                .replacingOccurrences(of: "c", with: "[ก-ฮ]")
                .replacingOccurrences(of: "t", with: "[่-๋]?")
                .replacingOccurrences(of: "d", with: dSara)
        }
        // swiftlint:disable:next force_try
        return try! NSRegularExpression(pattern: expanded.joined(separator: "|"))
    }()

    /// newmm._PAT_NONTHAI.
    static let nonThai: NSRegularExpression = {
        // swiftlint:disable:next force_try
        try! NSRegularExpression(pattern:
            "[-a-zA-Z]+|\\d+([,\\.]\\d+)*|[ \\t]+|\\r?\\n|[^\\u0E00-\\u0E7F \\t\\r\\n]+")
    }()

    /// newmm._PAT_THAI_TWOCHARS: a whole word of at most two consonants.
    static func isThaiTwoChars(_ word: [String]) -> Bool {
        word.count <= 2 && word.allSatisfy { ch in
            guard let v = ch.unicodeScalars.first?.value else { return false }
            return v >= 0x0E01 && v <= 0x0E2E
        }
    }

    /// Length (in UTF-16 units) of a first-match of `regex` anchored at `utf16Offset`.
    private static func anchoredMatch(_ regex: NSRegularExpression, in text: NSString,
                                      at utf16Offset: Int) -> Int? {
        let range = NSRange(location: utf16Offset, length: text.length - utf16Offset)
        guard let m = regex.firstMatch(in: text as String, options: [.anchored], range: range)
        else { return nil }
        return m.range.length
    }

    /// tcc_p.tcc_pos_array: `valid[i]` when a cluster ends at scalar `i`.
    static func tccPositions(_ chars: [String]) -> [Bool] {
        var valid = [Bool](repeating: false, count: chars.count + 1)
        // Thai lives in the BMP: one scalar is one UTF-16 unit, so offsets agree.
        let text = chars.joined() as NSString
        var p = 0
        while p < chars.count {
            // Python matches against text[p:], so "$" means the end of the text
            // and look-ahead cannot see before p; an anchored range from p is the same.
            let n = anchoredMatch(tccPattern, in: text, at: p).flatMap { $0 > 0 ? $0 : nil } ?? 1
            p += n
            valid[p] = true
        }
        return valid
    }

    /// Trie.prefixes(text, start): dictionary words starting at `start`, shortest first.
    static func prefixes(_ chars: [String], _ start: Int, lexicon: Lexicon) -> [Int] {
        var lengths: [Int] = []
        var candidate = ""
        let limit = min(chars.count, start + lexicon.maxThaiWordLen)
        var i = start
        while i < limit {
            candidate += chars[i]
            if lexicon.thaiWords.contains(candidate) { lengths.append(i + 1 - start) }
            i += 1
        }
        return lengths
    }

    /// newmm._bfs_paths_graph — the first path BFS reaches `goal` by.
    static func bfsFirstPath(_ graph: [Int: [Int]], start: Int, goal: Int) -> [Int]? {
        var visited: Set<Int> = [start]
        var queue: [(Int, [Int])] = [(start, [start])]
        var head = 0
        while head < queue.count {
            let (vertex, path) = queue[head]
            head += 1
            for pos in graph[vertex] ?? [] {
                if pos == goal { return path + [pos] }
                if !visited.contains(pos) {
                    visited.insert(pos)
                    queue.append((pos, path + [pos]))
                }
            }
        }
        return nil
    }

    static let maxGraphSize = 50

    /// newmm._onecut, collected into a list.
    static func segment(_ text: String, lexicon: Lexicon) -> [String] {
        let chars = text.pyChars
        let n = chars.count
        guard n > 0 else { return [] }
        let ns = chars.joined() as NSString
        let valid = tccPositions(chars)
        var tokens: [String] = []
        var graph: [Int: [Int]] = [:]
        var graphSize = 0
        var posList: [Int] = [0]      // a min-heap in Python; only min and count are used
        var endPos = 0

        func slice(_ a: Int, _ b: Int) -> String { chars[a..<b].joined() }

        while let first = posList.min(), first < n {
            posList.remove(at: posList.firstIndex(of: first)!)
            let beginPos = first
            for length in prefixes(chars, beginPos, lexicon: lexicon) {
                let candidate = beginPos + length
                if valid[candidate] {
                    graph[beginPos, default: []].append(candidate)
                    graphSize += 1
                    if !posList.contains(candidate) { posList.append(candidate) }
                    if graphSize > maxGraphSize { break }
                }
            }
            if posList.count == 1 {
                guard let path = bfsFirstPath(graph, start: endPos, goal: posList[0]) else {
                    // Python would raise StopIteration here; it cannot happen for a
                    // graph built from endPos, but never loop forever on it.
                    tokens.append(slice(endPos, posList[0]))
                    endPos = posList[0]
                    graph.removeAll(); graphSize = 0
                    continue
                }
                graphSize = 0
                graph.removeAll()
                for pos in path.dropFirst() {
                    tokens.append(slice(endPos, pos))
                    endPos = pos
                }
            } else if posList.isEmpty {
                if let m = anchoredMatch(nonThai, in: ns, at: beginPos), m > 0 {
                    endPos = beginPos + m
                } else {
                    var found = false
                    var pos = beginPos + 1
                    while pos < n {
                        if valid[pos] {
                            let words = prefixes(chars, pos, lexicon: lexicon).filter { len in
                                valid[pos + len] && !isThaiTwoChars(Array(chars[pos..<(pos + len)]))
                            }
                            if !words.isEmpty { endPos = pos; found = true; break }
                            if let m = anchoredMatch(nonThai, in: ns, at: pos), m > 0 {
                                endPos = pos; found = true; break
                            }
                        }
                        pos += 1
                    }
                    if !found { endPos = n }
                }
                graphSize = 0
                graph.removeAll()
                tokens.append(slice(beginPos, endPos))
                posList.append(endPos)
            }
        }
        // word_tokenize(keep_whitespace=False) drops whitespace-only tokens.
        return tokens.filter { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    }
}
