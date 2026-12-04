import XCTest
@testable import RetypeCore

final class SmokeTests: XCTestCase {
    func testSpecVersion() {
        XCTAssertEqual(specVersion, "0.8.1")
    }
}
