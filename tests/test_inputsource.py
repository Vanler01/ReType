"""Tests for inputsource.py — which keyboard input source is active right now.

Three layers, per the v0.7 plan (§2.4/§2.9):

1. Mock `read()` and check `Watcher`'s caching in isolation.
2. The one that actually matters: patch `read()` to raise, then run a full
   typebench session. `main._callback` must never call `inputsource.read()`
   directly — it may only ever look at a value `Watcher` already cached —
   because TIS is a real syscall and the tap callback must stay lean. If a
   future change calls it from the hot path, this test goes red.
3. A real-hardware sanity check, skipped off Darwin.
"""
import platform
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

import inputsource


class TestWatcher:
    def test_initial_read(self, monkeypatch):
        monkeypatch.setattr(inputsource, "read", lambda: "com.apple.keylayout.US")
        assert inputsource.Watcher().current == "com.apple.keylayout.US"

    def test_refresh_rereads(self, monkeypatch):
        seq = iter(["com.apple.keylayout.US", "com.apple.keylayout.Thai"])
        monkeypatch.setattr(inputsource, "read", lambda: next(seq))
        w = inputsource.Watcher()
        assert w.current == "com.apple.keylayout.US"
        w.refresh()
        assert w.current == "com.apple.keylayout.Thai"

    def test_read_failure_leaves_current_none(self, monkeypatch):
        monkeypatch.setattr(inputsource, "read", lambda: None)
        assert inputsource.Watcher().current is None

    def test_start_registers_once_and_is_idempotent(self, monkeypatch):
        """Uses a stand-in Foundation so this runs without real Cocoa (and
        without tripping on whatever another test file already put in
        sys.modules["Foundation"])."""
        added = []

        class _FakeNSObject:
            def init(self):
                return self

            @classmethod
            def alloc(cls):
                return cls()

        class _FakeCenter:
            @staticmethod
            def defaultCenter():
                return _FakeCenter

            @staticmethod
            def addObserver_selector_name_object_suspensionBehavior_(obs, sel, name, obj, behavior):
                added.append((obs, sel, name))

        monkeypatch.setitem(sys.modules, "Foundation", SimpleNamespace(
            NSObject=_FakeNSObject,
            NSDistributedNotificationCenter=_FakeCenter,
            NSNotificationSuspensionBehaviorDeliverImmediately=0,
        ))
        monkeypatch.setattr(inputsource.Watcher, "_observer_cls", None)
        monkeypatch.setattr(inputsource, "read", lambda: "com.apple.keylayout.US")

        w = inputsource.Watcher()
        w.start()
        w.start()  # must not register a second observer

        assert len(added) == 1
        assert added[0][2] == inputsource.TIS_NOTIFICATION

    def test_on_change_fires_after_a_notification_not_after_a_plain_refresh(self, monkeypatch):
        """v0.7: a caller (main.py) that derives more state from `current` —
        which pair, if any, is now active — wants that derived state to
        follow a real switch immediately. refresh() alone (the poll path)
        must not also fire it: main.py's own poll wrapper recomputes its
        derived state itself right afterwards, and firing twice there would
        do the real TIS read that on_change's caller does zero work to
        avoid — the whole reason main.py keeps _active_pair as a separate
        cached global instead of just calling something on every refresh."""

        class _FakeNSObject:
            def init(self):
                return self

            @classmethod
            def alloc(cls):
                return cls()

        class _FakeCenter:
            @staticmethod
            def defaultCenter():
                return _FakeCenter

            @staticmethod
            def addObserver_selector_name_object_suspensionBehavior_(obs, sel, name, obj, behavior):
                pass

        monkeypatch.setitem(sys.modules, "Foundation", SimpleNamespace(
            NSObject=_FakeNSObject,
            NSDistributedNotificationCenter=_FakeCenter,
            NSNotificationSuspensionBehaviorDeliverImmediately=0,
        ))
        monkeypatch.setattr(inputsource.Watcher, "_observer_cls", None)
        # One value for __init__'s own read, one for the plain refresh()
        # below, one for the notification-driven refresh that follows it.
        seq = iter(["com.apple.keylayout.US", "com.apple.keylayout.Thai",
                    "com.apple.keylayout.German"])
        monkeypatch.setattr(inputsource, "read", lambda: next(seq))

        calls = []
        w = inputsource.Watcher(on_change=lambda: calls.append(w.current))
        w.start()

        w.refresh()             # poll path — must not call on_change
        assert w.current == "com.apple.keylayout.Thai"
        assert calls == []

        w._observer.onChange_(None)   # the notification path
        assert w.current == "com.apple.keylayout.German"
        assert calls == ["com.apple.keylayout.German"]


class TestNeverCalledFromTapCallback:
    def test_read_never_called_while_typing(self, monkeypatch):
        def _boom():
            raise AssertionError(
                "inputsource.read() was called — the tap callback must only "
                "read a value Watcher already cached"
            )
        monkeypatch.setattr(inputsource, "read", _boom)

        from typebench import Typebench

        with Typebench() as bench:
            assert bench.type("ดนสกำพ  ").text == "folder "
        with Typebench() as bench:
            assert bench.type("8o  ").text == "คน"
        with Typebench(dictionary=["Maccy"]) as bench:
            bench.type("?ฟแแั  ")


@pytest.mark.skipif(platform.system() != "Darwin", reason="needs a real macOS TIS")
def test_read_real_source():
    result = inputsource.read()
    assert result is not None and result.startswith("com.apple.")


@pytest.mark.skipif(platform.system() != "Darwin", reason="needs real macOS TIS")
class TestEnabledSourcesReal:
    """enabled_sources() against this Mac (v0.7.1): the active layout is in
    the input menu, and nothing but keyboard layouts comes back."""

    def test_the_active_layout_is_listed(self):
        active = inputsource.read()
        if not active or not active.startswith(inputsource.KEYLAYOUT_PREFIX):
            pytest.skip("active source is an input method, not a layout")
        assert active in inputsource.enabled_sources()

    def test_only_keyboard_layouts(self):
        assert all(sid.startswith(inputsource.KEYLAYOUT_PREFIX)
                   for sid in inputsource.enabled_sources())
