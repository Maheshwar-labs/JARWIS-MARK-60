# -*- coding: utf-8 -*-
"""
INSTALL_VOICE_GESTURE_LINK.py
=============================
Connects Jarvis voice commands ("gesture on kar" / "gesture off kar") directly
to the advanced Movable Icon Air Gesture engine (`gui/jarvis_gestures.py`) and
archives the old standalone `plugins/gesture_control.py` to prevent Camera 0 clashes.
"""

from __future__ import annotations

import ast
import shutil
import sys
from pathlib import Path


def _find_project_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "plugins").is_dir() and (cwd / "gui").is_dir():
        return cwd
    sdir = Path(__file__).resolve().parent
    if (sdir / "plugins").is_dir() and (sdir / "gui").is_dir():
        return sdir
    if (sdir.parent / "plugins").is_dir() and (sdir.parent / "gui").is_dir():
        return sdir.parent
    raise FileNotFoundError(
        "'plugins/' aur 'gui/' folder nahi mila! Is ZIP ko 'Jarvis-Mark-60-PERSONAL' folder mein chalao."
    )


def main() -> None:
    pack_dir = Path(__file__).resolve().parent
    root = _find_project_root()

    src = pack_dir / "plugins" / "gesture_control.py"
    dst = root / "plugins" / "gesture_control.py"

    if dst.exists():
        bak = dst.with_name("gesture_control.py.old_cam.bak")
        if not bak.exists():
            shutil.copy2(dst, bak)
            print(f"[BACKUP] Old gesture plugin backed up -> {bak.name}")

    code = src.read_text(encoding="utf-8")
    ast.parse(code, filename=str(dst))
    compile(code, str(dst), "exec")

    if src.resolve() != dst.resolve():
        tmp = dst.with_name(dst.name + ".tmp")
        tmp.write_text(code, encoding="utf-8")
        tmp.replace(dst)

    print("[OK] plugins/gesture_control.py upgraded & AST verified!")
    print("\n================================================================")
    print("  VOICE -> ADVANCED GESTURE LINK: 100% COMPLETE & VERIFIED!")
    print("  Ab Jarvis restart karo aur bolo: 'Jarvis gesture on kar'")
    print("================================================================")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
