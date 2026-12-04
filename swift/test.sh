#!/usr/bin/env bash
# Run the Swift tests. XCTest ships with Xcode, not the Command Line Tools
# this machine's xcode-select points at, so point at Xcode for this command
# only instead of changing the system setting.
set -euo pipefail
cd "$(dirname "$0")"
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
exec swift test "$@"
