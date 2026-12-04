"""
Logging for the daemon — timestamped, size-rotated, never user input.

The daemon writes its own log file and rotates it. launchd's StandardOutPath
points at a separate file (see install.sh) that only catches crashes and
tracebacks, because launchd holds that file open and it cannot be rotated
from inside the process.

Rule for every caller: log counts, modes and outcomes — never a word, a
character, or anything else the user typed.
"""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILE = Path.home() / "Library" / "Logs" / "retype.log"
MAX_BYTES = 512 * 1024
BACKUP_COUNT = 3
_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

log = logging.getLogger("retype")


def setup_logging(log_file: Path = LOG_FILE) -> None:
    """Send the "retype" logger to a rotating file, and to stderr as well when
    run from a terminal. Safe to call more than once."""
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    log.propagate = False
    formatter = logging.Formatter(_FORMAT)
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = RotatingFileHandler(
            log_file, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
        )
    except OSError:
        # A log we cannot open must never stop the daemon.
        handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)
    log.addHandler(handler)
    if sys.stderr.isatty() and not isinstance(handler, logging.StreamHandler):
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(formatter)
        log.addHandler(console)
