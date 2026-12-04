#!/usr/bin/env bash
# Build dist/RetypeSwift.app from the Swift package.
#
# Signs with the "Retype Dev" certificate when the login keychain has one —
# a stable identity, so the Accessibility grant survives rebuilds — and
# ad-hoc otherwise (the grant is then asked for again after every build,
# as with the Python app). See CLAUDE.md, "Swift port".
set -euo pipefail
cd "$(dirname "$0")"
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"

VERSION="$(sed -n 's/^public let specVersion = "\(.*\)"/\1/p' Sources/RetypeCore/Version.swift)"
APP="dist/RetypeSwift.app"
IDENTITY="${RETYPE_SIGN_IDENTITY:-Retype Dev}"

echo "=== RetypeSwift.app ${VERSION} ==="
swift build -c release --product RetypeApp
BIN="$(swift build -c release --show-bin-path)"

# A fresh bundle every time: replacing a signed binary in place makes the
# kernel keep the old signature for that inode (OS_REASON_CODESIGNING).
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BIN/RetypeApp" "$APP/Contents/MacOS/RetypeSwift"
cp -R "$BIN/Retype_RetypeCore.bundle" "$APP/Contents/Resources/"
if [ -f ../assets/Retype.icns ]; then
    cp ../assets/Retype.icns "$APP/Contents/Resources/Retype.icns"
fi
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>RetypeSwift</string>
    <key>CFBundleDisplayName</key><string>Retype</string>
    <key>CFBundleExecutable</key><string>RetypeSwift</string>
    <key>CFBundleIdentifier</key><string>com.user.retype.swift</string>
    <key>CFBundleIconFile</key><string>Retype.icns</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>${VERSION}</string>
    <key>CFBundleVersion</key><string>${VERSION}</string>
    <key>LSMinimumSystemVersion</key><string>12.0</string>
    <key>LSUIElement</key><true/>
    <key>NSHumanReadableCopyright</key><string>Personal use</string>
</dict>
</plist>
PLIST

# No -v: a self-signed certificate is listed as CSSMERR_TP_NOT_TRUSTED, yet codesign
# signs with it, and the signature pins that certificate (stable across rebuilds).
if security find-identity -p codesigning | grep -q "\"$IDENTITY\""; then
    codesign --force --deep --options runtime --sign "$IDENTITY" "$APP"
    echo "✓ signed with \"$IDENTITY\" (Accessibility grant survives rebuilds)"
else
    codesign --force --deep --sign - "$APP"
    echo "✓ ad-hoc signed — no \"$IDENTITY\" certificate yet, so macOS asks for"
    echo "  Accessibility again after every build (see CLAUDE.md, Swift port)"
fi
codesign --verify --deep --strict "$APP"
du -sh "$APP"
