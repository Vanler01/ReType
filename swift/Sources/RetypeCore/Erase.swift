import Foundation

/// erase.py: how many Backspace presses erase text in the app in front (v0.7.3).
///
/// AppKit apps and Safari remove one code point per press; Zed removes a whole
/// grapheme cluster, so the 6 presses sent for "ยัะ้นื" (3 clusters) ate the
/// 3 characters before the word. The engine speaks in code points; the host
/// turns that into presses here.
public enum Erase {
    /// erase.CLUSTER_APPS — measured 2026-10-02.
    public static let clusterApps: Set<String> = ["dev.zed.Zed", "dev.zed.Zed-Preview"]

    /// erase._extends: belongs to the cluster before it.
    static func extends(_ s: Unicode.Scalar) -> Bool {
        switch s.value {
        case 0x0E33, 0x0EB3, 0x200D, 0xFE00...0xFE0F: return true
        default: break
        }
        switch s.properties.generalCategory {
        case .nonspacingMark, .enclosingMark, .spacingMark: return true
        default: return false
        }
    }

    /// erase.cluster_count — counted the Python way, not with Swift's Character,
    /// so the ports agree row for row (golden/erase.jsonl).
    public static func clusterCount(_ text: String) -> Int {
        var count = 0
        for (i, s) in text.unicodeScalars.enumerated() where i == 0 || !extends(s) {
            count += 1
        }
        return count
    }

    public static func byCluster(_ bundleID: String?) -> Bool {
        guard let id = bundleID, !id.isEmpty else { return false }
        return clusterApps.contains(id)
    }

    /// erase.presses + main._erase_presses: n code points of `erased`, falling
    /// back to n when the text does not match.
    public static func presses(_ erased: String, count n: Int, cluster: Bool) -> Int {
        guard erased.unicodeScalars.count == n else { return n }
        return cluster ? clusterCount(erased) : n
    }
}
