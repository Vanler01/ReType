"""
py2app configuration for Retype.app — run through build_app.sh, not directly.

The bundle carries its own copy of Python, so the Accessibility grant belongs
to Retype.app instead of Homebrew's python3 (which a `brew upgrade` moves,
silently revoking the grant). LSUIElement keeps it out of the Dock; panel.py
gives it a Dock icon only while the History / My Words window is open.
"""
from pathlib import Path

from setuptools import setup

VERSION = "0.7.4"

OPTIONS = {
    "argv_emulation": False,
    "plist": {
        "CFBundleName": "Retype",
        "CFBundleDisplayName": "Retype",
        "CFBundleExecutable": "Retype",
        "CFBundleIdentifier": "com.user.retype",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "LSUIElement": True,
        "LSMinimumSystemVersion": "12.0",
        "NSHumanReadableCopyright": "Personal use",
    },
    # The whole package, so its bundled word lists (words_th.txt,
    # tnc_freq.txt) ship inside the app.
    "packages": ["pythainlp"],
    "includes": [
        "keyboard_map", "updater", "settings", "overlay", "procutil",
        "paths", "logutil", "caret", "statusbar",
        "jsonstore", "lexicon", "history", "personal", "panel", "mixed",
    ],
    "excludes": ["tkinter", "unittest", "pydoc", "test", "pytest"],
}

# build_app.sh renders this from an SF Symbol before py2app runs. Building
# without it is fine — the bundle just gets the generic app icon.
_ICON = Path(__file__).resolve().parent / "assets" / "Retype.icns"
if _ICON.exists():
    OPTIONS["iconfile"] = str(_ICON)

setup(
    name="Retype",
    version=VERSION,
    app=["main.py"],
    options={"py2app": OPTIONS},
)
