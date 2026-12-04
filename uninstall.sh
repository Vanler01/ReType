#!/usr/bin/env bash
# Remove Retype's LaunchAgent and CLI. Data in cache/ is left alone.

# The app was called ENTHswap until v0.6.5; take either one down.
for NAME in com.user.retype com.user.en-th-word-swap; do
    PLIST="$HOME/Library/LaunchAgents/${NAME}.plist"
    [ -f "$PLIST" ] || continue
    launchctl bootout "gui/$(id -u)/${NAME}" 2>/dev/null || true
    launchctl unload -w "$PLIST" 2>/dev/null && echo "Stopped agent: $NAME"
    # Clear the "disabled" override, or a later re-install is ignored at login.
    launchctl enable "gui/$(id -u)/${NAME}" 2>/dev/null || true
    rm -f "$PLIST" && echo "Removed plist: $NAME"
done

for CMD in retype ENTHswap; do
    [ -e "/usr/local/bin/$CMD" ] || [ -L "/usr/local/bin/$CMD" ] || continue
    rm -f "/usr/local/bin/$CMD" 2>/dev/null && echo "Removed $CMD CLI."
done
