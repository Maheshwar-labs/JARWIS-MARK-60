"""
tools/ci_check.py - the quality gate run by GitHub Actions (and by you).

    python tools/ci_check.py

Checks, with no third-party packages and no GUI:
  1. every .py file parses (syntax)
  2. every local import (import core.x / from gui.y import z) points at a real file
  3. every public plugin in plugins/ has PLUGIN and run()
  4. no API key / token shaped string is committed
Exit code 0 = all good, 1 = something to fix.
"""
from __future__ import annotations

import ast
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "build", "dist"}

# Imports that only exist in the paid "Torvis" product. The plugins that use
# them are shared with it and guard the import, so they are not errors here.
KNOWN_OPTIONAL = {
    "core.cloud_front", "core.remotemode", "core.connected_apps",
    "core.footprint", "core.headless", "gui.phrases",
}

SECRET_RE = re.compile(
    r"AIza[0-9A-Za-z_\-]{33,}|sk-[A-Za-z0-9]{32,}|ghp_[A-Za-z0-9]{36,}|"
    r"xox[bp]-[A-Za-z0-9\-]{20,}|[0-9]{8,10}:AA[A-Za-z0-9_\-]{33,}"
)


def py_files():
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            if f.endswith((".py", ".pyw")):
                yield Path(d) / f


def parse(p: Path):
    return ast.parse(p.read_text(encoding="utf-8-sig"))


def main() -> int:
    problems: list[str] = []
    files = list(py_files())
    top = {p.stem for p in ROOT.glob("*.py")} | {p.stem for p in ROOT.glob("*.pyw")} \
        | {p.name for p in ROOT.iterdir() if p.is_dir() and p.name not in SKIP_DIRS}

    trees = {}
    for p in files:
        try:
            trees[p] = parse(p)
        except Exception as e:
            problems.append(f"SYNTAX  {p.relative_to(ROOT)}: {str(e)[:90]}")

    for p, tree in trees.items():
        for n in ast.walk(tree):
            mods = []
            if isinstance(n, ast.Import):
                mods = [a.name for a in n.names]
            elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
                mods = [n.module]
            for m in mods:
                parts = m.split(".")
                if parts[0] in top and m not in KNOWN_OPTIONAL:
                    target = ROOT.joinpath(*parts)
                    if not (target.is_dir() or target.with_suffix(".py").is_file()):
                        problems.append(f"IMPORT  {p.relative_to(ROOT)}: '{m}' does not exist")

    for p in sorted((ROOT / "plugins").glob("*.py")):
        if p.name.startswith("_"):
            continue
        tree = trees.get(p)
        if tree is None:
            continue
        names = set()
        pending = list(tree.body)
        while pending:  # module level, including inside if/try blocks
            n = pending.pop()
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(n.name)
            elif isinstance(n, ast.Assign):
                names |= {t.id for t in n.targets if isinstance(t, ast.Name)}
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
                names.add(n.target.id)
            elif isinstance(n, (ast.If, ast.Try)):
                pending += n.body + n.orelse + getattr(n, "finalbody", [])
                for h in getattr(n, "handlers", []):
                    pending += h.body
        for need in ("PLUGIN", "run"):
            if need not in names:
                problems.append(f"PLUGIN  plugins/{p.name}: missing {need}")

    for d, dirs, fs in os.walk(ROOT):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in fs:
            if f.endswith((".py", ".json", ".md", ".txt", ".yml", ".yaml", ".env")):
                fp = Path(d) / f
                try:
                    if SECRET_RE.search(fp.read_text(encoding="utf-8", errors="ignore")):
                        problems.append(f"SECRET  {fp.relative_to(ROOT)} looks like it contains a key")
                except Exception:
                    pass

    print(f"checked {len(files)} python files")
    for line in problems:
        print(" ", line)
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
