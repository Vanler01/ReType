#!/usr/bin/env bash
# Build dist/Retype.app — a self-contained, ad-hoc signed app bundle.
#
# Uses a private virtualenv in build/venv so nothing is installed into the
# system or Homebrew Python. Run install.sh afterwards: it prefers the app when
# dist/Retype.app exists.
#
# Ad-hoc signing ties the Accessibility grant to this exact build: after every
# rebuild, macOS asks for the permission again. A `brew upgrade` no longer
# does, because the bundle carries its own Python.

set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-$(command -v python3)}"
VENV="build/venv"
APP="dist/Retype.app"

# Pinned to the versions the test suite runs against.
DEPS=(
    "py2app==0.28.10"
    "pyobjc-core==12.1"
    "pyobjc-framework-Cocoa==12.1"
    "pyobjc-framework-Quartz==12.1"
    "pyobjc-framework-ApplicationServices==12.1"
    "pythainlp==5.3.4"
)

echo "=== Retype.app build ==="
# /usr/bin/python3 (Xcode tools) is 3.9 — too old for this code; say so plainly.
if ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    echo "Need Python 3.10+; '$PYTHON' is $("$PYTHON" -V 2>&1)."
    echo "Run with e.g.: PYTHON=/opt/homebrew/bin/python3 bash build_app.sh"
    exit 1
fi
if [ ! -x "$VENV/bin/python" ]; then
    echo "Creating build virtualenv with ${PYTHON}..."
    "$PYTHON" -m venv "$VENV"
fi
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet "${DEPS[@]}"

# The icon is rendered from an SF Symbol, not checked in. A failure here is
# cosmetic: setup_app.py simply leaves iconfile unset.
"$VENV/bin/python" tools/make_icon.py assets/Retype.icns \
    || echo "Note:   could not render the app icon — building without one."

# dist/ENTHswap.app is what this app was called before v0.6.5. Leaving one
# next to the new bundle is only confusing — nothing points at it any more.
rm -rf "$APP" dist/ENTHswap.app build/bdist
"$VENV/bin/python" setup_app.py py2app --dist-dir dist --bdist-base build/bdist >build/py2app.log 2>&1 \
    || { echo "py2app failed — see build/py2app.log"; tail -20 build/py2app.log; exit 1; }

codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

echo "✓ Built and ad-hoc signed: $APP ($(du -sh "$APP" | cut -f1))"
echo "  Next: bash install.sh  (the LaunchAgent will run the app)"
echo "  Then grant Accessibility to Retype.app when macOS asks."
