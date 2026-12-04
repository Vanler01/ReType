"""The golden vectors the Swift port is tested against must describe the
Python rules as they are now. Change a rule without re-running
`python3 tools/export_golden.py` and this fails — the port would otherwise be
held to a specification that no longer exists."""
import platform
import subprocess
import sys
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(platform.system() != "Darwin", reason="exports with macOS's spell checker")
def test_golden_files_match_the_python_rules():
    result = subprocess.run([sys.executable, str(_DIR / "tools" / "export_golden.py"), "--check"],
                            capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, (
        "golden files are stale — run: python3 tools/export_golden.py\n" + result.stdout)
