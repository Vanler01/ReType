#!/usr/bin/env bash
# Install Retype as a background LaunchAgent (auto-starts on login).

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="$(which python3)"
PLIST_NAME="com.user.retype"
PLIST_PATH="$HOME/Library/LaunchAgents/${PLIST_NAME}.plist"
LOG_DIR="$HOME/Library/Logs"

# The app was called ENTHswap until v0.6.5.
OLD_PLIST_NAME="com.user.en-th-word-swap"
OLD_PLIST_PATH="$HOME/Library/LaunchAgents/${OLD_PLIST_NAME}.plist"

echo "=== Retype installer ==="
echo "Script: $SCRIPT_DIR/main.py"
echo "Python: $PYTHON"

# ── Take down the version that was called ENTHswap ───────────────────────────
# Its plist would keep starting a second daemon at every login, and its symlink
# would keep shadowing the new command.
if [ -f "$OLD_PLIST_PATH" ] || [ -L /usr/local/bin/ENTHswap ]; then
    echo ""
    echo "──────────────────────────────────────────────────────────────"
    echo "  พบตัวเก่าชื่อ ENTHswap — กำลังถอนออกให้"
    launchctl bootout "gui/$(id -u)/${OLD_PLIST_NAME}" 2>/dev/null || true
    launchctl unload -w "$OLD_PLIST_PATH" 2>/dev/null || true
    launchctl enable "gui/$(id -u)/${OLD_PLIST_NAME}" 2>/dev/null || true
    rm -f "$OLD_PLIST_PATH" 2>/dev/null || true
    rm -f /usr/local/bin/ENTHswap 2>/dev/null \
        || sudo rm -f /usr/local/bin/ENTHswap 2>/dev/null || true
    echo "  ✓ ถอน LaunchAgent และคำสั่งเดิมแล้ว"
    echo ""
    echo "  หมายเหตุ: แอปเปลี่ยนชื่อ macOS จึงถือว่าเป็นคนละแอป"
    echo "  → เดี๋ยวจะต้องกดอนุญาต Accessibility ให้ Retype อีกครั้ง"
    echo "  → ส่วน ENTHswap ในรายการนั้น ลบทิ้งได้เลย"
    echo "  (ประวัติการสลับคำและคลังคำของเดิมยังอยู่ครบ ไม่ต้องตั้งใหม่)"
    echo "──────────────────────────────────────────────────────────────"
fi

# ── CLI symlink ───────────────────────────────────────────────────────────────
chmod +x "$SCRIPT_DIR/retype"
if [ -d /usr/local/bin ]; then
    if ln -sf "$SCRIPT_DIR/retype" /usr/local/bin/retype 2>/dev/null; then
        echo "CLI:    retype → /usr/local/bin/retype"
    elif sudo ln -sf "$SCRIPT_DIR/retype" /usr/local/bin/retype 2>/dev/null; then
        echo "CLI:    retype → /usr/local/bin/retype  (via sudo)"
    else
        echo "Note:   Could not write to /usr/local/bin — run manually:"
        echo "        sudo ln -sf \"$SCRIPT_DIR/retype\" /usr/local/bin/retype"
    fi
else
    echo "Note:   /usr/local/bin not found — add $SCRIPT_DIR to PATH to use retype"
fi

# ── Auto-start preference ─────────────────────────────────────────────────────
echo ""
echo "──────────────────────────────────────────────────────────────"
echo "  เริ่มโปรแกรมอัตโนมัติหลัง login?"
echo ""
echo "  [1]  ใช่ — เริ่มอัตโนมัติทุกครั้งที่ login  (แนะนำ)"
echo "  [2]  ไม่ — เปิดใช้งานเองผ่าน terminal  (retype)"
echo "──────────────────────────────────────────────────────────────"
echo ""
# The answer may come as the first argument (`install.sh 1` / `install.sh 2`),
# e.g. when run without a terminal. With no terminal and no argument, `read`
# would hit EOF and `set -e` would stop the install silently — use the default.
_autostart="${1:-}"
if [ -z "$_autostart" ]; then
    if [ -t 0 ]; then
        read -rp "  เลือก [1/2]  (Enter = 1): " _autostart || true
    else
        echo "  (ไม่มี terminal ให้ตอบ — ใช้ค่าเริ่มต้น 1 · ระบุเองได้: install.sh 2)"
    fi
fi
_autostart="${_autostart:-1}"
if [ "$_autostart" != "1" ] && [ "$_autostart" != "2" ]; then
    echo "  ตัวเลือกต้องเป็น 1 หรือ 2 (ได้ '$_autostart')"
    exit 1
fi
echo "  → $_autostart"
echo ""

# Save preference to settings.json
mkdir -p "$SCRIPT_DIR/cache"
"$PYTHON" - <<PYEOF
import json
p = "$SCRIPT_DIR/cache/settings.json"
d = {}
try:
    with open(p) as f:
        d = json.load(f)
except Exception:
    pass
d["auto_start"] = $( [ "$_autostart" = "2" ] && echo False || echo True )
with open(p, "w") as f:
    json.dump(d, f, indent=2)
PYEOF

# ── What to run ───────────────────────────────────────────────────────────────
# Prefer the .app from build_app.sh: its bundled Python keeps the Accessibility
# grant across `brew upgrade`. Without it, run main.py with the system python3.
APP_EXEC="$SCRIPT_DIR/dist/Retype.app/Contents/MacOS/Retype"
# The native port (swift/build_app.sh) is the default once it is built;
# RETYPE_IMPL=python keeps the Python daemon, RETYPE_IMPL=swift insists on Swift.
# Same data directory, same LaunchAgent label: the two never run side by side.
SWIFT_EXEC="$SCRIPT_DIR/swift/dist/RetypeSwift.app/Contents/MacOS/RetypeSwift"
if [ -z "${RETYPE_IMPL:-}" ]; then
    if [ -x "$SWIFT_EXEC" ]; then RETYPE_IMPL=swift; else RETYPE_IMPL=python; fi
fi
case "$RETYPE_IMPL" in
    swift|python) ;;
    *) echo "RETYPE_IMPL must be swift or python (got '$RETYPE_IMPL')"; exit 1 ;;
esac
if [ "$RETYPE_IMPL" = "swift" ]; then
    if [ ! -x "$SWIFT_EXEC" ]; then
        echo "RETYPE_IMPL=swift, but $SWIFT_EXEC is missing — run swift/build_app.sh first."
        exit 1
    fi
    PROGRAM_ARGS="        <string>${SWIFT_EXEC}</string>"
    GRANT_TARGET="$SCRIPT_DIR/swift/dist/RetypeSwift.app"
    echo "Run:    RetypeSwift.app (native)"
elif [ -x "$APP_EXEC" ]; then
    PROGRAM_ARGS="        <string>${APP_EXEC}</string>"
    GRANT_TARGET="$SCRIPT_DIR/dist/Retype.app"
    echo "Run:    Retype.app (bundled Python)"
else
    PROGRAM_ARGS="        <string>${PYTHON}</string>
        <string>${SCRIPT_DIR}/main.py</string>"
    GRANT_TARGET="$(dirname "$PYTHON")/python3"
    echo "Run:    main.py with $PYTHON  (run build_app.sh first to use the .app)"
fi

# ── LaunchAgent plist ─────────────────────────────────────────────────────────
# KeepAlive restarts a crash but not a clean exit, so "Quit" in the menu bar
# stays quit. The daemon writes and rotates retype.log itself; launchd only
# captures stray output and tracebacks in retype.launchd.log.
# RETYPE_DATA_DIR keeps the data in this project's cache/ even for the .app.
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST_PATH" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${PLIST_NAME}</string>
    <key>ProgramArguments</key>
    <array>
${PROGRAM_ARGS}
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <dict>
        <key>SuccessfulExit</key>
        <false/>
    </dict>
    <key>WorkingDirectory</key>
    <string>${SCRIPT_DIR}</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>RETYPE_DATA_DIR</key>
        <string>${SCRIPT_DIR}/cache</string>
    </dict>
    <key>StandardOutPath</key>
    <string>${LOG_DIR}/retype.launchd.log</string>
    <key>StandardErrorPath</key>
    <string>${LOG_DIR}/retype.launchd.log</string>
</dict>
</plist>
PLIST
plutil -lint "$PLIST_PATH" >/dev/null

# ── Load agent ────────────────────────────────────────────────────────────────
launchctl unload "$PLIST_PATH" 2>/dev/null || true
if [ "$_autostart" = "2" ]; then
    # The plist stays in LaunchAgents, so launchd would still load it at the
    # next login — record a persistent "disabled" override instead.
    launchctl disable "gui/$(id -u)/${PLIST_NAME}"
    echo "✓ ติดตั้งแล้ว (ไม่เปิด auto-start)"
    echo "  เปิดใช้งาน:             retype"
    echo "  เปิด auto-start ทีหลัง: retype --setting"
else
    launchctl enable "gui/$(id -u)/${PLIST_NAME}"
    launchctl load -w "$PLIST_PATH"
    echo "✓ Installed and started as LaunchAgent."
fi

echo ""
echo "IMPORTANT — grant Accessibility permission:"
echo "  System Settings → Privacy & Security → Accessibility → add:"
echo "    $GRANT_TARGET"
echo "  (the keyboard icon in the menu bar shows ⚠ until it is granted)"
echo ""
echo "Commands:"
echo "  retype --menu       open the menu at the pointer (icon hidden by the notch)"
echo "  retype --stop       stop daemon"
echo "  retype --setting    configure keys / auto-start"
echo "  retype --update     update corpus"
echo "  retype --uninstall  remove LaunchAgent"
echo ""
echo "Logs: $LOG_DIR/retype.log"
