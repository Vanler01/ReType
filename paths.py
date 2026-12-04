"""
Where the daemon keeps its data (settings, learned exclusions, slang cache,
PID file).

Run from source, that is the project's own `cache/` — the shared build-features
convention. Inside the .app bundle `__file__` points into the signed bundle,
which must never be written to, so the LaunchAgent passes the project's cache
directory in `RETYPE_DATA_DIR` (see install.sh). A bundle started any other way
falls back to Application Support.

The app was called ENTHswap until v0.6.5. Both the old environment variable and
the old Application Support directory are still honoured, because a LaunchAgent
plist written by the old installer may still be setting the first, and the
second holds the user's history and personal dictionary.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "Retype"
ENV_VAR = "RETYPE_DATA_DIR"

#: Pre-v0.6.5 names, kept until v0.8.
OLD_APP_NAME = "en-th-word-swap"
OLD_ENV_VAR = "ENTH_DATA_DIR"

_SUPPORT = Path.home() / "Library" / "Application Support"


def _migrate(old: Path, new: Path) -> None:
    """Move a pre-rename Application Support directory to the new name.

    Only when the new one does not exist yet: whatever is already there was
    written by this version and must never be overwritten by older data.
    """
    try:
        if not old.is_dir() or new.exists():
            return
        new.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old), str(new))
    except OSError:
        pass        # a data directory we cannot move must not stop the daemon


def _data_dir() -> Path:
    env = os.environ.get(ENV_VAR) or os.environ.get(OLD_ENV_VAR)
    if env:
        return Path(env).expanduser()
    if getattr(sys, "frozen", False):   # py2app sets sys.frozen in the bundle
        new = _SUPPORT / APP_NAME
        _migrate(_SUPPORT / OLD_APP_NAME, new)
        return new
    return Path(__file__).resolve().parent / "cache"


DATA_DIR = _data_dir()
