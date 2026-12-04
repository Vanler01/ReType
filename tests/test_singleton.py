"""Tests for _claim_singleton() PID locking (BUG-10).

PyObjC modules are mocked so main imports without a real event tap. os.kill,
fcntl.flock and time.sleep are mocked so no process is signalled and no real
lock is taken; _PID_FILE/_LOCK_FILE point at a tmp dir.
"""
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

_MOCK_MODULES = [
    "Quartz", "AppKit", "CoreFoundation",
    "PyObjCTools", "PyObjCTools.AppHelper",
    "ApplicationServices", "Foundation",
]
for _m in _MOCK_MODULES:
    if _m not in sys.modules:
        sys.modules[_m] = MagicMock()

sys.path.insert(0, str(Path(__file__).parent.parent))

import main as _main_mod


def _point_at_tmp(monkeypatch, tmp_path):
    monkeypatch.setattr(_main_mod, "_PID_FILE", tmp_path / "daemon.pid")
    monkeypatch.setattr(_main_mod, "_LOCK_FILE", tmp_path / "daemon.lock")


class TestClaimSingleton:
    def test_no_existing_pid_writes_own_pid(self, tmp_path, monkeypatch):
        _point_at_tmp(monkeypatch, tmp_path)
        with patch("os.kill") as kill:
            _main_mod._claim_singleton()
        kill.assert_not_called()
        assert (tmp_path / "daemon.pid").read_text() == str(os.getpid())

    def test_existing_pid_is_killed_then_own_pid_written(self, tmp_path, monkeypatch):
        _point_at_tmp(monkeypatch, tmp_path)
        (tmp_path / "daemon.pid").write_text("999999")
        monkeypatch.setattr(_main_mod, "is_our_daemon", lambda pid: True)
        with patch("os.kill") as kill, patch("time.sleep"):
            _main_mod._claim_singleton()
        # First signal targets the old pid (SIGTERM), then a SIGKILL fallback.
        assert kill.call_args_list[0][0][0] == 999999
        assert (tmp_path / "daemon.pid").read_text() == str(os.getpid())

    def test_stale_pid_of_another_app_is_not_killed(self, tmp_path, monkeypatch):
        # After a crash or reboot the recorded PID can belong to an unrelated
        # app — it must never be signalled, and we still take over the file.
        _point_at_tmp(monkeypatch, tmp_path)
        (tmp_path / "daemon.pid").write_text("999999")
        monkeypatch.setattr(_main_mod, "is_our_daemon", lambda pid: False)
        with patch("os.kill") as kill, patch("time.sleep"):
            _main_mod._claim_singleton()
        kill.assert_not_called()
        assert (tmp_path / "daemon.pid").read_text() == str(os.getpid())


class TestIsOurDaemon:
    """procutil.is_our_daemon() — identifies our daemon by its command line."""

    def _ps_says(self, command):
        import procutil
        result = MagicMock(stdout=command + "\n")
        return patch.object(procutil.subprocess, "run", return_value=result)

    def test_launchagent_command_line_is_ours(self):
        import procutil
        cmd = "/opt/homebrew/bin/python3 %s" % (procutil._DIR / "main.py")
        with self._ps_says(cmd):
            assert procutil.is_our_daemon(123) is True

    def test_cli_command_line_is_ours(self):
        import procutil
        with self._ps_says("python3 /usr/local/bin/retype"):
            assert procutil.is_our_daemon(123) is True

    def test_real_launchagent_interpreter_path_is_ours(self):
        # What ps printed for the LaunchAgent on 2026-09-19.
        import procutil
        cmd = ("/opt/homebrew/Cellar/python@3.13/3.13.7/Frameworks/Python.framework/"
               "Versions/3.13/Resources/Python.app/Contents/MacOS/Python %s"
               % (procutil._DIR / "main.py"))
        with self._ps_says(cmd):
            assert procutil.is_our_daemon(123) is True

    def test_built_app_is_ours(self):
        import procutil
        cmd = "%s/dist/Retype.app/Contents/MacOS/Retype" % procutil._DIR
        with self._ps_says(cmd):
            assert procutil.is_our_daemon(123) is True

    def test_the_native_swift_app_is_ours(self):
        """The Swift port shares DATA_DIR and the PID file: starting either one
        must replace the other, or two taps rewrite the same word."""
        import procutil
        cmd = "%s/swift/dist/RetypeSwift.app/Contents/MacOS/RetypeSwift" % procutil._DIR
        with self._ps_says(cmd):
            assert procutil.is_our_daemon(123) is True

    def test_the_daemon_from_before_the_rename_is_still_ours(self):
        """v0.6.5 renamed the app. A daemon from the version before it may
        still be running when the new one starts; if `_kill_existing` did not
        recognise it, two event taps would rewrite the same word."""
        import procutil
        old_app = "%s/dist/ENTHswap.app/Contents/MacOS/ENTHswap" % procutil._DIR
        with self._ps_says(old_app):
            assert procutil.is_our_daemon(123) is True
        with self._ps_says("python3 /usr/local/bin/ENTHswap"):
            assert procutil.is_our_daemon(123) is True

    def test_a_different_app_named_like_ours_in_a_path_is_not_ours(self):
        import procutil
        with self._ps_says("/Applications/Other.app/Contents/MacOS/Other Retype.app"):
            assert procutil.is_our_daemon(123) is False

    def test_editor_open_on_our_script_is_not_ours(self):
        import procutil
        with self._ps_says("vim retype"):
            assert procutil.is_our_daemon(123) is False

    def test_other_python_script_is_not_ours(self):
        import procutil
        with self._ps_says("python3 /tmp/retype-notes/run.py"):
            assert procutil.is_our_daemon(123) is False

    def test_other_app_is_not_ours(self):
        import procutil
        with self._ps_says("/Applications/Zen.app/Contents/MacOS/zen"):
            assert procutil.is_our_daemon(123) is False

    def test_dead_pid_is_not_ours(self):
        import procutil
        with self._ps_says(""):   # ps prints nothing for a PID that doesn't exist
            assert procutil.is_our_daemon(123) is False

    def test_ps_failure_is_not_ours(self):
        import procutil
        with patch.object(procutil.subprocess, "run", side_effect=OSError):
            assert procutil.is_our_daemon(123) is False

    def test_lock_is_acquired_exclusively_and_released(self, tmp_path, monkeypatch):
        _point_at_tmp(monkeypatch, tmp_path)
        with patch.object(_main_mod.fcntl, "flock") as flock, patch("os.kill"):
            _main_mod._claim_singleton()
        modes = [c[0][1] for c in flock.call_args_list]
        assert _main_mod.fcntl.LOCK_EX in modes   # serialized critical section
        assert _main_mod.fcntl.LOCK_UN in modes   # released after, not held for life


class TestSwiftDaemonPids:
    """procutil.swift_daemon_pids() — what bare `retype` and `retype --menu` look for."""

    def _ps_lists(self, lines):
        import procutil
        result = MagicMock(stdout="\n".join(lines) + "\n")
        return patch.object(procutil.subprocess, "run", return_value=result)

    def test_finds_the_swift_app_only(self):
        # `ps -o pid=,comm=` prints the executable path only: `vim <swift path>` is "vim".
        import procutil
        swift = "%s/swift/dist/RetypeSwift.app/Contents/MacOS/RetypeSwift" % procutil._DIR
        with self._ps_lists([
            "  101 /sbin/launchd",
            "  7426 %s" % swift,
            "  555 %s/dist/Retype.app/Contents/MacOS/Retype" % procutil._DIR,
            "  556 vim",
        ]):
            assert procutil.swift_daemon_pids() == [7426]

    def test_a_path_with_a_space_still_matches(self):
        import procutil
        with self._ps_lists(["  7 /Users/A B/retype/swift/dist/RetypeSwift.app/Contents/"
                             "MacOS/RetypeSwift"]):
            assert procutil.swift_daemon_pids() == [7]

    def test_odd_lines_are_skipped(self):
        import procutil
        with self._ps_lists(["", "  42", "abc /x/RetypeSwift.app/Contents/MacOS/RetypeSwift"]):
            assert procutil.swift_daemon_pids() == []

    def test_only_this_users_processes_are_asked_for(self):
        import procutil
        with self._ps_lists([]) as run:
            procutil.swift_daemon_pids()
        argv = run.call_args[0][0]
        assert argv[argv.index("-U") + 1] == str(os.getuid())

    def test_ps_failing_means_none(self):
        import procutil
        with patch.object(procutil.subprocess, "run", side_effect=OSError):
            assert procutil.swift_daemon_pids() == []


def _load_cli():
    """The `retype` script as a module (it has no .py name)."""
    import importlib.machinery
    import importlib.util
    path = str(Path(__file__).parent.parent / "retype")
    loader = importlib.machinery.SourceFileLoader("retype_cli", path)
    spec = importlib.util.spec_from_loader("retype_cli", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class TestCliWithSwiftRunning:
    """Bare `retype` must not start the Python daemon (and kill RetypeSwift)."""

    def test_bare_retype_leaves_a_running_swift_app_alone(self, capsys):
        import pytest
        import procutil
        cli = _load_cli()
        with patch.object(procutil, "swift_daemon_pids", return_value=[7426]), \
                patch.object(_main_mod, "main") as daemon_main:
            with pytest.raises(SystemExit) as exit_info:
                cli._cmd_run()
        assert exit_info.value.code == 1
        daemon_main.assert_not_called()
        assert "already running (PID 7426)" in capsys.readouterr().out

    def test_bare_retype_runs_the_daemon_without_swift(self):
        import procutil
        cli = _load_cli()
        with patch.object(procutil, "swift_daemon_pids", return_value=[]), \
                patch.object(_main_mod, "main") as daemon_main:
            cli._cmd_run()
        daemon_main.assert_called_once()

    def test_menu_posts_the_notification(self, capsys):
        import procutil
        cli = _load_cli()
        center = MagicMock()
        foundation = sys.modules["Foundation"]
        with patch.object(procutil, "swift_daemon_pids", return_value=[7426]), \
                patch.object(foundation.NSDistributedNotificationCenter, "defaultCenter",
                             return_value=center), \
                patch("time.sleep"):
            cli._cmd_menu()
        post = center.postNotificationName_object_userInfo_deliverImmediately_
        post.assert_called_once_with("com.user.retype.showMenu", None, None, True)
        assert "menu requested" in capsys.readouterr().out

    def test_menu_without_swift_says_so(self, capsys):
        import pytest
        import procutil
        cli = _load_cli()
        with patch.object(procutil, "swift_daemon_pids", return_value=[]):
            with pytest.raises(SystemExit):
                cli._cmd_menu()
        assert "not running" in capsys.readouterr().out


class TestYieldToSwift:
    """main._yield_to_swift(): the Python daemon never kills a running RetypeSwift."""

    def test_steps_aside_with_a_clean_exit(self):
        import pytest
        with patch.object(_main_mod, "swift_daemon_pids", return_value=[7426]), \
                patch("os.kill") as kill:
            with pytest.raises(SystemExit) as exit_info:
                _main_mod._yield_to_swift()
        assert exit_info.value.code == 0   # KeepAlive does not restart a clean exit
        kill.assert_not_called()

    def test_carries_on_without_swift(self):
        with patch.object(_main_mod, "swift_daemon_pids", return_value=[]):
            _main_mod._yield_to_swift()   # no exit


class TestMainYieldsBeforeClaiming:
    """main() must ask about RetypeSwift before `_claim_singleton` can kill it."""

    def test_claim_is_never_reached_while_swift_runs(self):
        import pytest
        with patch.object(_main_mod, "setup_logging"), \
                patch.object(_main_mod, "swift_daemon_pids", return_value=[7426]), \
                patch.object(_main_mod, "_claim_singleton") as claim:
            with pytest.raises(SystemExit):
                _main_mod.main()
        claim.assert_not_called()

    def test_ps_failing_lets_python_start(self):
        import procutil
        with patch.object(procutil.subprocess, "run", side_effect=OSError):
            _main_mod._yield_to_swift()   # [] → no exit
