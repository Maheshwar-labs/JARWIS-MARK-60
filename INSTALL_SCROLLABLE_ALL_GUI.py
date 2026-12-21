# -*- coding: utf-8 -*-
"""
INSTALL_SCROLLABLE_ALL_GUI.py
=============================
Automatically scans ALL files in `gui/*.py` (including `telegram_call_overlay.py`
and any other tabbed dialogs/windows), wraps every tab in a smooth dark-themed
`QScrollArea`, and ensures dialogs fit cleanly on 768p/1080p screens.

Safety guarantees:
  - Creates `.pre_scroll_all.bak` backups before modifying any file.
  - Verifies every modified file with `ast.parse()` + `compile()`.
  - Rolls back ALL changes automatically if any error occurs.
"""

from __future__ import annotations

import ast
import re
import shutil
import sys
from pathlib import Path

SCROLL_HELPER_METHOD = (
    "    def _wrap_scroll(self, widget):\n"
    "        sc = QScrollArea()\n"
    "        sc.setWidgetResizable(True)\n"
    "        sc.setFrameShape(QFrame.Shape.NoFrame)\n"
    "        sc.setStyleSheet(\n"
    '            "QScrollArea { background: transparent; border: none; }"\n'
    '            "QScrollBar:vertical { background: #0c1624; width: 8px; border-radius: 4px; }"\n'
    '            "QScrollBar::handle:vertical { background: #2d5a88; min-height: 24px; border-radius: 4px; }"\n'
    '            "QScrollBar::handle:vertical:hover { background: #5ad7ff; }"\n'
    '            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }"\n'
    "        )\n"
    "        sc.setWidget(widget)\n"
    "        return sc\n"
)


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


class TransactionalPatcher:
    def __init__(self) -> None:
        self._backups: dict[Path, Path] = {}

    def backup(self, path: Path) -> None:
        if path in self._backups or not path.exists():
            return
        bak = path.with_name(path.name + ".pre_scroll_all.bak")
        shutil.copy2(path, bak)
        self._backups[path] = bak

    def write_verified(self, path: Path, content: str) -> None:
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


def _ensure_qt_imports(source: str) -> str:
    """Ensures QScrollArea and QFrame are imported from QtWidgets."""
    needed = [w for w in ("QScrollArea", "QFrame") if w not in source]
    if not needed:
        return source

    m = re.search(r"from\s+PyQt[56]\.QtWidgets\s+import\s*\(", source)
    if m:
        insert_pos = m.end()
        add_str = "\n" + "".join(f"    {w},\n" for w in needed)
        return source[:insert_pos] + add_str + source[insert_pos:]

    m2 = re.search(r"(from\s+PyQt[56]\.QtWidgets\s+import\s+[^\n]+)", source)
    if m2:
        line = m2.group(1)
        return source.replace(line, line + ", " + ", ".join(needed), 1)

    return source


def _patch_tabbed_gui_file(path: Path, tx: TransactionalPatcher) -> tuple[bool, int]:
    """Patches any GUI file containing `.addTab(` to wrap all tabs in QScrollArea."""
    s = path.read_text(encoding="utf-8-sig")
    if ".addTab(" not in s:
        return False, 0

    tab_rx = re.compile(r"(\.addTab\(\s*)(?!self\._wrap_scroll\()([^,]+?)(,\s*[^)]+\))")
    new_s, wrapped_count = tab_rx.subn(r"\1self._wrap_scroll(\2)\3", s)

    if wrapped_count == 0:
        return False, 0

    tx.backup(path)
    new_s = _ensure_qt_imports(new_s)

    if "def _wrap_scroll(" not in new_s:
        tree = ast.parse(new_s)
        target_class = None
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                seg = ast.get_source_segment(new_s, node) or ""
                if ".addTab(" in seg:
                    target_class = node
                    break
        if target_class is None or target_class.end_lineno is None:
            raise RuntimeError(f"Could not locate class containing .addTab() in {path.name}")

        lines = new_s.splitlines()
        insert_idx = target_class.end_lineno
        lines.insert(insert_idx, "\n" + SCROLL_HELPER_METHOD)
        new_s = "\n".join(lines) + "\n"

    if path.name == "telegram_call_overlay.py" and "self.setMinimumSize(620, 480)" not in new_s:
        if 'self.setWindowTitle("Telegram Voice Call Pro - Jarvis Mark 60")' in new_s:
            new_s = new_s.replace(
                'self.setWindowTitle("Telegram Voice Call Pro - Jarvis Mark 60")',
                'self.setWindowTitle("Telegram Voice Call Pro - Jarvis Mark 60")\n'
                '        self.setMinimumSize(620, 480)\n'
                '        self.resize(700, 620)',
                1,
            )

    tx.write_verified(path, new_s)
    return True, wrapped_count


def main() -> None:
    root = _find_project_root()
    gui_dir = root / "gui"
    print(f"Scanning GUI folder: {gui_dir}")

    tx = TransactionalPatcher()
    patched_files = 0
    total_tabs = 0

    try:
        for py_file in sorted(gui_dir.glob("*.py")):
            changed, count = _patch_tabbed_gui_file(py_file, tx)
            if changed:
                patched_files += 1
                total_tabs += count
                print(f"  [OK] {py_file.name} -> {count} tab(s) made scrollable + AST verified")
    except Exception as exc:
        print(f"\n[ERROR] {exc} -> Rolling back all changes...", file=sys.stderr)
        tx.rollback_all()
        sys.exit(1)

    if patched_files == 0:
        print("  [INFO] Saare tabbed GUI windows pehle se scrollable hain (ya koi naya tab nahi mila).")
    else:
        print("\n================================================================")
        print(f"  SCROLLABLE GUI UPGRADE COMPLETE: {patched_files} file(s), {total_tabs} tab(s)!")
        print("  Ab Jarvis restart karo -> saari windows smooth scroll hongi.")
        print("================================================================")


if __name__ == "__main__":
    main()
