import XCTest
@testable import RetypeCore

/// v0.7.3: Zed deletes a grapheme cluster per Backspace.
final class EraseTests: XCTestCase {
    func testEveryGoldenRow() {
        let rows = GoldenTests.rows("erase.jsonl")
        XCTAssertGreaterThan(rows.count, 2500, "golden/erase.jsonl missing")
        for row in rows {
            let text = row["text"] as! String
            XCTAssertEqual(text.unicodeScalars.count, row["codepoints"] as! Int, text)
            XCTAssertEqual(Erase.clusterCount(text), row["clusters"] as! Int, text)
        }
    }

    func testMeasuredInZed() {
        XCTAssertEqual(Erase.presses("ยัะ้นื", count: 6, cluster: true), 3)
        XCTAssertEqual(Erase.presses("ยัะ้นื", count: 6, cluster: false), 6)
        XCTAssertEqual(Erase.presses("ดนสกำพ", count: 6, cluster: true), 5)
        XCTAssertTrue(Erase.byCluster("dev.zed.Zed"))
        XCTAssertFalse(Erase.byCluster("com.apple.TextEdit"))
        XCTAssertFalse(Erase.byCluster(nil))
    }

    func testMismatchFallsBackToTheCount() {
        XCTAssertEqual(Erase.presses("abc", count: 4, cluster: true), 4)
    }
}
