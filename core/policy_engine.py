"""
core/policy_engine.py — Zero-Trust Tool & MCP Policy Engine + SQLite Audit Ledger.

INDUSTRY SECURITY STANDARDS (2026):
  1. Permission Tiers:
       READ_ONLY       — auto-allow (search, read, list, status)
       LOCAL_WRITE     — auto-allow with audit trail (undoable local actions)
       OUTBOUND_SOCIAL — sending messages/DMs/emails/posts (Instagram, Telegram,
                         Discord, WhatsApp, GitHub write). Requires human
                         confirmation when untrusted content was recently read
                         ("Lethal Trifecta" prompt-injection defense) or when
                         flagged as destructive/outbound.
       DESTRUCTIVE     — delete/wipe/ban/shutdown/transfer. Always gated.

  2. Immutable Local Audit Ledger (memory/audit_ledger.db, SQLite WAL):
       Records every tool/MCP invocation with timestamp, actor, tool, tier,
       decision, duration_ms, and short status summary — zero secrets stored.
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path
from typing import Any


def _db_path() -> Path:
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
    return base / "memory" / "audit_ledger.db"


_SECRET_KEY_RE = re.compile(r"(token|key|secret|password|cookie|session_id|hash|auth)", re.IGNORECASE)
_DESTRUCTIVE_VERBS = re.compile(r"\b(delete|remove|drop|wipe|purge|destroy|ban|kick|shutdown|reboot|format|transfer|pay)\b", re.IGNORECASE)
_OUTBOUND_VERBS = re.compile(r"\b(send|post|publish|reply|dm|message|comment|upload|tweet|email|create_issue|create_pr|merge|webhook)\b", re.IGNORECASE)
_READ_VERBS = re.compile(r"\b(get|list|read|fetch|search|find|info|status|view|check|profile|feed|unread|history|timeline|recall)\b", re.IGNORECASE)


def _redact_args(args: dict[str, Any] | None) -> str:
    safe: dict[str, Any] = {}
    for k, v in (args or {}).items():
        if _SECRET_KEY_RE.search(str(k)):
            safe[k] = "***"
        else:
            s = str(v)
            safe[k] = s[:120] + ("..." if len(s) > 120 else "")
    return json.dumps(safe, ensure_ascii=False)[:400]


class PolicyEngine:
    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or _db_path()
        self._lock = threading.RLock()
        self._last_untrusted_ts: float = 0.0
        self._last_untrusted_source: str = ""
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._db_path), timeout=5.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_db(self) -> None:
        try:
            with self._lock, self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS audit_log (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        ts REAL NOT NULL,
                        source TEXT NOT NULL,
                        tool_name TEXT NOT NULL,
                        tier TEXT NOT NULL,
                        decision TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        args_redacted TEXT NOT NULL,
                        duration_ms INTEGER DEFAULT 0,
                        outcome TEXT DEFAULT ''
                    )
                    """
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts DESC)")
        except Exception as e:
            print(f"[Policy] audit DB init skipped: {e}")

    def note_untrusted_content(self, source: str = "external") -> None:
        """Mark that untrusted web/file/message text entered the model context."""
        with self._lock:
            self._last_untrusted_ts = time.monotonic()
            self._last_untrusted_source = str(source or "external")[:40]

    def recent_untrusted(self, window_s: float = 120.0) -> tuple[bool, str]:
        with self._lock:
            if self._last_untrusted_ts and (time.monotonic() - self._last_untrusted_ts) <= window_s:
                return True, self._last_untrusted_source
            return False, ""

    def classify(self, tool_name: str, args: dict[str, Any] | None = None, server_tier: str = "") -> str:
        """Classify a tool or MCP call into READ_ONLY | LOCAL_WRITE | OUTBOUND_SOCIAL | DESTRUCTIVE.

        Splits snake_case / kebab-case / dot-separated names into words so
        'list_dms', 'get_messages', and 'send_dm' classify accurately."""
        norm_name = re.sub(r"[._\-/]+", " ", str(tool_name or "")).strip()
        norm_act = re.sub(r"[._\-/]+", " ", str((args or {}).get("action", ""))).strip()
        combined = f"{norm_name} {norm_act}".strip()

        if _DESTRUCTIVE_VERBS.search(combined):
            return "DESTRUCTIVE"

        # Explicit read verbs on nouns like 'list dms' or 'read messages' are READ_ONLY
        # unless an explicit write/send verb is also present.
        has_read = bool(_READ_VERBS.search(combined))
        has_send = bool(re.search(r"\b(send|post|publish|reply|comment|upload|tweet|create|merge|edit|update|react|forward)\b", combined, re.IGNORECASE))

        if server_tier == "OUTBOUND_SOCIAL":
            if has_read and not has_send:
                return "READ_ONLY"
            return "OUTBOUND_SOCIAL"
        if has_send and _OUTBOUND_VERBS.search(combined):
            return "OUTBOUND_SOCIAL"
        if has_read or server_tier == "READ_ONLY":
            return "READ_ONLY"
        return server_tier or "LOCAL_WRITE"

    def evaluate(
        self,
        tool_name: str,
        args: dict[str, Any] | None = None,
        *,
        server_tier: str = "",
        confirmed: bool = False,
    ) -> tuple[str, str, str]:
        """Returns (decision, tier, reason) where decision is 'ALLOW' or 'CONFIRM'."""
        tier = self.classify(tool_name, args, server_tier=server_tier)
        if confirmed:
            return "ALLOW", tier, "user_confirmed"
        if tier == "DESTRUCTIVE":
            return "CONFIRM", tier, "Destructive action requires explicit user confirmation."
        if tier == "OUTBOUND_SOCIAL":
            trifecta, src = self.recent_untrusted()
            if trifecta:
                return (
                    "CONFIRM",
                    tier,
                    f"Lethal-trifecta guard: untrusted content from '{src}' was recently read; "
                    f"confirm before sending outbound action '{tool_name}'.",
                )
            return "CONFIRM", tier, f"Outbound social action '{tool_name}' requires confirmation before sending."
        return "ALLOW", tier, "policy_ok"

    def record(
        self,
        *,
        source: str,
        tool_name: str,
        tier: str,
        decision: str,
        reason: str,
        args: dict[str, Any] | None = None,
        duration_ms: int = 0,
        outcome: str = "",
    ) -> None:
        try:
            with self._lock, self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO audit_log
                      (ts, source, tool_name, tier, decision, reason, args_redacted, duration_ms, outcome)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        time.time(),
                        source[:40],
                        tool_name[:120],
                        tier[:24],
                        decision[:24],
                        reason[:200],
                        _redact_args(args),
                        int(duration_ms),
                        str(outcome or "")[:200],
                    ),
                )
        except Exception as e:
            print(f"[Policy] audit write failed: {e}")

    def recent_audit(self, limit: int = 12) -> list[dict[str, Any]]:
        try:
            with self._lock, self._connect() as conn:
                rows = conn.execute(
                    "SELECT ts, source, tool_name, tier, decision, duration_ms, outcome "
                    "FROM audit_log ORDER BY id DESC LIMIT ?",
                    (max(1, min(50, int(limit))),),
                ).fetchall()
            return [
                {
                    "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r[0])),
                    "source": r[1],
                    "tool": r[2],
                    "tier": r[3],
                    "decision": r[4],
                    "ms": r[5],
                    "outcome": r[6],
                }
                for r in rows
            ]
        except Exception:
            return []

    def stats(self) -> dict[str, Any]:
        try:
            with self._lock, self._connect() as conn:
                total = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
                gated = conn.execute("SELECT COUNT(*) FROM audit_log WHERE decision != 'ALLOW'").fetchone()[0]
            return {"total_events": total, "gated_events": gated, "db": str(self._db_path.name)}
        except Exception:
            return {"total_events": 0, "gated_events": 0, "db": str(self._db_path.name)}


_ENGINE = PolicyEngine()


def get() -> PolicyEngine:
    return _ENGINE
