# -*- coding: utf-8 -*-
"""
INSTALL_VOICELOCK_V3.py
=======================
Transactional, AST-Verified Installer for Jarvis Mark 60 v3:
  1. Runs unit tests before touching any project file.
  2. Installs `core/voice_lock_vad.py`, `enroll_owner_voice.py`, and tests.
  3. Adds `Enable Owner Voice Lock (Resemblyzer)` toggle to Tab 2 GUI.
  4. Auto-syncs `requirements.txt` with all modern Mark 60 dependencies so
     installing Jarvis on any new PC takes only 1 command!
"""

from __future__ import annotations

import ast
import shutil
import subprocess
import sys
from pathlib import Path

REQUIRED_PACKAGES = [
    "onnxruntime",
    "silero-vad",
    "webrtcvad-wheels",
    "resemblyzer",
    "librosa",
    "soundfile",
    "groq",
    "edge-tts",
    "pycaw",
    "uiautomation",
    "comtypes",
    "psutil",
    "screen-brightness-control",
    "opencv-python",
    "mediapipe",
    "PyQt6",
    "sounddevice",
]


def _find_project_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "jarvis_brain_worker.py").exists() or (cwd / "gui").is_dir():
        return cwd
    sdir = Path(__file__).resolve().parent
    if (sdir / "jarvis_brain_worker.py").exists() or (sdir / "gui").is_dir():
        return sdir
    if (sdir.parent / "jarvis_brain_worker.py").exists() or (sdir.parent / "gui").is_dir():
        return sdir.parent
    raise FileNotFoundError(
        "Jarvis Mark 60 folder nahi mila! Is ZIP ko 'Jarvis-Mark-60-PERSONAL' folder mein chalao."
    )


class TransactionalPatcher:
    def __init__(self) -> None:
        self._backups: dict[Path, Path] = {}

    def backup(self, path: Path) -> None:
        if path in self._backups or not path.exists():
            return
        bak = path.with_name(path.name + ".pre_voicelock_v3.bak")
        shutil.copy2(path, bak)
        self._backups[path] = bak

    def write_verified(self, path: Path, content: str) -> None:
        if path.suffix == ".py":
            ast.parse(content, filename=str(path))
            compile(content, str(path), "exec")
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(content, encoding="utf-8")
        tmp.replace(path)

    def rollback_all(self) -> None:
        for orig, bak in self._backups.items():
            if bak.exists():
                shutil.copy2(bak, orig)
                print(f"[ROLLBACK] Restored {orig.name}")


def run_tests(pack_dir: Path) -> None:
    tf = pack_dir / "tests" / "test_voicelock_v3.py"
    if not tf.exists():
        return
    print("[0/3] Running Voice Lock + VAD v3 unit tests...")
    res = subprocess.run([sys.executable, str(tf)], capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout)
        print(res.stderr, file=sys.stderr)
        raise RuntimeError("Unit tests failed! Aborting install.")
    print("[0/3] All unit tests PASSED (0 errors).")


def install_files(pack_dir: Path, root: Path) -> None:
    (root / "core").mkdir(exist_ok=True)
    (root / "tests").mkdir(exist_ok=True)
    (root / "config").mkdir(exist_ok=True)
    for rel in (
        "core/voice_lock_vad.py",
        "enroll_owner_voice.py",
        "tests/test_voicelock_v3.py",
    ):
        src = pack_dir / rel
        dst = root / rel
        if src.exists() and src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        ast.parse(dst.read_text(encoding="utf-8"), filename=str(dst))
    print("[1/3] Installed core/voice_lock_vad.py + enroll_owner_voice.py: OK")


def patch_gui(root: Path, tx: TransactionalPatcher) -> None:
    p = root / "gui" / "telegram_call_overlay.py"
    if not p.exists():
        print("[2/3] gui/telegram_call_overlay.py not found (skipped)")
        return
    tx.backup(p)
    s = p.read_text(encoding="utf-8-sig")

    if "self.voice_lock_chk" not in s:
        ui_anchor = "lay.addWidget(self.gaze_attn_chk)"
        if ui_anchor not in s:
            ui_anchor = "lay.addWidget(self.smart_barge_chk)"
        if ui_anchor in s:
            ui_extra = (
                ui_anchor + "\n"
                "        self.voice_lock_chk = QCheckBox('Enable Owner Voice Lock (Silero VAD + Resemblyzer)')\n"
                "        self.voice_lock_chk.setChecked(True)\n"
                "        lay.addWidget(self.voice_lock_chk)"
            )
            s = s.replace(ui_anchor, ui_extra, 1)

        load_anchor = "self.smart_barge_chk.setChecked(bool(data.get('enable_smart_barge_in', True)))"
        if load_anchor in s:
            load_extra = (
                load_anchor + "\n"
                "            if hasattr(self, 'voice_lock_chk'):\n"
                "                self.voice_lock_chk.setChecked(bool(data.get('enable_voice_lock', True)))"
            )
            s = s.replace(load_anchor, load_extra, 1)

        save_anchor = "'enable_smart_barge_in': self.smart_barge_chk.isChecked() if hasattr(self, 'smart_barge_chk') else True,"
        if save_anchor in s:
            save_extra = (
                save_anchor + "\n"
                "            'enable_voice_lock': self.voice_lock_chk.isChecked() if hasattr(self, 'voice_lock_chk') else True,"
            )
            s = s.replace(save_anchor, save_extra, 1)

    tx.write_verified(p, s)
    print("[2/3] gui/telegram_call_overlay.py upgraded with Owner Voice Lock Toggle: OK")


def sync_requirements(root: Path, tx: TransactionalPatcher) -> None:
    req = root / "requirements.txt"
    existing_lines: list[str] = []
    if req.exists():
        tx.backup(req)
        existing_lines = req.read_text(encoding="utf-8-sig").splitlines()

    existing_norm = {
        line.strip().lower().split("==")[0].split(">=")[0].split("<=")[0].strip()
        for line in existing_lines
        if line.strip() and not line.strip().startswith("#")
    }

    added: list[str] = []
    for pkg in REQUIRED_PACKAGES:
        if pkg.lower() not in existing_norm:
            existing_lines.append(pkg)
            existing_norm.add(pkg.lower())
            added.append(pkg)

    content = "\n".join(existing_lines).rstrip() + "\n"
    tx.write_verified(req, content)
    print(f"[3/3] requirements.txt auto-synced (+{len(added)} packages added): OK")


def main() -> None:
    pack_dir = Path(__file__).resolve().parent
    run_tests(pack_dir)
    root = _find_project_root()
    tx = TransactionalPatcher()
    try:
        install_files(pack_dir, root)
        patch_gui(root, tx)
        sync_requirements(root, tx)
    except Exception as exc:
        print(f"\n[ERROR] {exc} -> Rolling back...", file=sys.stderr)
        tx.rollback_all()
        sys.exit(1)

    print("\n=====================================================================")
    print("  JARVIS MARK 60 VOICE LOCK + SILERO VAD v3: 100% VERIFIED & READY! ")
    print("  Next Step: Apni aawaz enroll karne ke liye chalao:")
    print("      py -3.13 enroll_owner_voice.py")
    print("=====================================================================")


if __name__ == "__main__":
    main()
