#!/usr/bin/env python3
"""
auto_wire_setup.py — One-Command Backup, Cross-Platform Full Wire (incl. Optional/Heavy) & Verify (v5.6).

Automatically:
  1. Backs up existing setup.py -> setup.py.bak AND backups/setup.py.bak_<timestamp>
  2. Scans ALL project files & imports across Windows, macOS, Linux, and optional/heavy fallbacks
  3. Wires EVERY package — including PySide6, shiboken6, paddleocr, rapidocr-onnxruntime, piper-tts,
     pydub (+ audioop-lts on Py 3.13+), macOS pyobjc, Linux xlib/jeepney/SecretStorage — into setup.py (v5.6)
     with hardware-aware, per-package best-effort installation (never breaks on any OS/PC)
  4. Runs `python setup.py --check` to verify 100% green status
"""
from __future__ import annotations

import ast
import importlib.util
import platform
import pprint
import shutil
import subprocess
import sys
import warnings
from datetime import datetime
from pathlib import Path

OS = platform.system()  # "Windows" | "Darwin" | "Linux"
HERE = Path(__file__).resolve().parent

SKIP_DIRS = {
    ".venv", "venv", "env", "__pycache__", ".git", "backups",
    "build", "dist", "node_modules", "browser_use", "pw_client",
}

IMPORT_TO_PIP = {
    "cv2": "opencv-python",
    "PIL": "Pillow",
    "bs4": "beautifulsoup4",
    "yaml": "PyYAML",
    "dotenv": "python-dotenv",
    "googleapiclient": "google-api-python-client",
    "google": "google-genai",
    "pydantic_ai": "pydantic-ai",
    "speech_recognition": "SpeechRecognition",
    "pytgcalls": "py-tgcalls",
    "win32com": "pywin32",
    "win32api": "pywin32",
    "win32gui": "pywin32",
    "win32con": "pywin32",
    "win32process": "pywin32",
    "win32clipboard": "pywin32",
    "win32service": "pywin32",
    "pythoncom": "pywin32",
    "pywintypes": "pywin32",
    "dateutil": "python-dateutil",
    "sklearn": "scikit-learn",
    "fitz": "PyMuPDF",
    "docx": "python-docx",
    "pptx": "python-pptx",
    "telegram": "python-telegram-bot",
    "jwt": "PyJWT",
    "Crypto": "pycryptodome",
    "dns": "dnspython",
    "Xlib": "python-xlib",
    "jeepney": "jeepney",
    "secretstorage": "SecretStorage",
    "AppKit": "pyobjc-framework-Cocoa",
    "ApplicationServices": "pyobjc-framework-ApplicationServices",
    "Foundation": "pyobjc-framework-Cocoa",
    "objc": "pyobjc-framework-Cocoa",
    "Quartz": "pyobjc-framework-Quartz",
    "serial": "pyserial",
    "usb": "pyusb",
    "nacl": "PyNaCl",
    "screen_brightness_control": "screen-brightness-control",
    "edge_tts": "edge-tts",
    "faster_whisper": "faster-whisper",
    "duckduckgo_search": "duckduckgo-search",
    "yt_dlp": "yt-dlp",
    "pynvml": "nvidia-ml-py",
    "piper": "piper-tts",
    "rapidocr_onnxruntime": "rapidocr-onnxruntime",
    "PySide6": "PySide6",
    "shiboken6": "shiboken6",
    "paddleocr": "paddleocr",
    "pydub": "pydub",
}

OS_EXCLUSIVE_IMPORTS = {
    "Windows": {
        "win32com", "win32api", "win32gui", "win32con", "win32process",
        "win32clipboard", "win32service", "pythoncom", "pywintypes",
        "pycaw", "comtypes", "uiautomation", "msvcrt", "winreg", "winsound",
        "pygetwindow", "screen_brightness_control",
    },
    "Darwin": {"AppKit", "ApplicationServices", "Quartz", "Foundation", "objc"},
    "Linux": {"Xlib", "jeepney", "pyatspi", "secretstorage"},
}

# Non-PyPI OS system-manager imports (handled via apt/dnf/brew, not pip)
SYSTEM_ONLY_IMPORTS = {"pyatspi"}

# Optional / heavy packages wired into setup.py with (min_ram_gb, description)
OPTIONAL_PACKAGE_SPECS = {
    "pydub": (4.0, "Audio format helper (+ audioop-lts on Py 3.13+)"),
    "piper": (4.0, "Offline neural TTS engine (piper-tts)"),
    "rapidocr_onnxruntime": (6.0, "Lightweight ONNX OCR fallback"),
    "PySide6": (8.0, "Alternate Qt6 GUI bindings"),
    "shiboken6": (8.0, "PySide6 C++ runtime binding"),
    "paddleocr": (12.0, "Heavy local OCR engine (auto-enabled on 12GB+ RAM PCs)"),
    "torch": (12.0, "PyTorch deep learning backend"),
    "torchvision": (12.0, "PyTorch vision backend"),
    "transformers": (12.0, "HuggingFace Transformers"),
    "easyocr": (12.0, "EasyOCR backend"),
    "chromadb": (8.0, "Local vector database"),
    "whisper": (12.0, "OpenAI Whisper local STT"),
}

CORE_PW_PACKAGES = [
    "pydantic-ai",
    "httpx",
    "websockets",
    "pyautogui",
    "pywinctl",
]


def _backup_setup() -> None:
    src = HERE / "setup.py"
    if not src.exists():
        print("INFO: No existing setup.py found to back up (will create fresh setup.py).")
        return
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = HERE / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts_bak = backup_dir / f"setup.py.bak_{ts}"
    quick_bak = HERE / "setup.py.bak"
    shutil.copy2(src, ts_bak)
    shutil.copy2(src, quick_bak)
    print(f"BACKUP CREATED:\n   • {quick_bak.name}\n   • backups/{ts_bak.name}")


def _is_skipped(p: Path) -> bool:
    return any(part in SKIP_DIRS for part in p.relative_to(HERE).parts)


def _discover_project():
    std = set(sys.stdlib_module_names)
    local_names: set[str] = set()
    all_py_files: list[Path] = []

    for p in HERE.rglob("*.py"):
        if _is_skipped(p):
            continue
        all_py_files.append(p)
        local_names.add(p.stem)
    for d in HERE.iterdir():
        if d.is_dir() and d.name not in SKIP_DIRS:
            local_names.add(d.name)

    tracked_groups: dict[str, list[str]] = {}
    win_launchers: list[str] = []
    posix_launchers: list[str] = []

    for p in sorted(HERE.rglob("*")):
        if not p.is_file() or _is_skipped(p):
            continue
        rel = p.relative_to(HERE).as_posix()
        if p.name in ("__init__.py", "setup.py", "auto_wire_setup.py") or p.name.endswith(".bak"):
            continue
        if p.suffix == ".bat":
            win_launchers.append(rel)
        elif p.suffix == ".sh":
            posix_launchers.append(rel)
        elif p.suffix == ".py":
            top = p.relative_to(HERE).parts[0]
            group = "Root Scripts" if len(p.relative_to(HERE).parts) == 1 else f"{top}/"
            tracked_groups.setdefault(group, []).append(rel)

    raw_imports: set[str] = set()
    for f in all_py_files:
        if f.name in ("setup.py", "auto_wire_setup.py"):
            continue
        try:
            tree = ast.parse(f.read_text(encoding="utf-8-sig", errors="ignore"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                raw_imports.add(node.module.split(".")[0])
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    raw_imports.add(alias.name.split(".")[0])

    third_mods = sorted(m for m in raw_imports if m not in std and m not in local_names and not m.startswith("_"))

    common_pips: set[str] = set(CORE_PW_PACKAGES)
    os_pips: dict[str, set[str]] = {
        "Windows": {"pygetwindow", "pywin32", "pycaw", "comtypes", "uiautomation", "screen-brightness-control"},
        "Darwin": {"pyobjc-framework-Cocoa", "pyobjc-framework-ApplicationServices", "pyobjc-framework-Quartz"},
        "Linux": {"python-xlib", "jeepney", "SecretStorage"},
    }
    optional_wired: dict[str, tuple[float, str]] = {}

    for m in third_mods:
        if m in SYSTEM_ONLY_IMPORTS:
            continue
        pip_name = IMPORT_TO_PIP.get(m, m)
        if m in OPTIONAL_PACKAGE_SPECS:
            min_ram, desc = OPTIONAL_PACKAGE_SPECS[m]
            optional_wired[pip_name] = (min_ram, desc)
        elif m in OS_EXCLUSIVE_IMPORTS["Windows"]:
            os_pips["Windows"].add(pip_name)
        elif m in OS_EXCLUSIVE_IMPORTS["Darwin"]:
            os_pips["Darwin"].add(pip_name)
        elif m in OS_EXCLUSIVE_IMPORTS["Linux"]:
            os_pips["Linux"].add(pip_name)
        else:
            common_pips.add(pip_name)

    # Always ensure the 6 core optional fallback packages are wired in setup.py for cross-machine portability
    for default_mod in ("pydub", "piper", "rapidocr_onnxruntime", "PySide6", "shiboken6", "paddleocr"):
        pip_name = IMPORT_TO_PIP.get(default_mod, default_mod)
        if pip_name not in optional_wired:
            optional_wired[pip_name] = OPTIONAL_PACKAGE_SPECS[default_mod]

    optional_list = sorted([(pkg, ram, desc) for pkg, (ram, desc) in optional_wired.items()], key=lambda x: (x[1], x[0].lower()))

    return {
        "tracked_groups": {k: sorted(v) for k, v in sorted(tracked_groups.items())},
        "win_launchers": sorted(win_launchers),
        "posix_launchers": sorted(posix_launchers),
        "third_mods": third_mods,
        "common_pips": sorted(common_pips, key=str.lower),
        "os_pips": {k: sorted(v, key=str.lower) for k, v in os_pips.items()},
        "optional_list": optional_list,
    }

SETUP_TEMPLATE = '"""\nMARK LIV / MAYA AI — Cross-Platform Auto-Wired Master Setup & Health Check (v5.6).\nAuto-wired on: __GENERATED_AT__\n\nSupports Windows (primary), macOS, and Linux automatically:\n  python setup.py                -> Full OS + hardware-aware install (core + OS native + auto-fitted optional pkgs + Playwright + FFmpeg)\n  python setup.py --all-optional -> Attempt ALL optional/heavy packages regardless of RAM (best-effort per package)\n  python setup.py --check        -> Fast cross-platform audit & verification only (no downloads)\n  python auto_wire_setup.py      -> Backup setup.py and re-wire any newly added files/packages\n"""\nfrom __future__ import annotations\n\nimport ast\nimport importlib\nimport importlib.util\nimport platform\nimport shutil\nimport stat\nimport subprocess\nimport sys\nimport warnings\nfrom pathlib import Path\n\nOS = platform.system()  # "Windows" | "Darwin" | "Linux"\nHERE = Path(__file__).resolve().parent\n\nMIN_PY = (3, 11)\nMAX_PY = (3, 13)\n\nSKIP_DIRS = {\n    ".venv", "venv", "env", "__pycache__", ".git", "backups",\n    "build", "dist", "node_modules", "browser_use", "pw_client",\n}\n\n# 1. Cross-platform required packages (Windows + macOS + Linux)\nCOMMON_PACKAGES = __COMMON_PACKAGES__\n\n# 2. OS-specific native packages (Windows gets full priority native suite)\nOS_SPECIFIC_PACKAGES = __OS_SPECIFIC_PACKAGES__\n\n# 3. Optional / heavy packages — ALL wired here; auto-fitted per machine RAM/OS (best-effort, never crashes setup)\n#    Format: (pip_package_name, min_ram_gb, description)\nOPTIONAL_PACKAGES = __OPTIONAL_PACKAGES__\n\n# 4. System-level package manager packages (non-PyPI)\nLINUX_SYSTEM_PACKAGES = [\n    "python3-pyatspi",\n    "wmctrl",\n    "xdg-utils",\n    "pulseaudio-utils",\n    "brightnessctl",\n    "ffmpeg",\n]\n\n# 5. Complete auto-wired project file inventory\nWIRED_PROJECT_FILES = __WIRED_PROJECT_FILES__\n\n# 6. OS-specific launcher scripts\nOS_LAUNCHER_FILES = __OS_LAUNCHER_FILES__\n\nIMPORT_TO_PIP = __IMPORT_TO_PIP__\n\nOS_EXCLUSIVE_IMPORTS = __OS_EXCLUSIVE_IMPORTS__\n\nOPTIONAL_IMPORTS = set(__OPTIONAL_IMPORTS__)\n\n\ndef _run(label: str, args: list[str]) -> None:\n    print(f"\\n▶ {label}")\n    subprocess.run(args, check=True)\n\n\ndef _system_ram_gb() -> float:\n    """Return total system RAM in GB (cross-platform, zero hard dependencies)."""\n    try:\n        import psutil\n        return round(psutil.virtual_memory().total / (1024 ** 3), 1)\n    except Exception:\n        pass\n    try:\n        if OS == "Windows":\n            import ctypes\n            class _MEM(ctypes.Structure):\n                _fields_ = [\n                    ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),\n                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),\n                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),\n                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),\n                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),\n                ]\n            m = _MEM()\n            m.dwLength = ctypes.sizeof(_MEM)\n            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):\n                return round(m.ullTotalPhys / (1024 ** 3), 1)\n        elif OS == "Linux":\n            for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="ignore").splitlines():\n                if line.startswith("MemTotal:"):\n                    return round(int(line.split()[1]) / (1024 ** 2), 1)\n        elif OS == "Darwin":\n            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip()\n            return round(int(out) / (1024 ** 3), 1)\n    except Exception:\n        pass\n    return 8.0\n\n\ndef _free_disk_gb() -> float:\n    try:\n        return round(shutil.disk_usage(HERE).free / (1024 ** 3), 1)\n    except Exception:\n        return 10.0\n\n\ndef _check_python() -> None:\n    v = sys.version_info[:2]\n    if v > MAX_PY:\n        print(f"\\n⚠️  Python {v[0]}.{v[1]} is newer than tested {MAX_PY[0]}.{MAX_PY[1]}. Continuing...")\n        return\n    if v < MIN_PY:\n        print(f"\\n❌ Python {v[0]}.{v[1]} detected — requires Python {MIN_PY[0]}.{MIN_PY[1]}+.")\n        sys.exit(1)\n\n\ndef _install_optional_packages(force_all: bool = False) -> None:\n    """Install wired optional/heavy packages one-by-one based on system RAM/disk & wheel availability."""\n    if not OPTIONAL_PACKAGES:\n        return\n    ram_gb = _system_ram_gb()\n    disk_gb = _free_disk_gb()\n    print(f"\\n▶ Checking {len(OPTIONAL_PACKAGES)} wired optional/heavy package(s) [RAM: {ram_gb} GB | Free Disk: {disk_gb} GB]...")\n\n    for pkg, min_ram, desc in OPTIONAL_PACKAGES:\n        if not force_all and ram_gb < min_ram:\n            print(f"   ⏭️  Skipped {pkg} ({desc}) — needs >= {min_ram} GB RAM (detected {ram_gb} GB; use --all-optional to force).")\n            continue\n        if not force_all and disk_gb < 3.0:\n            print(f"   ⏭️  Skipped {pkg} — low free disk ({disk_gb} GB).")\n            continue\n\n        install_list = [pkg]\n        if pkg == "pydub" and sys.version_info >= (3, 13):\n            install_list.append("audioop-lts")\n\n        try:\n            res = subprocess.run(\n                [sys.executable, "-m", "pip", "install", "--prefer-binary", *install_list],\n                capture_output=True,\n                text=True,\n            )\n            if res.returncode == 0:\n                print(f"   ✅ Installed/Ready: {\', \'.join(install_list)} ({desc})")\n            else:\n                print(f"   ℹ️  Skipped on this system: {pkg} (no compatible wheel/build on {OS} Py{sys.version_info[0]}.{sys.version_info[1]})")\n        except Exception as e:\n            print(f"   ℹ️  Skipped {pkg}: {e}")\n\n\ndef _scan_imports_status() -> tuple[list[str], list[str], list[str], list[str]]:\n    """Return (missing_required_this_os, installed_optional, missing_optional, other_os_wired)."""\n    std = set(sys.stdlib_module_names)\n    local: set[str] = set()\n    py_files: list[Path] = []\n    for p in HERE.rglob("*.py"):\n        if any(part in SKIP_DIRS for part in p.relative_to(HERE).parts):\n            continue\n        py_files.append(p)\n        local.add(p.stem)\n    for d in HERE.iterdir():\n        if d.is_dir() and d.name not in SKIP_DIRS:\n            local.add(d.name)\n\n    other_os: set[str] = set()\n    for os_name, mods in OS_EXCLUSIVE_IMPORTS.items():\n        if os_name != OS:\n            other_os.update(mods)\n\n    imps: set[str] = set()\n    for f in py_files:\n        if f.name in ("setup.py", "auto_wire_setup.py"):\n            continue\n        try:\n            tree = ast.parse(f.read_text(encoding="utf-8-sig", errors="ignore"))\n        except SyntaxError:\n            continue\n        for node in ast.walk(tree):\n            if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:\n                imps.add(node.module.split(".")[0])\n            elif isinstance(node, ast.Import):\n                for alias in node.names:\n                    imps.add(alias.name.split(".")[0])\n\n    third = sorted(m for m in imps if m not in std and m not in local and not m.startswith("_"))\n    req_missing: list[str] = []\n    opt_installed: list[str] = []\n    opt_missing: list[str] = []\n    other_os_wired: list[str] = []\n\n    with warnings.catch_warnings():\n        warnings.simplefilter("ignore")\n        for m in third:\n            if m in other_os or m == "pyatspi":\n                other_os_wired.append(m)\n                continue\n            try:\n                spec = importlib.util.find_spec(m)\n            except Exception:\n                spec = None\n            if m in OPTIONAL_IMPORTS:\n                if spec is None:\n                    opt_missing.append(m)\n                else:\n                    opt_installed.append(m)\n            elif spec is None:\n                req_missing.append(m)\n    return req_missing, opt_installed, opt_missing, other_os_wired\n\n\ndef _ensure_ffmpeg(install_if_missing: bool = True) -> None:\n    if shutil.which("ffmpeg"):\n        print("✅ FFmpeg: READY (cross-platform PW HLS downloads enabled).")\n        return\n    if install_if_missing:\n        if OS == "Windows" and shutil.which("winget"):\n            try:\n                _run("Installing FFmpeg via winget...", ["winget", "install", "--id", "Gyan.FFmpeg", "-e", "--silent"])\n                if shutil.which("ffmpeg"):\n                    print("✅ FFmpeg installed & ready.")\n                    return\n            except Exception as e:\n                print(f"⚠️  FFmpeg winget install skipped: {e}")\n        elif OS == "Darwin" and shutil.which("brew"):\n            try:\n                _run("Installing FFmpeg via Homebrew...", ["brew", "install", "ffmpeg"])\n                if shutil.which("ffmpeg"):\n                    print("✅ FFmpeg installed & ready.")\n                    return\n            except Exception as e:\n                print(f"⚠️  FFmpeg brew install skipped: {e}")\n    hint = {\n        "Windows": "winget install --id Gyan.FFmpeg -e",\n        "Darwin": "brew install ffmpeg",\n        "Linux": "sudo apt install -y ffmpeg   # (or dnf/pacman equivalent)",\n    }.get(OS, "Install ffmpeg via your package manager")\n    print(f"⚠️  FFmpeg not in PATH. Install with: {hint}")\n\n\ndef _verify_all() -> None:\n    """Verify all wired files, OS launchers, PW v5.4 hotfixes, E2E tests, plugin loader, and imports."""\n    (HERE / "config").mkdir(parents=True, exist_ok=True)\n    desk = Path.home() / "Desktop"\n    base_dl = desk if desk.exists() else Path.home()\n    for d in (base_dl / "PW_Downloads", base_dl / "PW_Slides"):\n        try:\n            d.mkdir(parents=True, exist_ok=True)\n        except Exception:\n            pass\n\n    sh_launcher = HERE / "launch_pw_chrome.sh"\n    if OS != "Windows" and sh_launcher.exists():\n        try:\n            sh_launcher.chmod(sh_launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)\n        except Exception:\n            pass\n\n    face = HERE / "core" / "face_model.obj"\n    if not face.exists() or face.stat().st_size < 4096:\n        print("⚠️  core/face_model.obj missing/truncated (avatar will use glowing core fallback).")\n\n    total_wired = 0\n    total_missing = 0\n    for group, files in WIRED_PROJECT_FILES.items():\n        total_wired += len(files)\n        missing = [rel for rel in files if not (HERE / rel).exists()]\n        total_missing += len(missing)\n        if missing:\n            print(f"⚠️  {group} missing ({len(missing)}/{len(files)}): {\', \'.join(missing[:5])}")\n        else:\n            print(f"✅ {group}: {len(files)}/{len(files)} wired files verified.")\n\n    os_files = OS_LAUNCHER_FILES.get(OS, [])\n    missing_os = [rel for rel in os_files if not (HERE / rel).exists()]\n    if missing_os:\n        print(f"⚠️  {OS} Launchers missing: {\', \'.join(missing_os)}")\n    elif os_files:\n        print(f"✅ {OS} Launchers: {len(os_files)}/{len(os_files)} verified ({\', \'.join(os_files)}).")\n\n    known_set = {f for files in WIRED_PROJECT_FILES.values() for f in files}\n    new_unwired = []\n    for p in HERE.rglob("*.py"):\n        if any(part in SKIP_DIRS for part in p.relative_to(HERE).parts):\n            continue\n        rel = p.relative_to(HERE).as_posix()\n        if p.name in ("__init__.py", "setup.py", "auto_wire_setup.py") or p.name.endswith(".bak"):\n            continue\n        if rel not in known_set:\n            new_unwired.append(rel)\n    if new_unwired:\n        print(f"ℹ️  {len(new_unwired)} new unwired file(s) — run `python auto_wire_setup.py`: {\', \'.join(new_unwired[:6])}")\n    else:\n        print(f"✅ Full Repo Wiring: 100% ({total_wired - total_missing}/{total_wired} files wired & present).")\n\n    cdp_file = HERE / "core" / "pw_cdp_bridge.py"\n    ctrl_file = HERE / "plugins" / "pw_control.py"\n    if cdp_file.exists() and ctrl_file.exists():\n        cdp_txt = cdp_file.read_text(encoding="utf-8-sig", errors="ignore")\n        ctrl_txt = ctrl_file.read_text(encoding="utf-8-sig", errors="ignore")\n        v54_ok = (\n            "cdp_browser_fetch" in cdp_txt\n            and ("Lecture Timestamps:" + chr(92) * 2 + "n") in cdp_txt\n            and "_launch_cdp_browser" in ctrl_txt\n        )\n        print("✅ PW v5.4 Cross-Platform Patches: ACTIVE." if v54_ok else "⚠️  PW v5.4 cross-platform markers incomplete.")\n\n    e2e = HERE / "tests" / "test_pw_ultimate.py"\n    if e2e.exists():\n        res = subprocess.run([sys.executable, str(e2e)], cwd=str(HERE), capture_output=True, text=True)\n        if res.returncode == 0:\n            print(f"✅ PW E2E Tests: {res.stdout.strip()}")\n        else:\n            print(f"⚠️  PW E2E Test issue: {(res.stderr or res.stdout).strip()[:200]}")\n\n    try:\n        sys.path.insert(0, str(HERE))\n        from core import plugin_loader as pl\n        for mod_name, fname in (\n            ("plugins.pw_control", "pw_control.py"),\n            ("plugins.study_protocol", "study_protocol.py"),\n        ):\n            if (HERE / "plugins" / fname).exists():\n                val = pl._validate(importlib.import_module(mod_name), fname)\n                print(f"✅ Plugin Loader [{fname}]: valid={val.valid} (name={val.name})")\n    except Exception as e:\n        print(f"⚠️  Plugin loader check skipped: {e}")\n\n    req_missing, opt_installed, opt_missing, other_os_wired = _scan_imports_status()\n    if req_missing:\n        pip_hints = [IMPORT_TO_PIP.get(m, m) for m in req_missing]\n        print(f"⚠️  Missing required packages for {OS}: {\', \'.join(req_missing)}")\n        print(f"    Install: python -m pip install {\' \'.join(sorted(set(pip_hints)))}")\n    else:\n        print(f"✅ Project Imports Audit ({OS}): 0 missing required packages.")\n\n    opt_names = [p[0] for p in OPTIONAL_PACKAGES]\n    print(f"✅ Optional/Heavy Packages WIRED in setup.py ({len(opt_names)}): {\', \'.join(opt_names)}")\n    if opt_installed:\n        print(f"   • Active on this PC    : {\', \'.join(opt_installed)}")\n    if opt_missing:\n        print(f"   • Auto-fitted on setup : {\', \'.join(opt_missing)} (run `python setup.py` or `--all-optional`)")\n    if other_os_wired:\n        print(f"✅ Other-OS Native Packages WIRED for macOS/Linux ({len(other_os_wired)}): {\', \'.join(other_os_wired)}")\n\n\ndef main() -> None:\n    check_only = "--check" in sys.argv\n    force_all = "--all-optional" in sys.argv\n    ram_gb = _system_ram_gb()\n    mode_lbl = "AUDIT & VERIFY (--check)" if check_only else ("FULL + ALL-OPTIONAL" if force_all else "CROSS-PLATFORM AUTO-FIT INSTALL")\n    print(f"⚙  MARK LIV / MAYA AI setup v5.6 [{mode_lbl}] — OS: {OS} ({platform.machine()}), RAM: {ram_gb} GB, Python {sys.version_info[0]}.{sys.version_info[1]}")\n    _check_python()\n\n    if not check_only:\n        req_file = HERE / "requirements.txt"\n        if req_file.exists():\n            _run("Installing base requirements.txt...", [sys.executable, "-m", "pip", "install", "-r", str(req_file)])\n\n        if COMMON_PACKAGES:\n            try:\n                _run(f"Installing {len(COMMON_PACKAGES)} cross-platform required packages...",\n                     [sys.executable, "-m", "pip", "install", *COMMON_PACKAGES])\n            except (subprocess.CalledProcessError, FileNotFoundError) as e:\n                print(f"⚠️  Common packages pip warning: {e}")\n\n        os_pkgs = OS_SPECIFIC_PACKAGES.get(OS, [])\n        if os_pkgs:\n            try:\n                _run(f"Installing {OS}-specific native packages...",\n                     [sys.executable, "-m", "pip", "install", *os_pkgs])\n            except (subprocess.CalledProcessError, FileNotFoundError) as e:\n                print(f"⚠️  {OS}-specific pip warning: {e}")\n\n        # Hardware & compatibility auto-fit for all optional/heavy packages (best-effort, non-fatal)\n        _install_optional_packages(force_all=force_all)\n\n        try:\n            _run("Installing Playwright browsers (chromium + firefox)...",\n                 [sys.executable, "-m", "playwright", "install", "chromium", "firefox"])\n        except (subprocess.CalledProcessError, FileNotFoundError) as e:\n            print(f"⚠️  Playwright browsers skipped: {e}")\n\n    _ensure_ffmpeg(install_if_missing=not check_only)\n    _verify_all()\n\n    if OS == "Windows":\n        try:\n            import win32com.client  # noqa: F401\n        except ImportError:\n            postinstall = Path(sys.executable).parent / "Scripts" / "pywin32_postinstall.py"\n            print(f"⚠️  pywin32 fallback active. Fix: {sys.executable} {postinstall} -install")\n    elif OS == "Linux":\n        print(f"ℹ️  Linux system packages tip: sudo apt install -y {\' \'.join(LINUX_SYSTEM_PACKAGES)}")\n    elif OS == "Darwin":\n        print("ℹ️  macOS tip: allow Accessibility & Screen Recording permissions in System Settings for global hotkeys.")\n\n    launch_hint = "LAUNCH_PW_CHROME.bat" if OS == "Windows" else "./launch_pw_chrome.sh"\n    print("\\n✅ Cross-Platform Setup v5.6 Complete!")\n    print("   1) Launch Jarvis     : python main.py")\n    print(f"   2) Launch PW CDP     : {launch_hint} (or say \'PW kholo\')")\n    print("   3) Re-verify         : python setup.py --check")\n    print("   4) Install optionals : python setup.py (auto-fit) OR python setup.py --all-optional")\n    print("   5) Re-wire new files : python auto_wire_setup.py")\n\n\nif __name__ == "__main__":\n    main()\n'


def _render_setup_py(info: dict) -> str:
    replacements = {
        "__GENERATED_AT__": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "__COMMON_PACKAGES__": pprint.pformat(info["common_pips"], indent=4, width=100),
        "__OS_SPECIFIC_PACKAGES__": pprint.pformat(info["os_pips"], indent=4, width=100),
        "__OPTIONAL_PACKAGES__": pprint.pformat(info["optional_list"], indent=4, width=100),
        "__WIRED_PROJECT_FILES__": pprint.pformat(info["tracked_groups"], indent=4, width=100),
        "__OS_LAUNCHER_FILES__": pprint.pformat(
            {
                "Windows": info["win_launchers"],
                "Darwin": info["posix_launchers"],
                "Linux": info["posix_launchers"],
            },
            indent=4,
            width=100,
        ),
        "__IMPORT_TO_PIP__": pprint.pformat(IMPORT_TO_PIP, indent=4, width=100),
        "__OS_EXCLUSIVE_IMPORTS__": pprint.pformat({k: sorted(v) for k, v in OS_EXCLUSIVE_IMPORTS.items()}, indent=4, width=100),
        "__OPTIONAL_IMPORTS__": pprint.pformat(sorted(OPTIONAL_PACKAGE_SPECS.keys()), indent=4, width=100),
    }
    out = SETUP_TEMPLATE
    for key, val in replacements.items():
        out = out.replace(key, val)
    return out


def main() -> None:
    print(f"=== JARVIS CROSS-PLATFORM AUTO-WIRER v5.6 ({OS}) ===")
    _backup_setup()
    info = _discover_project()

    new_setup_text = _render_setup_py(info)
    (HERE / "setup.py").write_text(new_setup_text, encoding="utf-8")

    total_f = sum(len(v) for v in info["tracked_groups"].values()) + len(info["win_launchers"]) + len(info["posix_launchers"])
    opt_names = [x[0] for x in info["optional_list"]]
    print(f"\n⚡ setup.py (v5.6) WRITTEN with 100% wiring:")
    print(f"   • Project Files wired           : {total_f}")
    print(f"   • Cross-Platform Common Pkgs    : {len(info['common_pips'])}")
    print(f"   • OS-Specific Native Pkgs       : Win={len(info['os_pips']['Windows'])}, macOS={len(info['os_pips']['Darwin'])}, Linux={len(info['os_pips']['Linux'])}")
    print(f"   • Optional/Heavy Pkgs WIRED ({len(opt_names)}): {', '.join(opt_names)}")

    print("\n🔍 Running final verification (python setup.py --check)...\n" + "-" * 60)
    subprocess.run([sys.executable, str(HERE / "setup.py"), "--check"], cwd=str(HERE))


if __name__ == "__main__":
    main()
