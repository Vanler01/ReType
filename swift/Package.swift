// swift-tools-version:6.0
// Retype, native macOS port (phase 2). The Python daemon one directory up is
// the specification: every rule here is ported from it and checked against
// the golden vectors it exports (../golden, tools/export_golden.py).
import PackageDescription

let package = Package(
    name: "Retype",
    platforms: [.macOS(.v12)],
    products: [
        .executable(name: "RetypeApp", targets: ["RetypeApp"]),
        .executable(name: "retype-bench", targets: ["retype-bench"]),
        .library(name: "RetypeCore", targets: ["RetypeCore"]),
    ],
    targets: [
        // Pure logic, Foundation only: testable without an event tap.
        .target(name: "RetypeCore", resources: [.copy("Resources")]),
        // AppKit/Quartz glue around a C event-tap callback on the main run
        // loop: Swift 5 mode, so strict concurrency checking does not fight it.
        // macOS services the app and the benchmark share (NSSpellChecker).
        .target(name: "RetypeMac", dependencies: ["RetypeCore"]),
        .executableTarget(name: "RetypeApp", dependencies: ["RetypeCore", "RetypeMac"],
                          swiftSettings: [.swiftLanguageMode(.v5)]),
        .executableTarget(name: "retype-bench", dependencies: ["RetypeCore", "RetypeMac"],
                          swiftSettings: [.swiftLanguageMode(.v5)]),
        .testTarget(name: "RetypeCoreTests", dependencies: ["RetypeCore"]),
    ]
)
