# -*- coding: utf-8 -*-
"""
FIX_DARK_SCROLL_GUI.py
======================
Fixes the white QScrollArea viewport background bug in PyQt6 across `gui/*.py`.
Uses scoped objectName selectors (#jarvis_scroll_vp, #jarvis_scroll_content) so
the background is deep cyber-dark (#0b1322) with crisp light text, without
overriding child inputs, buttons, or combo boxes.
"""

from __future__ import annotations

import ast
import shutil
import sys
from pathlib import Path

DARK_WRAP_SCROLL = """    def _wrap_scroll(self, widget):
        widget.setObjectName("jarvis_scroll_content")
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.viewport().setObjectName("jarvis_scroll_vp")
        sc.setStyleSheet(
            "QScrollArea { background-color: #0b1322; border: none; }"
            "QWidget#jarvis_scroll_vp { background-color: #0b1322; }"
            "QWidget#jarvis_scroll_content { background-color: #0b1322; color: #e2f1ff; }"
            "QWidget#jarvis_scroll_content QLabel { background-color: transparent; color: #d8ecff; }"
            "QWidget#jarvis_scroll_content QCheckBox { background-color: transparent; color: #e2f1ff; }"
            "QScrollBar:vertical { background: #0c1624; width: 8px; border-radius: 4px; }"
            "QScrollBar::handle:vertical { background: #2d5a88; min-height: 24px; border-radius: 4px; }"
            "QScrollBar::handle:vertical:hover { background: #5ad7ff; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }"
        )
        sc.setWidget(widget)
        return sc"""


def _find_project_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "gui").is_dir():
        return cwd
    sdir = Path(__file__).resolve().parent
    if (sdir / "gui").is_dir():
        return sdir
    if (sdir.parent / "gui").is_dir():
        return sdir.parent
    raise FileNotFoundError(
        "'gui/' folder nahi mila! Is ZIP ko 'Jarvis-Mark-60-PERSONAL' folder ke andar chalao."
    )


def patch_file(path: Path) -> bool:
    s = path.read_text(encoding="utf-8-sig")
    if "def _wrap_scroll(" not in s:
        return False

    tree = ast.parse(s, filename=str(path))
    target_fn = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_wrap_scroll":
            target_fn = node
            break

    if target_fn is None or target_fn.end_lineno is None:
        return False

    bak = path.with_name(path.name + ".pre_darkfix.bak")
    if not bak.exists():
        shutil.copy2(path, bak)

    lines = s.splitlines()
    lines[target_fn.lineno - 1 : target_fn.end_lineno] = DARK_WRAP_SCROLL.splitlines()
    new_s = "\n".join(lines) + "\n"

    ast.parse(new_s, filename=str(path))
    compile(new_s, str(path), "exec")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(new_s, encoding="utf-8")
    tmp.replace(path)
    return True


def main() -> None:
    root = _find_project_root()
    gui_dir = root / "gui"
    fixed = 0
    for py_file in sorted(gui_dir.glob("*.py")):
        if patch_file(py_file):
            fixed += 1
            print(f"  [OK] Fixed dark scroll theme in: {py_file.name}")

    if fixed == 0:
        print("  [INFO] Koi _wrap_scroll function nahi mila.")
    else:
        print("\n================================================================")
        print(f"  DARK SCROLL THEME FIX COMPLETE: {fixed} file(s) fixed & verified!")
        print("  Ab Jarvis restart karo -> white screen gayab, crisp dark UI!")
        print("================================================================")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
