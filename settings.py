"""
User preference settings — persisted to cache/settings.json.
Re-configure at any time with: retype --setting
"""
from __future__ import annotations
import json, os, subprocess, sys
from pathlib import Path

from paths import DATA_DIR

_CACHE = DATA_DIR
_FILE  = _CACHE / "settings.json"
_LABEL = "com.user.retype"
_PLIST = Path.home() / "Library" / "LaunchAgents" / f"{_LABEL}.plist"

_DEFAULTS: dict = {
    "accept_key": "space",   # "space" | "enter"
    "dismiss_bs": False,     # True = Backspace is a clean dismiss (text preserved)
    "auto_start": True,
    "history_enabled": True,   # remember swaps for the History window
    "languages": [],           # extra Latin languages, e.g. ["fr", "de"]
    "enabled_pairs": [],       # layout pairs beyond en-th (default_on=False), e.g. ["en-de"]
    "disabled_pairs": [],      # pairs kept off even though their layout is installed
    "configured": False,
}

_DIV = "─" * 56


def mtime() -> float:
    """When settings.json was last written, or 0. Used by the daemon to notice
    changes made by the CLI in another process."""
    try:
        return _FILE.stat().st_mtime
    except OSError:
        return 0.0


class Settings:
    def __init__(self) -> None:
        _CACHE.mkdir(parents=True, exist_ok=True)
        raw: dict = {}
        if _FILE.exists():
            try:
                raw = json.loads(_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        self._d = {**_DEFAULTS, **raw}

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def configured(self) -> bool:
        return bool(self._d.get("configured"))

    @property
    def accept_key(self) -> str:
        return self._d.get("accept_key", "space")

    @property
    def dismiss_bs(self) -> bool:
        return bool(self._d.get("dismiss_bs", False))

    @property
    def auto_start(self) -> bool:
        return bool(self._d.get("auto_start", True))

    @property
    def languages(self) -> list[str]:
        """Latin languages besides English that the daemon should know about."""
        value = self._d.get("languages") or []
        return [str(code) for code in value]

    def set_languages(self, codes: list[str]) -> None:
        self._d["languages"] = list(dict.fromkeys(codes))
        self.save()

    @property
    def enabled_pairs(self) -> list[str]:
        """Layout pairs turned on beyond en-th, by Pair.id ("en-de")."""
        value = self._d.get("enabled_pairs") or []
        return [str(pair_id) for pair_id in value]

    def set_enabled_pairs(self, pair_ids: list[str]) -> None:
        self._d["enabled_pairs"] = list(dict.fromkeys(pair_ids))
        self.save()

    @property
    def disabled_pairs(self) -> list[str]:
        """Pairs turned off by hand. A Latin pair is otherwise on by itself
        when its layout is in the input menu (v0.7.1); this is how to say no."""
        value = self._d.get("disabled_pairs") or []
        return [str(pair_id) for pair_id in value]

    def set_disabled_pairs(self, pair_ids: list[str]) -> None:
        self._d["disabled_pairs"] = list(dict.fromkeys(pair_ids))
        self.save()

    @property
    def history_enabled(self) -> bool:
        return bool(self._d.get("history_enabled", True))

    def set_history_enabled(self, enabled: bool) -> None:
        self._d["history_enabled"] = enabled
        self.save()

    # ── Persistence ───────────────────────────────────────────────────────────

    def save(self) -> None:
        _CACHE.mkdir(parents=True, exist_ok=True)
        _FILE.write_text(json.dumps(self._d, ensure_ascii=False, indent=2), encoding="utf-8")

    def set_auto_start(self, enabled: bool) -> None:
        """Enable or disable LaunchAgent auto-start via launchctl.

        Disabling has to outlive a logout: the plist stays in LaunchAgents, so a
        plain `unload` is undone at the next login. `unload -w` stops the agent
        and `disable` records the override launchd consults at login.
        """
        if not _PLIST.exists():
            print("  ไม่พบ LaunchAgent plist — รัน bash install.sh ก่อน")
            return
        if enabled:
            # Clear the override a previous disable left, or login ignores the agent.
            subprocess.run(["launchctl", "enable", f"gui/{os.getuid()}/{_LABEL}"],
                           capture_output=True, check=False)
            subprocess.run(["launchctl", "load", "-w", str(_PLIST)], capture_output=True)
            print("  Auto-start เปิดแล้ว ✓  (จะเริ่มอัตโนมัติหลัง login)")
        else:
            subprocess.run(["launchctl", "unload", "-w", str(_PLIST)], capture_output=True)
            subprocess.run(["launchctl", "disable", f"gui/{os.getuid()}/{_LABEL}"],
                           capture_output=True, check=False)
            print("  Auto-start ปิดแล้ว ✓  (ต้องเปิดเองผ่าน terminal: retype)")
        self._d["auto_start"] = enabled
        self.save()

    # ── Wizard ────────────────────────────────────────────────────────────────

    def run_wizard(self) -> None:
        print()
        print("╔════════════════════════════════════════════════════════╗")
        print("║     Retype  ·  ตั้งค่าการใช้งาน                        ║")
        print("╠════════════════════════════════════════════════════════╣")
        print("║  กด Enter เพื่อเลือกค่าเริ่มต้น  (ตัวเลขใน [ ])          ║")
        print("╚════════════════════════════════════════════════════════╝")

        # ── Accept key ────────────────────────────────────────────────────
        print()
        print(_DIV)
        print("  1.  Accept key  —  ปุ่มยืนยัน suggestion")
        print(_DIV)
        print()
        print("      [1]  Space bar  (แนะนำ)")
        print("           กด Space เพื่อ accept คำที่ suggest")
        print()
        print("      [2]  Enter")
        print("           กด Enter เพื่อ accept คำที่ suggest")
        print()
        while True:
            c = input("      เลือก [1/2]  (Enter = 1): ").strip()
            if c in ("", "1", "2"):
                break
        accept = "enter" if c == "2" else "space"
        print(f"      → {'Enter' if accept == 'enter' else 'Space bar'} ✓")

        # ── Dismiss key ───────────────────────────────────────────────────
        print()
        print(_DIV)
        print("  2.  Dismiss key  —  ปุ่มปิด/ปฏิเสธ suggestion")
        print(_DIV)
        print()
        print("      [1]  Esc  (แนะนำ)")
        print("           Esc  → ปิด popup, ข้อความคงเดิม")
        print("           BS   → ปิด popup + ลบตัวอักษรสุดท้ายตามปกติ")
        print()
        print("      [2]  Backspace  (compensation)")
        print("           BS   → ปิด popup, ข้อความคงเดิม (ไม่ลบ)")
        print("           Esc  → ยังปิด popup ได้เช่นกัน")
        print()
        print("      [3]  ทั้ง Esc และ Backspace  (compensation)")
        print("           ทั้งสองปุ่มปิด popup โดยข้อความคงเดิม")
        print()
        while True:
            c = input("      เลือก [1/2/3]  (Enter = 1): ").strip()
            if c in ("", "1", "2", "3"):
                break
        dismiss_bs = c in ("2", "3")
        if c == "2":
            dismiss_label = "Backspace (compensation)"
        elif c == "3":
            dismiss_label = "Esc + Backspace (compensation)"
        else:
            dismiss_label = "Esc"
        print(f"      → {dismiss_label} ✓")

        # ── Auto-start ────────────────────────────────────────────────────
        print()
        print(_DIV)
        print("  3.  Auto-start  —  เริ่มอัตโนมัติหลัง login")
        print(_DIV)
        print()
        print("      [1]  ใช่  (แนะนำ)")
        print("           เริ่มโปรแกรมอัตโนมัติทุกครั้งที่ login")
        print()
        print("      [2]  ไม่")
        print("           ต้องเปิดเองผ่าน terminal (retype)")
        print()
        while True:
            c = input("      เลือก [1/2]  (Enter = 1): ").strip()
            if c in ("", "1", "2"):
                break
        auto_start = c != "2"
        print(f"      → {'ใช่ (เริ่มอัตโนมัติ)' if auto_start else 'ไม่ (เปิดเอง)'} ✓")

        # ── Save ──────────────────────────────────────────────────────────
        self._d["accept_key"] = accept
        self._d["dismiss_bs"] = dismiss_bs
        self._d["auto_start"] = auto_start
        self._d["configured"] = True
        self.save()
        self.set_auto_start(auto_start)

        print()
        print(_DIV)
        print("  บันทึกแล้ว ✓  เริ่มใช้งานได้เลย: retype")
        print(_DIV)
        print()
        self._print_summary()

    def _print_summary(self) -> None:
        accept_lbl  = "Enter" if self.accept_key == "enter" else "Space bar"
        dismiss_lbl = ("Esc + Backspace (compensation)" if self.dismiss_bs
                       else "Esc")
        auto_lbl = "ใช่ (เริ่มอัตโนมัติหลัง login)" if self.auto_start else "ไม่ (เปิดเองผ่าน terminal)"
        print(f"  Accept key  :  {accept_lbl}")
        print(f"  Dismiss key :  {dismiss_lbl}")
        print(f"  Auto-start  :  {auto_lbl}")
        print()

    def show_or_wizard(self) -> None:
        """Print current settings, offer to re-configure."""
        print()
        print("╔════════════════════════════════════════════════════════╗")
        print("║     Retype  ·  Settings                               ║")
        print("╚════════════════════════════════════════════════════════╝")
        print()
        if self.configured:
            self._print_summary()
        else:
            print("  (ยังไม่ได้ตั้งค่า — ใช้ค่าเริ่มต้น)")
            print()
        ans = input("  แก้ไขการตั้งค่า? [y/N]: ").strip().lower()
        if ans == "y":
            self.run_wizard()
        else:
            print("  ออกโดยไม่เปลี่ยนแปลง")
            print()

    def apply_defaults_noninteractive(self) -> None:
        """Use when stdin is not a TTY (e.g. LaunchAgent). Save defaults silently."""
        self._d["configured"] = True
        self.save()
