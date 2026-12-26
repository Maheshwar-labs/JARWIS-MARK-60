"""gui/telegram_call_overlay.py - Jarvis Mark 60 Pro Telegram Voice Call Hub."""
import json
import os
import sys
from pathlib import Path

from PyQt6.QtCore import QProcess, QProcessEnvironment
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import (
    QScrollArea,

    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
DOWNLOADS_DIR = Path.home() / "Downloads"
CONFIG_PATH = DOWNLOADS_DIR / "telegram_call_config.json"
BRIDGE_SCRIPT = ROOT_DIR / "jarvis_call_bridge.py"


def _find_bridge_python() -> str:
    """Prefer the user's venv python if present, else fall back to current sys.executable."""
    candidates = (
        ROOT_DIR / ".venv" / "Scripts" / "python.exe",
        Path.home() / "venv" / "Scripts" / "python.exe",
        ROOT_DIR / "venv" / "Scripts" / "python.exe",
        ROOT_DIR / ".venv" / "bin" / "python",
        Path.home() / "venv" / "bin" / "python",
        ROOT_DIR / "venv" / "bin" / "python",
    )
    for c in candidates:
        if c.exists():
            return str(c)
    return sys.executable


class TelegramCallOverlay(QDialog):
    """Pro Call Hub: Telegram Auth, Dual Gemini API Fallback, Custom Auto-Call Timing & Guardian."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._proc: QProcess | None = None
        self._auto_phone_sent = False
        self._schedules: list[dict] = []
        self._raw_config: dict = {}

        self.setWindowTitle("Telegram Voice Call Pro - Jarvis Mark 60")
        self.setMinimumSize(620, 480)
        self.resize(700, 620)
        self.setMinimumWidth(580)
        self.setMaximumHeight(720)
        self.setStyleSheet(
            """
            QDialog { background-color: #0b111b; color: #e6f1ff; }
            QLabel { color: #cfe6ff; font-size: 12px; }
            QCheckBox { color: #cfe6ff; font-size: 12px; spacing: 6px; }
            QLineEdit, QComboBox, QSpinBox {
                background-color: #121c2b; color: #ffffff;
                border: 1px solid #24405c; border-radius: 6px; padding: 5px 8px;
            }
            QListWidget {
                background-color: #0d1624; color: #e6f1ff;
                border: 1px solid #24405c; border-radius: 6px; padding: 4px;
                font-size: 12px;
            }
            QTabWidget::pane {
                border: 1px solid #24405c; border-radius: 6px;
                background-color: #0e1726; padding: 6px;
            }
            QTabBar::tab {
                background-color: #121c2b; color: #8fb4d9;
                border: 1px solid #24405c; border-bottom: none;
                border-top-left-radius: 6px; border-top-right-radius: 6px;
                padding: 6px 12px; margin-right: 3px; font-weight: bold;
            }
            QTabBar::tab:selected {
                background-color: #16304b; color: #5ad7ff;
                border-color: #5ad7ff;
            }
            QTextEdit {
                background-color: #070c14; color: #9be9a8;
                border: 1px solid #24405c; border-radius: 6px; padding: 6px;
                font-family: Consolas, monospace; font-size: 11px;
            }
            QPushButton {
                background-color: #16304b; color: #e6f1ff;
                border: 1px solid #2e6da4; border-radius: 6px; padding: 6px 12px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #1e4268; }
            """
        )
        self._build_ui()
        self._load_config()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        lay.setContentsMargins(16, 12, 16, 12)

        title = QLabel("TELEGRAM VOICE CALL // MARK 60 PRO HUB")
        title.setStyleSheet("font-size: 15px; font-weight: bold; color: #5ad7ff;")
        lay.addWidget(title)

        sub = QLabel(f"Config: {CONFIG_PATH}")
        sub.setStyleSheet("font-size: 11px; color: #7f9bb8;")
        lay.addWidget(sub)
        self.hw_lbl = QLabel("Detecting hardware...")
        self.hw_lbl.setStyleSheet("font-size: 11px; font-weight: bold; color: #5ad7ff; background-color: #101d30; border: 1px solid #24405c; border-radius: 5px; padding: 4px 8px;")
        lay.addWidget(self.hw_lbl)
        self._refresh_hw_banner()

        self.tabs = QTabWidget()
        self.tabs.addTab(self._wrap_scroll(self._build_account_tab()), "1. Telegram")
        self.tabs.addTab(self._wrap_scroll(self._build_ai_tab()), "2. Dual Gemini AI")
        self.tabs.addTab(self._wrap_scroll(self._build_schedule_tab()), "3. Auto-Call Timing")
        self.tabs.addTab(self._wrap_scroll(self._build_guardian_tab()), "4. Quiet & Guardian")
        lay.addWidget(self.tabs)

        self.status_lbl = QLabel("Status: Ready")
        self.status_lbl.setStyleSheet("color: #7ee787; font-size: 12px;")
        lay.addWidget(self.status_lbl)

        row1 = QHBoxLayout()
        save_btn = QPushButton("Save Config")
        save_btn.clicked.connect(lambda: self._save_config(auto_launch=True))
        row1.addWidget(save_btn)

        standby_btn = QPushButton("Start Standby")
        standby_btn.clicked.connect(lambda: self._start_bridge("standby"))
        row1.addWidget(standby_btn)
        lay.addLayout(row1)

        row2 = QHBoxLayout()
        call_btn = QPushButton("Call Me Now")
        call_btn.clicked.connect(lambda: self._start_bridge("call"))
        row2.addWidget(call_btn)

        news_btn = QPushButton("News Call")
        news_btn.clicked.connect(lambda: self._start_bridge("news"))
        row2.addWidget(news_btn)

        stop_btn = QPushButton("Stop")
        stop_btn.clicked.connect(self._stop_bridge)
        row2.addWidget(stop_btn)
        lay.addLayout(row2)

        # Auto-appearing OTP / Login Verification Box
        self.otp_frame = QFrame()
        self.otp_frame.setStyleSheet(
            "QFrame { background-color: #132238; border: 1px solid #5ad7ff; border-radius: 8px; padding: 6px; }"
        )
        otp_lay = QVBoxLayout(self.otp_frame)
        otp_lay.setContentsMargins(8, 6, 8, 6)
        otp_lay.setSpacing(6)

        self.otp_lbl = QLabel("Telegram Login OTP (Telegram app mein aaya code daalo):")
        self.otp_lbl.setStyleSheet("color: #5ad7ff; font-weight: bold; border: none;")
        otp_lay.addWidget(self.otp_lbl)

        otp_row = QHBoxLayout()
        self.otp_in = QLineEdit()
        self.otp_in.setPlaceholderText("5-digit OTP code yahan likho aur Enter dabao")
        self.otp_in.returnPressed.connect(self._send_otp)
        otp_row.addWidget(self.otp_in)

        otp_btn = QPushButton("Submit OTP")
        otp_btn.clicked.connect(self._send_otp)
        otp_row.addWidget(otp_btn)
        otp_lay.addLayout(otp_row)
        self.otp_frame.hide()
        lay.addWidget(self.otp_frame)

        lay.addWidget(QLabel("Live Bridge Console:"))
        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMinimumHeight(115)
        self.log_box.setPlaceholderText("Logs aur errors yahan dikhenge...")
        lay.addWidget(self.log_box)

    def _build_account_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(6)

        lay.addWidget(QLabel("Telegram API ID (my.telegram.org):"))
        self.api_id_in = QLineEdit()
        self.api_id_in.setPlaceholderText("e.g. 12345678")
        lay.addWidget(self.api_id_in)

        lay.addWidget(QLabel("Telegram API Hash:"))
        self.api_hash_in = QLineEdit()
        self.api_hash_in.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_hash_in.setPlaceholderText("Your api_hash")
        lay.addWidget(self.api_hash_in)

        lay.addWidget(QLabel("Your Main Phone Number (jis par call aayega, with +91):"))
        self.phone_in = QLineEdit()
        self.phone_in.setPlaceholderText("e.g. +919876543210")
        lay.addWidget(self.phone_in)

        lay.addWidget(QLabel("Jarvis Caller Phone Number (jis account se call jayega, with +91):"))
        self.caller_phone_in = QLineEdit()
        self.caller_phone_in.setPlaceholderText("e.g. +917017528869")
        lay.addWidget(self.caller_phone_in)

        row = QHBoxLayout()
        row.addWidget(QLabel("Voice Language:"))
        self.lang_box = QComboBox()
        self.lang_box.addItems(["hi", "en"])
        row.addWidget(self.lang_box)

        row.addWidget(QLabel("Call Timeout (sec):"))
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(15, 180)
        self.timeout_spin.setValue(60)
        row.addWidget(self.timeout_spin)
        lay.addLayout(row)
        return w

    def _build_ai_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(7)

        lay.addWidget(QLabel("Call AI Engine Mode:"))
        self.engine_box = QComboBox()
        self.engine_box.addItems([
            "Gemini Dual-Key Turbo (Fast + 94 Plugins)",
            "Classic Mark 60 Brain Only",
        ])
        lay.addWidget(self.engine_box)

        lay.addWidget(QLabel("Gemini API Key 1 (Primary Engine):"))
        self.gemini_key1_in = QLineEdit()
        self.gemini_key1_in.setEchoMode(QLineEdit.EchoMode.Password)
        self.gemini_key1_in.setPlaceholderText("AIzaSy... (Primary Key)")
        lay.addWidget(self.gemini_key1_in)

        lay.addWidget(QLabel("Gemini API Key 2 (Double-Engine Auto-Fallback):"))
        self.gemini_key2_in = QLineEdit()
        self.gemini_key2_in.setEchoMode(QLineEdit.EchoMode.Password)
        self.gemini_key2_in.setPlaceholderText("AIzaSy... (Backup Key for unlimited failover)")
        lay.addWidget(self.gemini_key2_in)

        self.auto_fallback_chk = QCheckBox("Enable Auto-Failover (Key 1 -> Key 2 -> Classic Brain)")
        self.auto_fallback_chk.setChecked(True)
        lay.addWidget(self.auto_fallback_chk)

        hint = QLabel("Tip: Key 1 ki rate-limit ya error aate hi bridge bina call kate Key 2 par switch ho jayega.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #7f9bb8; font-size: 11px;")
        lay.addWidget(hint)
        lay.addStretch()
        # PRO_V2_GUI_CONTROLS
        self.enable_gemini_chk = QCheckBox('Enable Gemini Engine (2.5 Flash, thinking_budget=0)')
        self.enable_gemini_chk.setChecked(True)
        lay.addWidget(self.enable_gemini_chk)
        self.enable_groq_chk = QCheckBox('Enable Groq Engine (Whisper-Turbo STT + Fast LLM)')
        self.enable_groq_chk.setChecked(True)
        lay.addWidget(self.enable_groq_chk)
        self.smart_barge_chk = QCheckBox('Enable Adaptive DSP Smart Barge-In (Noise/Hmm Immune)')
        self.smart_barge_chk.setChecked(True)
        lay.addWidget(self.smart_barge_chk)
        self.voice_lock_chk = QCheckBox('Enable Owner Voice Lock (Silero VAD + Resemblyzer)')
        self.voice_lock_chk.setChecked(True)
        lay.addWidget(self.voice_lock_chk)
        lay.addWidget(QLabel('Primary Voice LLM Engine:'))
        self.primary_engine_cb = QComboBox()
        self.primary_engine_cb.addItems(['auto', 'gemini', 'groq'])
        lay.addWidget(self.primary_engine_cb)
        lay.addWidget(QLabel('Groq API Key (Free at console.groq.com):'))
        self.groq_key_in = QLineEdit()
        self.groq_key_in.setEchoMode(QLineEdit.EchoMode.Password)
        self.groq_key_in.setPlaceholderText('gsk_...')
        lay.addWidget(self.groq_key_in)
        return w

    def _build_schedule_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(6)

        lay.addWidget(QLabel("Scheduled Auto-Calls (Time + AM / PM):"))
        self.sched_list = QListWidget()
        self.sched_list.setMaximumHeight(95)
        lay.addWidget(self.sched_list)

        r1 = QHBoxLayout()
        self.sched_time_in = QLineEdit()
        self.sched_time_in.setPlaceholderText("07:00")
        self.sched_time_in.setMaximumWidth(75)
        r1.addWidget(self.sched_time_in)
        self.sched_ampm_cb = QComboBox()
        self.sched_ampm_cb.addItems(["AM", "PM"])
        self.sched_ampm_cb.setMaximumWidth(65)
        r1.addWidget(self.sched_ampm_cb)

        self.sched_mode_box = QComboBox()
        self.sched_mode_box.addItems(["news", "call"])
        r1.addWidget(self.sched_mode_box)

        self.sched_days_box = QComboBox()
        self.sched_days_box.addItems(["daily", "weekdays", "weekends"])
        r1.addWidget(self.sched_days_box)

        add_btn = QPushButton("+ Add")
        add_btn.clicked.connect(self._add_schedule)
        r1.addWidget(add_btn)

        del_btn = QPushButton("Remove")
        del_btn.clicked.connect(self._remove_schedule)
        r1.addWidget(del_btn)
        lay.addLayout(r1)

        self.sched_msg_in = QLineEdit()
        self.sched_msg_in.setPlaceholderText("Optional custom message (e.g. Good morning sir, padhai ka time ho gaya!)")
        lay.addWidget(self.sched_msg_in)
        return w

    def _build_guardian_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(7)

        self.quiet_chk = QCheckBox("Enable Quiet Hours (No auto-calls during sleep)")
        self.quiet_chk.setChecked(True)
        lay.addWidget(self.quiet_chk)

        qrow = QHBoxLayout()
        qrow.addWidget(QLabel("Start (HH:MM):"))
        self.quiet_start_in = QLineEdit("23:30")
        qrow.addWidget(self.quiet_start_in)
        qrow.addWidget(QLabel("End (HH:MM):"))
        self.quiet_end_in = QLineEdit("06:00")
        qrow.addWidget(self.quiet_end_in)
        lay.addLayout(qrow)

        self.guard_chk = QCheckBox("Enable Guardian Auto-Call Alerts (Laptop Health Monitor)")
        lay.addWidget(self.guard_chk)

        grow = QHBoxLayout()
        grow.addWidget(QLabel("Low Bat %:"))
        self.bat_spin = QSpinBox()
        self.bat_spin.setRange(5, 90)
        self.bat_spin.setValue(20)
        grow.addWidget(self.bat_spin)

        grow.addWidget(QLabel("High RAM %:"))
        self.ram_spin = QSpinBox()
        self.ram_spin.setRange(50, 99)
        self.ram_spin.setValue(88)
        grow.addWidget(self.ram_spin)

        grow.addWidget(QLabel("High CPU %:"))
        self.cpu_spin = QSpinBox()
        self.cpu_spin.setRange(50, 100)
        self.cpu_spin.setValue(92)
        grow.addWidget(self.cpu_spin)
        lay.addLayout(grow)

        self.net_chk = QCheckBox("Alert on Internet Disconnect/Reconnect")
        self.net_chk.setChecked(True)
        lay.addWidget(self.net_chk)
        self.study_focus_chk = QCheckBox('Autonomous Study Focus Mode (Screen + AI Calls)')
        lay.addWidget(self.study_focus_chk)
        self.webcam_vision_chk = QCheckBox('Enable Adaptive Webcam Vision (Phone / Sleep Detect)')
        self.webcam_vision_chk.setChecked(True)
        lay.addWidget(self.webcam_vision_chk)
        crow = QHBoxLayout()
        crow.addWidget(QLabel('Daily Autonomous Call Cap:'))
        self.cap_spin = QSpinBox()
        self.cap_spin.setRange(1, 25)
        self.cap_spin.setValue(18)
        crow.addWidget(self.cap_spin)
        lay.addLayout(crow)
        lay.addStretch()
        return w

    @staticmethod
    def _format_ampm_label(hhmm_24: str) -> str:
        try:
            parts = str(hhmm_24).strip().split(":")
            h = int(parts[0])
            m = int(parts[1])
            if 0 <= h <= 23 and 0 <= m <= 59:
                period = "PM" if h >= 12 else "AM"
                h12 = h % 12
                if h12 == 0:
                    h12 = 12
                return f"{h12:02d}:{m:02d} {period} ({h:02d}:{m:02d})"
        except Exception:
            pass
        return str(hhmm_24)

    @staticmethod
    def _parse_time_and_period(raw_str: str, default_period: str = 'AM') -> str | None:
        raw = " ".join(str(raw_str or "").strip().upper().split())
        if not raw:
            return None
        period = default_period if default_period in ("AM", "PM") else "AM"
        if raw.endswith("AM") or raw.endswith("PM"):
            period = "AM" if raw.endswith("AM") else "PM"
            raw = raw[:-2].strip()
        elif " AM" in raw or " PM" in raw:
            for p_tok in ("AM", "PM"):
                if f" {p_tok}" in raw:
                    period = p_tok
                    raw = raw.replace(f" {p_tok}", "").strip()
        if ":" in raw:
            p_parts = raw.split(":", 1)
            if not (p_parts[0].isdigit() and p_parts[1].isdigit()):
                return None
            hh = int(p_parts[0])
            mm = int(p_parts[1])
        else:
            if not raw.isdigit():
                return None
            hh = int(raw)
            mm = 0
        if not (0 <= mm <= 59):
            return None
        if ":" in raw and 12 < hh <= 23:
            return f"{hh:02d}:{mm:02d}"
        if not (1 <= hh <= 12):
            if hh == 0 and period == "AM":
                return f"00:{mm:02d}"
            return None
        if period == "AM":
            h24 = 0 if hh == 12 else hh
        else:
            h24 = hh if hh == 12 else hh + 12
        return f"{h24:02d}:{mm:02d}"

    def _refresh_schedule_list(self) -> None:
        self.sched_list.clear()
        for item in self._schedules:
            t = item.get("time", "07:00")
            m = item.get("mode", "call")
            d = item.get("days", "daily")
            msg = item.get("say", "")
            label = f"{t}  |  {m.upper()}  |  {d}" + (f"  |  {msg}" if msg else "")
            _disp_t = self._format_ampm_label(item.get("time", "07:00"))
            self.sched_list.addItem(f"[{item.get('days', 'daily')}] {_disp_t} [{item.get('mode', 'call')}] -> {item.get('message', '')}")

    def _add_schedule(self) -> None:
        raw_t = self.sched_time_in.text().strip()
        sel_period = self.sched_ampm_cb.currentText().strip() if hasattr(self, "sched_ampm_cb") else "AM"
        t = self._parse_time_and_period(raw_t, default_period=sel_period)
        if not t:
            self.status_lbl.setText("Error: Valid time daalo (e.g. 07:00 + AM ya PM, ya 19:00).")
            return
        days = self.sched_days_cb.currentText().strip() if hasattr(self, "sched_days_cb") else "daily"
        mode = self.sched_mode_cb.currentText().strip() if hasattr(self, "sched_mode_cb") else "call"
        msg = self.sched_msg_in.text().strip() if hasattr(self, "sched_msg_in") else ""
        if not msg:
            msg = "Scheduled call from Jarvis sir."
        self._schedules.append({
            "id": f"sched_{len(self._schedules) + 1}_{t.replace(':', '')}",
            "time": t,
            "days": days,
            "mode": mode,
            "message": msg,
        })
        self._refresh_schedule_list()
        self.status_lbl.setText(f"Added schedule: {self._format_ampm_label(t)}")

    def _remove_schedule(self) -> None:
        row = self.sched_list.currentRow()
        if 0 <= row < len(self._schedules):
            self._schedules.pop(row)
            self._refresh_schedule_list()

    def _append_log(self, text: str) -> None:
        self.log_box.moveCursor(QTextCursor.MoveOperation.End)
        self.log_box.insertPlainText(text)
        self.log_box.moveCursor(QTextCursor.MoveOperation.End)

    def _load_config(self) -> None:
        if not CONFIG_PATH.exists():
            return
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            self._raw_config = data if isinstance(data, dict) else {}
            if data.get("api_id"):
                self.api_id_in.setText(str(data["api_id"]))
            if data.get("api_hash"):
                self.api_hash_in.setText(str(data["api_hash"]))
            if data.get("target_phone"):
                self.phone_in.setText(str(data["target_phone"]))
            if data.get("caller_phone"):
                self.caller_phone_in.setText(str(data["caller_phone"]))
            idx = self.lang_box.findText(str(data.get("default_lang") or "hi"))
            if idx >= 0:
                self.lang_box.setCurrentIndex(idx)
            self.timeout_spin.setValue(int(data.get("call_timeout_s") or 60))

            # Dual Gemini AI settings
            if data.get("gemini_api_key_1"):
                self.gemini_key1_in.setText(str(data["gemini_api_key_1"]))
            if data.get("gemini_api_key_2"):
                self.gemini_key2_in.setText(str(data["gemini_api_key_2"]))
            self.auto_fallback_chk.setChecked(bool(data.get("auto_fallback", True)))
            eng = str(data.get("call_engine") or "gemini_dual")
            self.engine_box.setCurrentIndex(0 if eng == "gemini_dual" else 1)

            # Schedules
            scheds = data.get("schedules")
            self._schedules = scheds if isinstance(scheds, list) else []
            self._refresh_schedule_list()

            # Quiet Hours & Guardian
            quiet = data.get("quiet_hours") or {}
            self.quiet_chk.setChecked(bool(quiet.get("enabled", True)))
            self.quiet_start_in.setText(str(quiet.get("start") or "23:30"))
            self.quiet_end_in.setText(str(quiet.get("end") or "06:00"))

            guard = data.get("guardian") or {}
            self.guard_chk.setChecked(bool(guard.get("enabled", False)))
            self.bat_spin.setValue(int(guard.get("low_battery_pct") or 20))
            self.ram_spin.setValue(int(guard.get("high_ram_pct") or 88))
            self.cpu_spin.setValue(int(guard.get("high_cpu_pct") or 92))
            self.net_chk.setChecked(bool(guard.get("internet_alert", True)))
            self.study_focus_chk.setChecked(bool(data.get('study_focus_active', False)))
            self.webcam_vision_chk.setChecked(bool(data.get('autonomous_webcam_vision', True)))
            if hasattr(self, 'enable_gemini_chk'):
                self.enable_gemini_chk.setChecked(bool(data.get('enable_gemini_engine', True)))
            if hasattr(self, 'enable_groq_chk'):
                self.enable_groq_chk.setChecked(bool(data.get('enable_groq_engine', True)))
            if hasattr(self, 'smart_barge_chk'):
                self.smart_barge_chk.setChecked(bool(data.get('enable_smart_barge_in', True)))
            if hasattr(self, 'voice_lock_chk'):
                self.voice_lock_chk.setChecked(bool(data.get('enable_voice_lock', True)))
            if hasattr(self, 'primary_engine_cb'):
                self.primary_engine_cb.setCurrentText(str(data.get('primary_voice_engine') or 'auto'))
            if hasattr(self, 'groq_key_in'):
                self.groq_key_in.setText(str(data.get('groq_api_key') or ''))
            self.cap_spin.setValue(int(data.get('autonomous_daily_cap') or 18))
        except Exception as exc:
            self.status_lbl.setText(f"Config read warning: {exc}")

    def _refresh_hw_banner(self) -> dict:
        try:
            from core.hardware_profiler import get_hardware_profile
            pr = get_hardware_profile().to_dict()
            self.hw_lbl.setText(f"AUTO-TIER: {pr['tier']}  |  {pr['os_name'].upper()}  |  {pr['ram_total_gb']} GB RAM  |  GPU: {pr['gpu_name']}")
            return pr
        except Exception:
            self.hw_lbl.setText("AUTO-TIER: LITE (Default Safe Mode)")
            return {"tier": "LITE"}

    def _save_config(self, auto_launch: bool = False) -> bool:
        api_id_raw = self.api_id_in.text().strip()
        api_hash = self.api_hash_in.text().strip()
        phone = self.phone_in.text().strip()
        caller_phone = self.caller_phone_in.text().strip()

        if not api_id_raw.isdigit() or int(api_id_raw) <= 0:
            self.status_lbl.setText("Error: API ID must be a positive number.")
            return False
        if len(api_hash) < 10:
            self.status_lbl.setText("Error: Enter a valid API Hash.")
            return False
        if not phone.startswith("+") or len(phone) < 10:
            self.status_lbl.setText("Error: Main Phone must include country code (e.g. +91...).")
            return False
        if caller_phone and (not caller_phone.startswith("+") or len(caller_phone) < 10):
            self.status_lbl.setText("Error: Jarvis Caller Phone must include country code (e.g. +91...).")
            return False

        payload = dict(self._raw_config)
        payload.update({
            "api_id": int(api_id_raw),
            "api_hash": api_hash,
            "target_phone": phone,
            "caller_phone": caller_phone,
            "default_lang": self.lang_box.currentText(),
            "call_timeout_s": self.timeout_spin.value(),
            "call_engine": "gemini_dual" if self.engine_box.currentIndex() == 0 else "classic",
            "gemini_api_key_1": self.gemini_key1_in.text().strip(),
            "gemini_api_key_2": self.gemini_key2_in.text().strip(),
            "auto_fallback": self.auto_fallback_chk.isChecked(),
            'study_focus_active': self.study_focus_chk.isChecked(),
            'autonomous_webcam_vision': self.webcam_vision_chk.isChecked(),
            'enable_gemini_engine': self.enable_gemini_chk.isChecked() if hasattr(self, 'enable_gemini_chk') else True,
            'enable_groq_engine': self.enable_groq_chk.isChecked() if hasattr(self, 'enable_groq_chk') else True,
            'enable_smart_barge_in': self.smart_barge_chk.isChecked() if hasattr(self, 'smart_barge_chk') else True,
            'enable_voice_lock': self.voice_lock_chk.isChecked() if hasattr(self, 'voice_lock_chk') else True,
            'primary_voice_engine': self.primary_engine_cb.currentText() if hasattr(self, 'primary_engine_cb') else 'auto',
            'groq_api_key': self.groq_key_in.text().strip() if hasattr(self, 'groq_key_in') else '',
            'autonomous_daily_cap': self.cap_spin.value(),
            "schedules": self._schedules,
            "quiet_hours": {
                "enabled": self.quiet_chk.isChecked(),
                "start": self.quiet_start_in.text().strip() or "23:30",
                "end": self.quiet_end_in.text().strip() or "06:00",
            },
            "guardian": {
                "enabled": self.guard_chk.isChecked(),
                "low_battery_pct": self.bat_spin.value(),
                "high_ram_pct": self.ram_spin.value(),
                "high_cpu_pct": self.cpu_spin.value(),
                "internet_alert": self.net_chk.isChecked(),
                "cooldown_min": int((self._raw_config.get("guardian") or {}).get("cooldown_min") or 30),
                "call_mode": str((self._raw_config.get("guardian") or {}).get("call_mode") or "call"),
            },
        })

        hw = self._refresh_hw_banner()
        payload["hardware_profile"] = hw
        payload["hardware_tier"] = hw.get("tier", "LITE")
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp, CONFIG_PATH)
        self._raw_config = payload
        self.status_lbl.setText(f"Saved ({hw.get('tier', 'LITE')} Tier). Auto-starting services...")
        if auto_launch:
            self._start_bridge("standby", skip_save=True)
        return True

    def _start_bridge(self, mode: str, skip_save: bool = False) -> None:
        if not skip_save and not self._save_config():
            return
        if not BRIDGE_SCRIPT.exists():
            self.status_lbl.setText("Error: jarvis_call_bridge.py not found.")
            return

        self._stop_bridge()
        self.log_box.clear()
        self.otp_frame.hide()
        self._auto_phone_sent = False

        args = [str(BRIDGE_SCRIPT)]
        if mode == "call":
            args.append("--call")
        elif mode == "news":
            args.append("--news")

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        k1 = self.gemini_key1_in.text().strip()
        k2 = self.gemini_key2_in.text().strip()
        if k1:
            env.insert("GEMINI_API_KEY", k1)
            env.insert("GEMINI_API_KEY_1", k1)
        if k2:
            env.insert("GEMINI_API_KEY_2", k2)
        env.insert("JARVIS_CALL_ENGINE", "gemini_dual" if self.engine_box.currentIndex() == 0 else "classic")
        proc.setProcessEnvironment(env)
        proc.setWorkingDirectory(str(ROOT_DIR))
        proc.readyReadStandardOutput.connect(self._on_process_output)
        proc.finished.connect(self._on_process_finished)
        proc.errorOccurred.connect(self._on_process_error)

        py_exe = _find_bridge_python()
        self._append_log(f"[UI] Starting: {py_exe} {' '.join(args)}\n")
        self._proc = proc
        proc.start(py_exe, args)
        self.status_lbl.setText(f"Running Telegram Bridge ({mode} mode)...")

    def _on_process_output(self) -> None:
        if self._proc is None:
            return
        raw = bytes(self._proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        if not raw:
            return
        self._append_log(raw)
        low = raw.lower()

        if "enter your phone" in low and not self._auto_phone_sent:
            caller = self.caller_phone_in.text().strip()
            if caller:
                self._auto_phone_sent = True
                self._append_log(f"[UI] Auto-sending Jarvis Caller Number: {caller}\n")
                self._proc.write((caller + "\n").encode("utf-8"))
            else:
                self.otp_lbl.setText("Jarvis Caller Number daalo (+91...):")
                self.otp_in.setPlaceholderText("+919876500000")
                self.otp_frame.show()
                self.otp_in.setFocus()

        if "enter the code" in low or "code you received" in low:
            self.otp_lbl.setText("Telegram Login OTP (Telegram app mein aaya code daalo):")
            self.otp_in.setPlaceholderText("5-digit OTP code yahan likho aur Enter dabao")
            self.otp_frame.show()
            self.otp_in.setFocus()
            self.status_lbl.setText("Waiting for Telegram OTP...")

    def _on_process_finished(self, exit_code: int, _exit_status) -> None:
        self._append_log(f"\n[UI] Bridge stopped (exit code {exit_code}).\n")
        self.status_lbl.setText(f"Bridge stopped (code {exit_code}).")
        self.otp_frame.hide()

    def _on_process_error(self, err) -> None:
        self._append_log(f"\n[UI] Process error: {err}\n")
        self.status_lbl.setText(f"Launch error: {err}")

    def _send_otp(self) -> None:
        text = self.otp_in.text().strip()
        if not text:
            return
        if self._proc is None or self._proc.state() == QProcess.ProcessState.NotRunning:
            self._append_log("[UI] Bridge abhi chal nahi raha hai.\n")
            return
        self.otp_in.clear()
        self._append_log("[UI] Submitted login input.\n")
        self._proc.write((text + "\n").encode("utf-8"))
        self.otp_frame.hide()

    def _stop_bridge(self) -> None:
        if self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.terminate()
            if not self._proc.waitForFinished(1500):
                self._proc.kill()
                self._proc.waitForFinished(1000)
            self._proc = None
            self.status_lbl.setText("Bridge stopped.")
        self.otp_frame.hide()

    def closeEvent(self, event) -> None:
        self._stop_bridge()
        super().closeEvent(event)

    def _wrap_scroll(self, widget):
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
        return sc

