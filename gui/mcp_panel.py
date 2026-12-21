"""
gui/mcp_panel.py — Interactive MCP Servers Hub Overlay for JARVIS.

Manage all Model Context Protocol (MCP) servers directly inside JARVIS's GUI
with ZERO manual JSON editing:
  - Toggle any server ON / OFF (instant atomic save to config/mcp_servers.json).
  - Edit API keys / tokens / cookies (Instagram, Telegram, Discord, GitHub, etc.)
    with Show/Hide masking and instant Save.
  - Edit Command/Args or HTTP URL inline per server.
  - Test & Connect / Disconnect asynchronously in a background thread (UI never
    freezes) and view live discovered tools right inside each card.
  - Add custom stdio (`npx`/`uvx`/`python`) or Streamable HTTP MCP servers
    straight from the GUI, or delete custom servers.
"""
from __future__ import annotations

import os
import shlex
import threading
from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core import mcp_host
from gui.style import hud_font, px_font, scroll_css
from gui.theme import C

_BUILTIN_NAMES = {
    "instagram",
    "instagram_business",
    "telegram",
    "discord",
    "playwright",
    "github",
    "filesystem",
    "memory_graph",
    "context7",
    "sequential_thinking",
}


def _pill_style(fg: str, bg: str, border: str) -> str:
    return (
        f"QLabel {{ color: {fg}; background: {bg}; border: 1px solid {border}; "
        f"padding: 2px 7px; font-weight: 700; letter-spacing: 0.8px; }}"
    )


def _btn_style(fg: str, border: str, bg: str = "rgba(8, 16, 36, 210)", hover_bg: str = "rgba(34, 200, 255, 36)") -> str:
    return f"""
        QPushButton {{
            color: {fg};
            background: {bg};
            border: 1px solid {border};
            padding: 4px 10px;
            font-weight: 700;
            letter-spacing: 0.7px;
        }}
        QPushButton:hover {{
            background: {hover_bg};
            border-color: {C.PRI};
        }}
        QPushButton:disabled {{
            color: {C.TEXT_DIM};
            border-color: {C.BORDER};
        }}
    """


def _input_style() -> str:
    return f"""
        QLineEdit, QComboBox, QTextEdit {{
            color: {C.WHITE};
            background: rgba(4, 10, 24, 235);
            border: 1px solid {C.BORDER_A};
            padding: 4px 8px;
            selection-background-color: {C.PRI_GHO};
        }}
        QLineEdit:focus, QComboBox:focus, QTextEdit:focus {{
            border-color: {C.PRI};
        }}
        QComboBox QAbstractItemView {{
            color: {C.WHITE};
            background: {C.PANEL};
            border: 1px solid {C.BORDER_B};
            selection-background-color: {C.PRI_GHO};
        }}
    """


class _MCPServerCard(QFrame):
    """Single interactive MCP server card inside the MCP Servers Hub."""

    connect_finished = pyqtSignal(str, bool, str, list)
    request_refresh = pyqtSignal()

    def __init__(self, spec: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.spec = dict(spec)
        self.name = str(spec["name"])
        self._env_inputs: dict[str, QLineEdit] = {}
        self._show_secrets = False
        self._adv_visible = False

        self.setObjectName("MCPServerCard")
        self.setStyleSheet(f"""
            QFrame#MCPServerCard {{
                background: rgba(8, 14, 34, 228);
                border: 1px solid {C.BORDER_A};
            }}
            QFrame#MCPServerCard:hover {{
                border-color: {C.BORDER_B};
            }}
        """)

        self.connect_finished.connect(self._on_connect_finished)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(7)

        # ── Row 1: Title, Category, Status Badge, Toggle, Actions ────────────
        top = QHBoxLayout()
        top.setSpacing(6)

        title = QLabel(self.name.upper().replace("_", " "))
        title.setFont(px_font(12, QFont.Weight.Bold, spacing=1.2))
        title.setStyleSheet(f"color: {C.WHITE}; background: transparent;")
        top.addWidget(title)

        cat = QLabel(str(spec.get("category", "general")).upper())
        cat.setFont(hud_font(8, QFont.Weight.Bold))
        cat.setStyleSheet(_pill_style(C.TEXT_MED, "rgba(20, 44, 88, 140)", C.BORDER))
        top.addWidget(cat)

        self._status_lbl = QLabel()
        self._status_lbl.setFont(hud_font(8, QFont.Weight.Bold))
        top.addWidget(self._status_lbl)

        top.addStretch(1)

        self._toggle_btn = QPushButton()
        self._toggle_btn.setFixedHeight(26)
        self._toggle_btn.setFont(hud_font(8, QFont.Weight.Bold))
        self._toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle_btn.clicked.connect(self._on_toggle)
        top.addWidget(self._toggle_btn)

        self._conn_btn = QPushButton("CONNECT")
        self._conn_btn.setFixedHeight(26)
        self._conn_btn.setFont(hud_font(8, QFont.Weight.Bold))
        self._conn_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._conn_btn.setStyleSheet(_btn_style(C.PRI, C.PRI_DIM))
        self._conn_btn.clicked.connect(self._on_connect_click)
        top.addWidget(self._conn_btn)

        self._edit_btn = QPushButton("CONFIG")
        self._edit_btn.setFixedHeight(26)
        self._edit_btn.setFont(hud_font(8, QFont.Weight.Bold))
        self._edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._edit_btn.setStyleSheet(_btn_style(C.TEXT_MED, C.BORDER_A))
        self._edit_btn.clicked.connect(self._toggle_adv)
        top.addWidget(self._edit_btn)

        if self.name not in _BUILTIN_NAMES:
            del_btn = QPushButton("DEL")
            del_btn.setFixedHeight(26)
            del_btn.setFont(hud_font(8, QFont.Weight.Bold))
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.setStyleSheet(_btn_style(C.RED, C.RED, hover_bg="rgba(244, 63, 94, 40)"))
            del_btn.clicked.connect(self._on_delete)
            top.addWidget(del_btn)

        root.addLayout(top)

        # ── Row 2: Description ───────────────────────────────────────────────
        desc = QLabel(str(spec.get("description") or ""))
        desc.setWordWrap(True)
        desc.setFont(px_font(10))
        desc.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
        root.addWidget(desc)

        # ── Row 3: Credentials / Env Variables (Direct GUI Editing!) ─────────
        env_map: dict[str, str] = dict(spec.get("env") or {})
        if env_map:
            env_box = QFrame()
            env_box.setStyleSheet(
                f"QFrame {{ background: rgba(4, 9, 22, 180); border: 1px solid {C.BORDER}; }}"
            )
            eg = QGridLayout(env_box)
            eg.setContentsMargins(8, 7, 8, 7)
            eg.setHorizontalSpacing(8)
            eg.setVerticalSpacing(5)

            for row_idx, (k, v) in enumerate(env_map.items()):
                klbl = QLabel(k)
                klbl.setFont(hud_font(8, QFont.Weight.Bold))
                klbl.setStyleSheet(f"color: {C.ACC}; background: transparent; border: none;")
                eg.addWidget(klbl, row_idx, 0)

                inp = QLineEdit()
                inp.setText(str(v or ""))
                inp.setPlaceholderText(
                    f"Using system env ({k})" if (not v and os.environ.get(k)) else f"Enter {k}..."
                )
                inp.setEchoMode(QLineEdit.EchoMode.Password)
                inp.setFont(px_font(10))
                inp.setStyleSheet(_input_style())
                self._env_inputs[k] = inp
                eg.addWidget(inp, row_idx, 1)

            act_row = QHBoxLayout()
            act_row.setSpacing(6)
            self._eye_btn = QPushButton("SHOW KEYS")
            self._eye_btn.setFixedHeight(24)
            self._eye_btn.setFont(hud_font(8, QFont.Weight.Bold))
            self._eye_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._eye_btn.setStyleSheet(_btn_style(C.TEXT_MED, C.BORDER))
            self._eye_btn.clicked.connect(self._toggle_secret_vis)
            act_row.addWidget(self._eye_btn)

            save_env_btn = QPushButton("SAVE KEYS")
            save_env_btn.setFixedHeight(24)
            save_env_btn.setFont(hud_font(8, QFont.Weight.Bold))
            save_env_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            save_env_btn.setStyleSheet(_btn_style(C.GREEN, C.GREEN_D))
            save_env_btn.clicked.connect(self._on_save_config)
            act_row.addWidget(save_env_btn)
            act_row.addStretch(1)

            eg.addLayout(act_row, len(env_map), 0, 1, 2)
            root.addWidget(env_box)

        # ── Row 4: Expandable Command / Args / URL Config Editor ─────────────
        self._adv_box = QFrame()
        self._adv_box.setVisible(False)
        self._adv_box.setStyleSheet(
            f"QFrame {{ background: rgba(5, 11, 26, 200); border: 1px solid {C.BORDER}; }}"
        )
        ag = QGridLayout(self._adv_box)
        ag.setContentsMargins(8, 7, 8, 7)
        ag.setSpacing(6)

        transport = str(spec.get("transport") or "stdio")
        if transport == "http":
            ulbl = QLabel("HTTP URL")
            ulbl.setFont(hud_font(8, QFont.Weight.Bold))
            ulbl.setStyleSheet(f"color: {C.TEXT_MED}; border: none;")
            self._url_inp = QLineEdit(str(spec.get("url") or ""))
            self._url_inp.setFont(px_font(10))
            self._url_inp.setStyleSheet(_input_style())
            ag.addWidget(ulbl, 0, 0)
            ag.addWidget(self._url_inp, 0, 1)
            self._cmd_inp = None
            self._args_inp = None
        else:
            clbl = QLabel("COMMAND")
            clbl.setFont(hud_font(8, QFont.Weight.Bold))
            clbl.setStyleSheet(f"color: {C.TEXT_MED}; border: none;")
            self._cmd_inp = QLineEdit(str(spec.get("command") or "npx"))
            self._cmd_inp.setFont(px_font(10))
            self._cmd_inp.setStyleSheet(_input_style())
            ag.addWidget(clbl, 0, 0)
            ag.addWidget(self._cmd_inp, 0, 1)

            albl = QLabel("ARGS")
            albl.setFont(hud_font(8, QFont.Weight.Bold))
            albl.setStyleSheet(f"color: {C.TEXT_MED}; border: none;")
            self._args_inp = QLineEdit(" ".join(str(a) for a in (spec.get("args") or [])))
            self._args_inp.setFont(px_font(10))
            self._args_inp.setStyleSheet(_input_style())
            ag.addWidget(albl, 1, 0)
            ag.addWidget(self._args_inp, 1, 1)
            self._url_inp = None

        save_adv = QPushButton("SAVE CONFIG")
        save_adv.setFixedHeight(24)
        save_adv.setFont(hud_font(8, QFont.Weight.Bold))
        save_adv.setCursor(Qt.CursorShape.PointingHandCursor)
        save_adv.setStyleSheet(_btn_style(C.PRI, C.PRI_DIM))
        save_adv.clicked.connect(self._on_save_config)
        ag.addWidget(save_adv, 2, 1, Qt.AlignmentFlag.AlignRight)
        root.addWidget(self._adv_box)

        # ── Row 5: Live Feedback / Discovered Tools Line ─────────────────────
        self._msg_lbl = QLabel("")
        self._msg_lbl.setWordWrap(True)
        self._msg_lbl.setFont(px_font(9))
        self._msg_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        self._msg_lbl.setVisible(False)
        root.addWidget(self._msg_lbl)

        self._refresh_badges()
        if spec.get("connected") and spec.get("tool_names"):
            self._show_msg(
                f"Tools ({spec.get('tools_count', 0)}): " + ", ".join(spec["tool_names"][:14]),
                C.GREEN,
            )

    def _show_msg(self, text: str, color: str) -> None:
        self._msg_lbl.setText(text)
        self._msg_lbl.setStyleSheet(f"color: {color}; background: transparent;")
        self._msg_lbl.setVisible(bool(text))

    def _refresh_badges(self) -> None:
        enabled = bool(self.spec.get("enabled"))
        connected = bool(self.spec.get("connected"))
        missing = list(self.spec.get("missing_env") or [])

        if enabled:
            self._toggle_btn.setText("ENABLED")
            self._toggle_btn.setStyleSheet(_btn_style(C.GREEN, C.GREEN_D, bg="rgba(16, 185, 129, 32)"))
        else:
            self._toggle_btn.setText("OFF")
            self._toggle_btn.setStyleSheet(_btn_style(C.TEXT_DIM, C.BORDER, bg="rgba(15, 23, 42, 160)"))

        if connected:
            cnt = int(self.spec.get("tools_count") or 0)
            self._status_lbl.setText(f"CONNECTED · {cnt} TOOLS")
            self._status_lbl.setStyleSheet(_pill_style(C.GREEN, "rgba(16, 185, 129, 32)", C.GREEN_D))
            self._conn_btn.setText("DISCONNECT")
            self._conn_btn.setStyleSheet(_btn_style(C.AMB, C.AMB))
        elif missing:
            self._status_lbl.setText(f"NEEDS KEY ({len(missing)})")
            self._status_lbl.setStyleSheet(_pill_style(C.AMB, "rgba(244, 114, 182, 26)", C.AMB))
            self._conn_btn.setText("CONNECT")
            self._conn_btn.setStyleSheet(_btn_style(C.PRI, C.PRI_DIM))
        elif enabled:
            self._status_lbl.setText("READY")
            self._status_lbl.setStyleSheet(_pill_style(C.PRI, "rgba(34, 200, 255, 24)", C.PRI_DIM))
            self._conn_btn.setText("CONNECT")
            self._conn_btn.setStyleSheet(_btn_style(C.PRI, C.PRI_DIM))
        else:
            self._status_lbl.setText("DISABLED")
            self._status_lbl.setStyleSheet(_pill_style(C.TEXT_DIM, "rgba(15, 23, 42, 140)", C.BORDER))
            self._conn_btn.setText("CONNECT")
            self._conn_btn.setStyleSheet(_btn_style(C.PRI, C.PRI_DIM))

    def _toggle_secret_vis(self) -> None:
        self._show_secrets = not self._show_secrets
        mode = QLineEdit.EchoMode.Normal if self._show_secrets else QLineEdit.EchoMode.Password
        for inp in self._env_inputs.values():
            inp.setEchoMode(mode)
        self._eye_btn.setText("HIDE KEYS" if self._show_secrets else "SHOW KEYS")

    def _toggle_adv(self) -> None:
        self._adv_visible = not self._adv_visible
        self._adv_box.setVisible(self._adv_visible)

    def _collect_env(self) -> dict[str, str] | None:
        if not self._env_inputs:
            return None
        return {k: inp.text().strip() for k, inp in self._env_inputs.items()}

    def _on_save_config(self) -> None:
        try:
            env = self._collect_env()
            cmd = self._cmd_inp.text().strip() if self._cmd_inp is not None else None
            args = None
            if self._args_inp is not None:
                raw_a = self._args_inp.text().strip()
                try:
                    args = shlex.split(raw_a) if raw_a else []
                except ValueError:
                    args = raw_a.split()
            url = self._url_inp.text().strip() if self._url_inp is not None else None

            # Auto-enable social server once user fills all required keys!
            auto_en = None
            if env is not None and all(v for v in env.values()):
                auto_en = True
                self.spec["enabled"] = True

            mcp_host.get().update_server(
                self.name,
                enabled=auto_en,
                env=env,
                command=cmd,
                args=args,
                url=url,
            )
            if env is not None:
                self.spec["env"] = env
                self.spec["missing_env"] = [k for k, v in env.items() if not v and not os.environ.get(k)]
            self.spec["connected"] = False
            self._refresh_badges()
            self._show_msg("Saved to config/mcp_servers.json!", C.GREEN)
        except Exception as e:
            self._show_msg(f"Save error: {e}", C.RED)

    def _on_toggle(self) -> None:
        new_en = not bool(self.spec.get("enabled"))
        try:
            mcp_host.get().update_server(self.name, enabled=new_en)
            self.spec["enabled"] = new_en
            if not new_en:
                self.spec["connected"] = False
            self._refresh_badges()
            self._show_msg("Enabled." if new_en else "Disabled & saved.", C.PRI if new_en else C.TEXT_DIM)
        except Exception as e:
            self._show_msg(f"Toggle error: {e}", C.RED)

    def _on_connect_click(self) -> None:
        if self.spec.get("connected"):
            mcp_host.get().disconnect(self.name)
            self.spec["connected"] = False
            self.spec["tools_count"] = 0
            self._refresh_badges()
            self._show_msg("Disconnected.", C.TEXT_MED)
            return

        # Save any unsaved typed keys first so user can just paste key -> click CONNECT!
        if self._env_inputs:
            self._on_save_config()

        self._conn_btn.setEnabled(False)
        self._conn_btn.setText("CONNECTING...")
        self._show_msg("Starting MCP server & handshaking...", C.PRI)

        def _worker() -> None:
            try:
                info = mcp_host.get().connect(self.name, timeout=25.0)
                tools = [str(t.get("name", "")) for t in (info.get("tools") or [])]
                self.connect_finished.emit(self.name, True, f"Connected! {len(tools)} tools ready.", tools)
            except Exception as exc:
                self.connect_finished.emit(self.name, False, str(exc), [])

        threading.Thread(target=_worker, name=f"mcp-gui-conn-{self.name}", daemon=True).start()

    def _on_connect_finished(self, _name: str, ok: bool, msg: str, tools: list) -> None:
        self._conn_btn.setEnabled(True)
        if ok:
            self.spec["connected"] = True
            self.spec["enabled"] = True
            self.spec["tools_count"] = len(tools)
            self.spec["tool_names"] = tools
            try:
                mcp_host.get().update_server(self.name, enabled=True)
            except Exception:
                pass
            self._refresh_badges()
            preview = ", ".join(tools[:14]) + ("..." if len(tools) > 14 else "")
            self._show_msg(f"Connected ({len(tools)} tools): {preview}" if preview else msg, C.GREEN)
        else:
            self.spec["connected"] = False
            self._refresh_badges()
            self._show_msg(f"Error: {msg}", C.RED)

    def _on_delete(self) -> None:
        if mcp_host.get().delete_server(self.name):
            self.request_refresh.emit()


class MCPServersOverlay(QWidget):
    """Floating futuristic overlay to manage all MCP servers straight from JARVIS's GUI."""

    _OW = 740
    _OH = 580

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            MCPServersOverlay {{
                background: rgba(3, 6, 18, 248);
                border: 1px solid {C.BORDER_B};
            }}
        """)

        self._active_cat = "all"
        self._cards: list[_MCPServerCard] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # ── Header Bar ───────────────────────────────────────────────────────
        hdr = QHBoxLayout()
        hdr.setSpacing(8)

        title = QLabel("MCP SERVERS HUB")
        title.setFont(px_font(15, QFont.Weight.Bold, spacing=2.4))
        title.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        hdr.addWidget(title)

        self._summary_lbl = QLabel("")
        self._summary_lbl.setFont(hud_font(8, QFont.Weight.Bold))
        self._summary_lbl.setStyleSheet(_pill_style(C.TEXT_MED, "rgba(15, 28, 56, 170)", C.BORDER))
        hdr.addWidget(self._summary_lbl)

        node_ok, _ = mcp_host.get().node_available()
        node_lbl = QLabel("NODE.JS / NPX: OK" if node_ok else "NODE.JS MISSING")
        node_lbl.setFont(hud_font(8, QFont.Weight.Bold))
        node_lbl.setStyleSheet(
            _pill_style(C.GREEN, "rgba(16, 185, 129, 28)", C.GREEN_D)
            if node_ok
            else _pill_style(C.RED, "rgba(244, 63, 94, 28)", C.RED)
        )
        hdr.addWidget(node_lbl)

        hdr.addStretch(1)

        self._add_toggle_btn = QPushButton("+ ADD SERVER")
        self._add_toggle_btn.setFixedHeight(28)
        self._add_toggle_btn.setFont(hud_font(8, QFont.Weight.Bold))
        self._add_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_toggle_btn.setStyleSheet(_btn_style(C.ACC, C.ACC2))
        self._add_toggle_btn.clicked.connect(self._toggle_add_form)
        hdr.addWidget(self._add_toggle_btn)

        ref_btn = QPushButton("REFRESH")
        ref_btn.setFixedHeight(28)
        ref_btn.setFont(hud_font(8, QFont.Weight.Bold))
        ref_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ref_btn.setStyleSheet(_btn_style(C.TEXT_MED, C.BORDER_A))
        ref_btn.clicked.connect(self.rebuild_list)
        hdr.addWidget(ref_btn)

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(28, 28)
        close_btn.setFont(px_font(12, QFont.Weight.Bold))
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(_btn_style(C.WHITE, C.BORDER_B, hover_bg="rgba(244, 63, 94, 55)"))
        close_btn.clicked.connect(self._do_close)
        hdr.addWidget(close_btn)

        root.addLayout(hdr)

        # ── Filter Row ───────────────────────────────────────────────────────
        flt = QHBoxLayout()
        flt.setSpacing(6)
        self._filter_btns: dict[str, QPushButton] = {}
        for key, label in (
            ("all", "ALL"),
            ("social", "SOCIAL (IG/TG/DC)"),
            ("browser", "BROWSER"),
            ("dev", "DEV & DOCS"),
            ("local", "LOCAL / CUSTOM"),
        ):
            b = QPushButton(label)
            b.setFixedHeight(25)
            b.setFont(hud_font(8, QFont.Weight.Bold))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            self._filter_btns[key] = b
            flt.addWidget(b)
        flt.addStretch(1)
        root.addLayout(flt)

        # ── Add Custom MCP Server Form (Collapsible) ─────────────────────────
        self._add_box = QFrame()
        self._add_box.setVisible(False)
        self._add_box.setStyleSheet(
            f"QFrame {{ background: rgba(11, 18, 44, 240); border: 1px solid {C.ACC2}; }}"
        )
        ag = QGridLayout(self._add_box)
        ag.setContentsMargins(12, 10, 12, 10)
        ag.setSpacing(7)

        def _flbl(text: str) -> QLabel:
            l = QLabel(text)
            l.setFont(hud_font(8, QFont.Weight.Bold))
            l.setStyleSheet(f"color: {C.ACC}; border: none;")
            return l

        self._new_name = QLineEdit()
        self._new_name.setPlaceholderText("e.g. notion, spotify, my_server")
        self._new_name.setStyleSheet(_input_style())

        self._new_transport = QComboBox()
        self._new_transport.addItems(["stdio", "http"])
        self._new_transport.setStyleSheet(_input_style())

        self._new_cmd = QLineEdit("npx")
        self._new_cmd.setPlaceholderText("Command (npx / uvx / python) OR https://... for http")
        self._new_cmd.setStyleSheet(_input_style())

        self._new_args = QLineEdit()
        self._new_args.setPlaceholderText("Args e.g. -y @modelcontextprotocol/server-everything")
        self._new_args.setStyleSheet(_input_style())

        self._new_desc = QLineEdit()
        self._new_desc.setPlaceholderText("Short description")
        self._new_desc.setStyleSheet(_input_style())

        self._new_env = QTextEdit()
        self._new_env.setFixedHeight(48)
        self._new_env.setPlaceholderText("Optional Env vars (one per line): API_KEY=your_value")
        self._new_env.setStyleSheet(_input_style())

        ag.addWidget(_flbl("SERVER NAME"), 0, 0)
        ag.addWidget(self._new_name, 0, 1)
        ag.addWidget(_flbl("TRANSPORT"), 0, 2)
        ag.addWidget(self._new_transport, 0, 3)

        ag.addWidget(_flbl("CMD / URL"), 1, 0)
        ag.addWidget(self._new_cmd, 1, 1)
        ag.addWidget(_flbl("ARGS"), 1, 2)
        ag.addWidget(self._new_args, 1, 3)

        ag.addWidget(_flbl("DESCRIPTION"), 2, 0)
        ag.addWidget(self._new_desc, 2, 1, 1, 3)

        ag.addWidget(_flbl("ENV VARS"), 3, 0)
        ag.addWidget(self._new_env, 3, 1, 1, 3)

        self._add_err = QLabel("")
        self._add_err.setFont(px_font(9))
        self._add_err.setStyleSheet(f"color: {C.RED}; border: none;")
        ag.addWidget(self._add_err, 4, 0, 1, 3)

        save_new_btn = QPushButton("SAVE NEW SERVER")
        save_new_btn.setFixedHeight(28)
        save_new_btn.setFont(hud_font(8, QFont.Weight.Bold))
        save_new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_new_btn.setStyleSheet(_btn_style(C.GREEN, C.GREEN_D))
        save_new_btn.clicked.connect(self._on_add_server)
        ag.addWidget(save_new_btn, 4, 3, Qt.AlignmentFlag.AlignRight)

        root.addWidget(self._add_box)

        # ── Scrollable Server Cards List ─────────────────────────────────────
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setStyleSheet(
            f"QScrollArea {{ background: transparent; border: none; }} {scroll_css()}"
        )
        self._list_host = QWidget()
        self._list_host.setStyleSheet("background: transparent;")
        self._list_lay = QVBoxLayout(self._list_host)
        self._list_lay.setContentsMargins(0, 0, 6, 0)
        self._list_lay.setSpacing(8)
        self._scroll.setWidget(self._list_host)
        root.addWidget(self._scroll, stretch=1)

        # ── Footer Hint ──────────────────────────────────────────────────────
        foot = QLabel(
            "All changes save directly to config/mcp_servers.json · Outbound social sends "
            "(Instagram / Telegram / Discord) remain protected by JARVIS's confirmation guardrail."
        )
        foot.setWordWrap(True)
        foot.setFont(px_font(9))
        foot.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        root.addWidget(foot)

        self._update_filter_styles()
        self.rebuild_list()

    def sizeHint(self):
        from PyQt6.QtCore import QSize
        return QSize(self._OW, self._OH)

    def _do_close(self) -> None:
        self.hide()
        self.deleteLater()

    def _toggle_add_form(self) -> None:
        vis = not self._add_box.isVisible()
        self._add_box.setVisible(vis)
        self._add_toggle_btn.setText("CANCEL ADD" if vis else "+ ADD SERVER")

    def _set_filter(self, key: str) -> None:
        self._active_cat = key
        self._update_filter_styles()
        self.rebuild_list()

    def _update_filter_styles(self) -> None:
        for k, b in self._filter_btns.items():
            if k == self._active_cat:
                b.setStyleSheet(_btn_style(C.WHITE, C.PRI, bg="rgba(34, 200, 255, 45)"))
            else:
                b.setStyleSheet(_btn_style(C.TEXT_DIM, C.BORDER))

    def _matches_filter(self, s: dict[str, Any]) -> bool:
        if self._active_cat == "all":
            return True
        c = str(s.get("category") or "").lower()
        if self._active_cat == "social":
            return c == "social"
        if self._active_cat == "browser":
            return c == "browser"
        if self._active_cat == "dev":
            return c in ("dev", "reasoning")
        if self._active_cat == "local":
            return c in ("local", "memory", "custom", "general")
        return True

    def rebuild_list(self) -> None:
        while self._list_lay.count():
            item = self._list_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._cards.clear()

        servers = mcp_host.get().list_servers()
        enabled_n = sum(1 for s in servers if s.get("enabled"))
        conn_n = sum(1 for s in servers if s.get("connected"))
        self._summary_lbl.setText(f"{len(servers)} SERVERS · {enabled_n} ON · {conn_n} LIVE")

        shown = 0
        for s in servers:
            if not self._matches_filter(s):
                continue
            card = _MCPServerCard(s, parent=self._list_host)
            card.request_refresh.connect(self.rebuild_list)
            self._list_lay.addWidget(card)
            self._cards.append(card)
            shown += 1

        if shown == 0:
            empty = QLabel("No MCP servers in this category yet. Click '+ ADD SERVER' above to add one.")
            empty.setFont(px_font(11))
            empty.setStyleSheet(f"color: {C.TEXT_DIM}; padding: 18px;")
            self._list_lay.addWidget(empty)

        self._list_lay.addStretch(1)

    def _on_add_server(self) -> None:
        name = self._new_name.text().strip()
        transport = self._new_transport.currentText().strip().lower()
        cmd_or_url = self._new_cmd.text().strip()
        args_str = self._new_args.text().strip()
        desc = self._new_desc.text().strip() or "Custom MCP server"

        env_dict: dict[str, str] = {}
        for line in self._new_env.toPlainText().splitlines():
            ln = line.strip()
            if "=" in ln and not ln.startswith("#"):
                k, _, v = ln.partition("=")
                if k.strip():
                    env_dict[k.strip()] = v.strip()

        spec: dict[str, Any] = {
            "enabled": True,
            "transport": transport,
            "category": "custom",
            "policy_tier": "LOCAL_WRITE",
            "description": desc,
            "env": env_dict,
        }
        if transport == "http":
            spec["url"] = cmd_or_url
        else:
            spec["command"] = cmd_or_url or "npx"
            try:
                spec["args"] = shlex.split(args_str) if args_str else []
            except ValueError:
                spec["args"] = args_str.split()

        try:
            mcp_host.get().add_server(name, spec)
            self._add_err.setText("")
            self._new_name.clear()
            self._new_args.clear()
            self._new_desc.clear()
            self._new_env.clear()
            self._toggle_add_form()
            self._active_cat = "all"
            self._update_filter_styles()
            self.rebuild_list()
        except Exception as e:
            self._add_err.setText(str(e))
