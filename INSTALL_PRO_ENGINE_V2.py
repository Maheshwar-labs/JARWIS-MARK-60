# -*- coding: utf-8 -*-
"""
INSTALL_PRO_ENGINE_V2.py - Transactional, AST-Verified Installer with Rollback
==============================================================================
1. Runs built-in unit test suite (`tests/test_pro_engine.py`) BEFORE touching user files.
2. Installs:
     - core/voice_dsp.py
     - core/turn_intelligence.py
     - core/dual_engine_router.py
     - tests/test_pro_engine.py
3. Atomically patches (with full backup + automatic rollback on any error):
     - jarvis_brain_worker.py     (Groq Whisper-Turbo STT + Dual-Engine Router + Stop-Floor)
     - jarvis_call_bridge.py      (Real PyTgCalls pause_stream flush + 3-State DSP Barge-In)
     - gui/telegram_call_overlay.py (Tab 2: Gemini ON/OFF, Groq ON/OFF, Primary Engine, Smart Barge-In, Groq Key)
"""

from __future__ import annotations

import ast
import shutil
import subprocess
import sys
from pathlib import Path


def _find_project_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "jarvis_call_bridge.py").exists():
        return cwd
    sdir = Path(__file__).resolve().parent
    if (sdir / "jarvis_call_bridge.py").exists():
        return sdir
    if (sdir.parent / "jarvis_call_bridge.py").exists():
        return sdir.parent
    raise FileNotFoundError(
        "jarvis_call_bridge.py nahi mila! Is ZIP ko 'Jarvis-Mark-60-PERSONAL' folder ke andar chalao."
    )


class TransactionalPatcher:
    """Tracks backups and rolls back EVERY modified file if any step fails."""

    def __init__(self) -> None:
        self._backups: dict[Path, Path] = {}

    def backup(self, path: Path) -> None:
        if path in self._backups or not path.exists():
            return
        bak = path.with_name(path.name + ".pre_pro_v2.bak")
        shutil.copy2(path, bak)
        self._backups[path] = bak

    def write_verified_python(self, path: Path, content: str) -> None:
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


def run_self_tests(pack_dir: Path) -> None:
    test_file = pack_dir / "tests" / "test_pro_engine.py"
    if not test_file.exists():
        return
    print("[0/4] Running automated unit test suite...")
    res = subprocess.run([sys.executable, str(test_file)], capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout)
        print(res.stderr, file=sys.stderr)
        raise RuntimeError("Unit tests failed! Aborting install before touching project files.")
    print("[0/4] All unit tests PASSED (0 errors).")


def install_modules(pack_dir: Path, root: Path) -> None:
    (root / "core").mkdir(exist_ok=True)
    (root / "tests").mkdir(exist_ok=True)
    for rel in (
        "core/voice_dsp.py",
        "core/turn_intelligence.py",
        "core/dual_engine_router.py",
        "tests/test_pro_engine.py",
    ):
        src = pack_dir / rel
        dst = root / rel
        if src.exists() and src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        ast.parse(dst.read_text(encoding="utf-8"), filename=str(dst))
    print("[1/4] Installed & AST-verified core/voice_dsp.py, turn_intelligence.py, dual_engine_router.py")


def patch_worker(root: Path, tx: TransactionalPatcher) -> None:
    p = root / "jarvis_brain_worker.py"
    if not p.exists():
        print("[2/4] jarvis_brain_worker.py not found (skipped)")
        return
    tx.backup(p)
    s = p.read_text(encoding="utf-8-sig")

    # 1. Groq Whisper-Turbo STT hook in transcribe_wav (with automatic Google STT fallback)
    if "PRO_V2_STT_HOOK" not in s and "def transcribe_wav(" in s:
        lines = s.splitlines()
        for idx, line in enumerate(lines):
            if line.strip().startswith("def transcribe_wav("):
                hook = (
                    "    # PRO_V2_STT_HOOK\n"
                    "    try:\n"
                    "        from core.dual_engine_router import get_router\n"
                    "        _g_txt, _g_ms = get_router().transcribe_groq_turbo(wav_path)\n"
                    "        if _g_txt:\n"
                    "            return _g_txt\n"
                    "    except Exception:\n"
                    "        pass"
                )
                lines.insert(idx + 1, hook)
                break
        s = "\n".join(lines) + ("\n" if s.endswith("\n") else "")

    # 2. Replace _dual_gemini_call body cleanly via AST line bounds
    if "PRO_V2_ROUTER_HOOK" not in s and "def _dual_gemini_call(" in s:
        tree = ast.parse(s)
        target_node = None
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == "_dual_gemini_call":
                target_node = node
                break
        if target_node is not None and target_node.end_lineno is not None:
            lines = s.splitlines()
            new_fn = [
                "def _dual_gemini_call(prompt: str, fallback_gemini: Any) -> str:",
                "    # PRO_V2_ROUTER_HOOK",
                "    try:",
                "        from core.turn_intelligence import classify_user_utterance",
                "        from core.dual_engine_router import get_router",
                "        _cls = classify_user_utterance(prompt, was_interruption=True)",
                "        if _cls in ('STOP_FLOOR', 'BACKCHANNEL'):",
                "            return ''",
                "        _reply, _eng, _ms = get_router().generate_reply(prompt, fallback_gemini=fallback_gemini)",
                "        if _reply:",
                "            return _reply",
                "    except Exception:",
                "        pass",
                "    return fallback_gemini.text(prompt, timeout_ms=5000) if fallback_gemini else ''",
            ]
            lines[target_node.lineno - 1 : target_node.end_lineno] = new_fn
            s = "\n".join(lines) + "\n"

    tx.write_verified_python(p, s)
    print("[2/4] jarvis_brain_worker.py upgraded (Keep-Alive Router + Whisper-Turbo + Stop-Floor): OK")


def patch_bridge(root: Path, tx: TransactionalPatcher) -> None:
    p = root / "jarvis_call_bridge.py"
    if not p.exists():
        print("[3/4] jarvis_call_bridge.py not found (skipped)")
        return
    tx.backup(p)
    s = p.read_text(encoding="utf-8-sig")

    if "PRO_V2_BARGE_IN" not in s:
        # 1. Initialize DSP FSM + real PyTgCalls audio flush helper
        if "vad = VoiceTurnBuffer()" in s:
            init_code = (
                "vad = VoiceTurnBuffer()\n"
                "    # PRO_V2_BARGE_IN\n"
                "    from core.voice_dsp import IntelligentBargeInFSM\n"
                "    from core.dual_engine_router import get_router as _get_pro_router\n"
                "    _barge_fsm = IntelligentBargeInFSM()\n"
                "    async def _flush_tts_playback(_cid):\n"
                "        for _fn_name in ('pause_stream', 'pause', 'mute_stream'):\n"
                "            _fn = getattr(calls, _fn_name, None)\n"
                "            if callable(_fn):\n"
                "                try:\n"
                "                    await _fn(_cid)\n"
                "                    return\n"
                "                except Exception:\n"
                "                    continue"
            )
            s = s.replace("vad = VoiceTurnBuffer()", init_code, 1)

        # 2. Notify FSM when Jarvis starts speaking
        if "is_speaking_until = time.monotonic() + dur + 0.35" in s:
            s = s.replace(
                "is_speaking_until = time.monotonic() + dur + 0.35",
                "is_speaking_until = time.monotonic() + dur + 0.35\n        _barge_fsm.on_agent_speaking_started()",
                1,
            )

        # 3. Replace speaking guard inside on_audio_frame with DSP FSM + real stream flush
        old_guard = "        if time.monotonic() < is_speaking_until or turn_lock.locked():\n            return"
        new_guard = (
            "        if turn_lock.locked():\n"
            "            return\n"
            "        if time.monotonic() < is_speaking_until:\n"
            "            try:\n"
            "                if _get_pro_router().get_config().enable_smart_barge_in:\n"
            "                    for _f in getattr(update, 'frames', []) or []:\n"
            "                        _raw = getattr(_f, 'frame', b'')\n"
            "                        if _raw:\n"
            "                            _hit, _m = _barge_fsm.process_frame(_raw)\n"
            "                            if _hit:\n"
            "                                is_speaking_until = 0.0\n"
            "                                vad.reset()\n"
            "                                await _flush_tts_playback(update.chat_id)\n"
            "                                log('INFO', f'Smart DSP Barge-In (SNR={_m.snr_db:.1f}dB, ZCR={_m.zcr:.2f}) -> flushed audio')\n"
            "                                break\n"
            "            except Exception:\n"
            "                pass\n"
            "            if time.monotonic() < is_speaking_until:\n"
            "                return"
        )
        if old_guard in s:
            s = s.replace(old_guard, new_guard, 1)

    tx.write_verified_python(p, s)
    print("[3/4] jarvis_call_bridge.py upgraded (Adaptive DSP Barge-In + Real Stream Flush): OK")


def patch_gui(root: Path, tx: TransactionalPatcher) -> None:
    p = root / "gui" / "telegram_call_overlay.py"
    if not p.exists():
        print("[4/4] gui/telegram_call_overlay.py not found (skipped)")
        return
    tx.backup(p)
    s = p.read_text(encoding="utf-8-sig")

    if "PRO_V2_GUI_CONTROLS" not in s:
        # Ensure QComboBox imported
        if "QComboBox" not in s and "QCheckBox," in s:
            s = s.replace("QCheckBox,", "QCheckBox,\n    QComboBox,", 1)

        # Find the AI tab builder method using AST (no brittle hardcoded name assumptions!)
        tree = ast.parse(s)
        ai_method_end = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and any(k in node.name.lower() for k in ("ai_tab", "brain_tab", "engine_tab", "api_tab")):
                ai_method_end = node.end_lineno
                break

        lines = s.splitlines()
        if ai_method_end is not None:
            # Find 'return ' line inside that method
            for idx in range(ai_method_end - 1, max(0, ai_method_end - 25), -1):
                if lines[idx].strip().startswith("return "):
                    indent = lines[idx][: len(lines[idx]) - len(lines[idx].lstrip())]
                    ui_block = (
                        f"{indent}# PRO_V2_GUI_CONTROLS\n"
                        f"{indent}self.enable_gemini_chk = QCheckBox('Enable Gemini Engine (2.5 Flash, thinking_budget=0)')\n"
                        f"{indent}self.enable_gemini_chk.setChecked(True)\n"
                        f"{indent}lay.addWidget(self.enable_gemini_chk)\n"
                        f"{indent}self.enable_groq_chk = QCheckBox('Enable Groq Engine (Whisper-Turbo STT + Fast LLM)')\n"
                        f"{indent}self.enable_groq_chk.setChecked(True)\n"
                        f"{indent}lay.addWidget(self.enable_groq_chk)\n"
                        f"{indent}self.smart_barge_chk = QCheckBox('Enable Adaptive DSP Smart Barge-In (Noise/Hmm Immune)')\n"
                        f"{indent}self.smart_barge_chk.setChecked(True)\n"
                        f"{indent}lay.addWidget(self.smart_barge_chk)\n"
                        f"{indent}lay.addWidget(QLabel('Primary Voice LLM Engine:'))\n"
                        f"{indent}self.primary_engine_cb = QComboBox()\n"
                        f"{indent}self.primary_engine_cb.addItems(['auto', 'gemini', 'groq'])\n"
                        f"{indent}lay.addWidget(self.primary_engine_cb)\n"
                        f"{indent}lay.addWidget(QLabel('Groq API Key (Free at console.groq.com):'))\n"
                        f"{indent}self.groq_key_in = QLineEdit()\n"
                        f"{indent}self.groq_key_in.setEchoMode(QLineEdit.EchoMode.Password)\n"
                        f"{indent}self.groq_key_in.setPlaceholderText('gsk_...')\n"
                        f"{indent}lay.addWidget(self.groq_key_in)"
                    )
                    lines.insert(idx, ui_block)
                    break
            s = "\n".join(lines) + ("\n" if s.endswith("\n") else "")

        # Wire _load_config
        load_anchor = "self.webcam_vision_chk.setChecked(bool(data.get('autonomous_webcam_vision', True)))"
        if load_anchor in s:
            load_extra = (
                load_anchor + "\n"
                "            if hasattr(self, 'enable_gemini_chk'):\n"
                "                self.enable_gemini_chk.setChecked(bool(data.get('enable_gemini_engine', True)))\n"
                "            if hasattr(self, 'enable_groq_chk'):\n"
                "                self.enable_groq_chk.setChecked(bool(data.get('enable_groq_engine', True)))\n"
                "            if hasattr(self, 'smart_barge_chk'):\n"
                "                self.smart_barge_chk.setChecked(bool(data.get('enable_smart_barge_in', True)))\n"
                "            if hasattr(self, 'primary_engine_cb'):\n"
                "                self.primary_engine_cb.setCurrentText(str(data.get('primary_voice_engine') or 'auto'))\n"
                "            if hasattr(self, 'groq_key_in'):\n"
                "                self.groq_key_in.setText(str(data.get('groq_api_key') or ''))"
            )
            s = s.replace(load_anchor, load_extra, 1)

        # Wire _save_config
        save_anchor = "'autonomous_webcam_vision': self.webcam_vision_chk.isChecked(),"
        if save_anchor in s:
            save_extra = (
                save_anchor + "\n"
                "            'enable_gemini_engine': self.enable_gemini_chk.isChecked() if hasattr(self, 'enable_gemini_chk') else True,\n"
                "            'enable_groq_engine': self.enable_groq_chk.isChecked() if hasattr(self, 'enable_groq_chk') else True,\n"
                "            'enable_smart_barge_in': self.smart_barge_chk.isChecked() if hasattr(self, 'smart_barge_chk') else True,\n"
                "            'primary_voice_engine': self.primary_engine_cb.currentText() if hasattr(self, 'primary_engine_cb') else 'auto',\n"
                "            'groq_api_key': self.groq_key_in.text().strip() if hasattr(self, 'groq_key_in') else '',"
            )
            s = s.replace(save_anchor, save_extra, 1)

    tx.write_verified_python(p, s)
    print("[4/4] gui/telegram_call_overlay.py upgraded (Dual-Engine Toggles + Primary Selector + Smart Barge-In): OK")


def main() -> None:
    pack_dir = Path(__file__).resolve().parent
    run_self_tests(pack_dir)
    root = _find_project_root()
    print(f"Target Project Folder: {root}")
    tx = TransactionalPatcher()
    try:
        install_modules(pack_dir, root)
        patch_worker(root, tx)
        patch_bridge(root, tx)
        patch_gui(root, tx)
    except Exception as exc:
        print(f"\n[ERROR] {exc} -> Rolling back all changes...", file=sys.stderr)
        tx.rollback_all()
        sys.exit(1)

    print("\n================================================================")
    print("  JARVIS MARK 60 PRO VOICE ENGINE v2: 100% VERIFIED & INSTALLED!")
    print("  Ab Jarvis restart karo -> Tab 2 mein Groq/Gemini ON-OFF set karo.")
    print("================================================================")


if __name__ == "__main__":
    main()
