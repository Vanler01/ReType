"""
Process helpers shared by the daemon (main.py) and the CLI (retype).

A PID file can outlive its process (crash, power loss, reboot). The PID in it
may then belong to an unrelated app, so nothing may be signalled on the PID
file's word alone — confirm the process is really ours first.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

_DIR = Path(__file__).resolve().parent

#: Every name this daemon has shipped under. The old one stays until v0.8:
#: right after the rename a v0.6.0 daemon may still be running, and if we do
#: not recognise it `_kill_existing` leaves it alone — two event taps then
#: rewrite the same word twice.
NAMES = ("retype", "ENTHswap")

#: The native port's executable, as `ps` shows it.
SWIFT_EXEC = "/RetypeSwift.app/Contents/MacOS/RetypeSwift"


def swift_daemon_pids() -> list[int]:
    """This user's running RetypeSwift apps (any copy of the bundle), [] on any failure.

    Read from the process list rather than the PID file, so a Swift app started
    with another data directory is seen too. `comm=` is the executable path alone,
    so a path with a space in it still matches, and `vim <that path>` does not.
    """
    try:
        out = subprocess.run(
            ["ps", "-U", str(os.getuid()), "-o", "pid=,comm="],
            capture_output=True, text=True, timeout=2, check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    pids = []
    for line in out.splitlines():
        pid_text, _, exe = line.strip().partition(" ")
        if pid_text.isdigit() and exe.strip().endswith(SWIFT_EXEC):
            pids.append(int(pid_text))
    return pids


#: The matching .app executable paths, newest first.
_BUNDLE_EXECS = ("/Retype.app/Contents/MacOS/Retype",
                 "/RetypeSwift.app/Contents/MacOS/RetypeSwift",   # the native port
                 "/ENTHswap.app/Contents/MacOS/ENTHswap")


def is_our_daemon(pid: int) -> bool:
    """True only if `pid` is alive and running this project's daemon.

    The daemon runs as `.../Retype.app/Contents/MacOS/Retype` (the built app),
    `python3 <dir>/main.py` (LaunchAgent without the app) or `python3
    .../retype` (CLI, possibly via the /usr/local/bin symlink). Any failure to
    inspect the process counts as "not ours".
    """
    try:
        out = subprocess.run(
            ["ps", "-o", "command=", "-p", str(pid)],
            capture_output=True, text=True, timeout=2, check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    tokens = out.split()
    if not tokens:
        return False
    # The .app from build_app.sh: its own executable, not a python interpreter.
    if any(tokens[0].endswith(exe) for exe in _BUNDLE_EXECS):
        return True
    # The interpreter must be Python (not, say, `vim retype`), and one of its
    # arguments must be our script — matched as a whole argument, not a substring.
    if not Path(tokens[0]).name.lower().startswith("python"):
        return False
    main_py = str(_DIR / "main.py")
    return any(t == main_py or Path(t).name in NAMES for t in tokens[1:])
