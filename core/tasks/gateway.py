"""
core/tasks/gateway.py — Safe Autonomous Agent Gateway (MCP + HUD Approval Cards + Paper Trading).

Allows background specialist agents (`core/tasks/`) to:
  1. Call live MCP servers (`yahoo_finance`, `playwright`, `instagram`, `filesystem`,
     `memory_graph`, `context7`, `sequential_thinking`) through `core/mcp_host.py`.
  2. Enforce Zero-Trust policy:
     - READ_ONLY calls run autonomously.
     - LOCAL_WRITE / OUTBOUND_SOCIAL calls trigger a real HUD Approval Card via
       `core/confirm.py` and execute ONLY if the user clicks Confirm.
  3. Run realistic live-priced Paper Trading (`memory/paper_portfolio.db`) with
     100,000 virtual capital so financial agents can test strategies with zero risk.
"""
from __future__ import annotations

import json
import re
import contextlib
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

DEFAULT_VIRTUAL_CASH = 100_000.0
APPROVAL_TIMEOUT_S = 90.0
_MAX_RESULT_CHARS = 8000


def _root_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _portfolio_db_path() -> Path:
    p = _root_dir() / "memory" / "paper_portfolio.db"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _wrap_external(server: str, text: str) -> str:
    """Wrap external MCP output with untrusted-content boundary if available."""
    try:
        from core import outcome
        fn = getattr(outcome, "wrap_untrusted", None) or getattr(outcome, "untrusted", None)
        if callable(fn):
            return str(fn(text, source=f"mcp:{server}"))
    except Exception:
        pass
    cleaned = str(text).replace("<<<END_UNTRUSTED>>>", "[END_UNTRUSTED]")
    return f"<<<UNTRUSTED source=mcp:{server}>>>\n{cleaned}\n<<<END_UNTRUSTED>>>"


def _summarize_args(arguments: dict[str, Any] | None) -> str:
    if not arguments:
        return "{}"
    safe = {}
    for k, v in arguments.items():
        lk = str(k).lower()
        if any(s in lk for s in ("token", "secret", "password", "cookie", "session", "key")):
            safe[k] = "***REDACTED***"
        else:
            s = str(v)
            safe[k] = s if len(s) <= 120 else s[:117] + "..."
    return json.dumps(safe, ensure_ascii=False)


# ── HUD Approval Card Bridge (core/confirm.py) ─────────────────────────────────
def _request_hud_approval(
    server_name: str,
    tool_name: str,
    arguments: dict[str, Any],
    reason: str,
    timeout_s: float = APPROVAL_TIMEOUT_S,
) -> tuple[bool, str]:
    """Pop a real HUD confirmation card and wait for user approval or rejection."""
    try:
        from core import confirm
        from core import mcp_host as mh
    except Exception as e:
        return False, f"Approval subsystem unavailable ({e}); refusing unapproved action."

    done = threading.Event()
    outcome_box: dict[str, Any] = {"ok": False, "text": ""}
    key = f"mcp:{server_name}.{tool_name}:{int(time.time() * 1000)}"
    title = f"Agent Gateway: {server_name}.{tool_name}"
    detail = (
        f"Server: {server_name}\n"
        f"Action: {tool_name}\n"
        f"Args: {_summarize_args(arguments)}\n"
        f"Policy: {reason}"
    )

    def _run_after_confirm() -> str:
        try:
            host = mh.get()
            ok, txt = host.call_tool(
                server_name,
                tool_name,
                arguments,
                confirmed=True,
                timeout=60.0,
            )
            outcome_box["ok"] = bool(ok)
            outcome_box["text"] = str(txt)
            return f"Executed {server_name}.{tool_name}: {'OK' if ok else 'FAILED'}"
        except Exception as exc:
            outcome_box["ok"] = False
            outcome_box["text"] = f"Execution error: {exc}"
            return outcome_box["text"]
        finally:
            done.set()

    try:
        req_msg = confirm.request(key=key, title=title, detail=detail, run=_run_after_confirm)
    except TypeError:
        req_msg = confirm.request(key, title, detail, _run_after_confirm)
    except Exception as e:
        return False, f"Could not display HUD Approval Card ({e}); action blocked."

    pending_now = ""
    try:
        pending_now = str(confirm.pending_title() or "")
    except Exception:
        pending_now = ""

    if not pending_now and not done.is_set():
        return (
            False,
            f"[APPROVAL_REQUIRED] Action '{server_name}.{tool_name}' requires user confirmation "
            f"on the JARVIS HUD (no active HUD card bound). Proposed args: {_summarize_args(arguments)}. "
            f"Note: {req_msg or 'Run inside JARVIS UI to approve.'}",
        )

    deadline = time.monotonic() + max(5.0, float(timeout_s))
    missing_since: float | None = None

    while time.monotonic() < deadline:
        if done.wait(timeout=0.25):
            return bool(outcome_box["ok"]), str(outcome_box["text"])
        try:
            cur_title = str(confirm.pending_title() or "")
        except Exception:
            cur_title = ""
        if cur_title != title:
            if missing_since is None:
                missing_since = time.monotonic()
            elif time.monotonic() - missing_since >= 1.2:
                if done.is_set():
                    return bool(outcome_box["ok"]), str(outcome_box["text"])
                return False, f"[DENIED] User rejected '{server_name}.{tool_name}' on the HUD Approval Card."
        else:
            missing_since = None

    try:
        confirm.withdraw(key)
    except Exception:
        pass
    return False, f"[TIMEOUT] Approval card for '{server_name}.{tool_name}' expired after {int(timeout_s)}s; action cancelled."


# ── MCP Gateway Action ─────────────────────────────────────────────────────────
def run_mcp_gateway(args: dict[str, Any], log=print) -> str:
    """Unified MCP Gateway tool for background agents (list_servers, list_tools, call)."""
    from core import mcp_host as mh

    action = str((args or {}).get("action") or "list_servers").strip().lower()
    server = str((args or {}).get("server") or "").strip()
    tool = str((args or {}).get("tool") or "").strip()
    raw_args = (args or {}).get("arguments")
    if isinstance(raw_args, str) and raw_args.strip():
        try:
            call_args = json.loads(raw_args)
        except Exception:
            call_args = {}
    elif isinstance(raw_args, dict):
        call_args = raw_args
    else:
        call_args = {}

    host = mh.get()

    if action == "list_servers":
        reg = host.load_registry()
        lines = ["Enabled MCP servers available through Agent Gateway:"]
        for name, spec in sorted(reg.items()):
            if not isinstance(spec, dict) or not spec.get("enabled"):
                continue
            tier = spec.get("policy_tier", "LOCAL_WRITE")
            desc = spec.get("description", "")
            lines.append(f"- {name} [{tier}]: {desc}")
        return "\n".join(lines)

    if not server:
        return "error: 'server' is required (call action='list_servers' first)."

    if action == "list_tools":
        try:
            host.connect(server, timeout=90.0)
            tools = host.list_tools(server)
            compact = []
            for t in tools:
                if isinstance(t, dict):
                    props = list(((t.get("inputSchema") or {}).get("properties") or {}).keys())
                    req = list((t.get("inputSchema") or {}).get("required") or [])
                    compact.append(
                        f"- {t.get('name')}: {str(t.get('description') or '')[:140]} "
                        f"(args: {props}, required: {req})"
                    )
                else:
                    compact.append(f"- {t}")
            return f"Tools on MCP server '{server}' ({len(compact)}):\n" + "\n".join(compact)
        except Exception as e:
            return f"error connecting to MCP server '{server}': {e}"

    if action == "call":
        if not tool:
            return f"error: 'tool' is required for action='call' on server '{server}'."
        try:
            ok, text = host.call_tool(server, tool, call_args, confirmed=False, timeout=60.0)
        except Exception as e:
            return f"error calling {server}.{tool}: {e}"

        if not ok and str(text).startswith("[CONFIRM_REQUIRED]"):
            log(f"[Gateway] Requesting HUD approval for {server}.{tool}")
            ok, text = _request_hud_approval(
                server_name=server,
                tool_name=tool,
                arguments=call_args,
                reason=str(text).replace("[CONFIRM_REQUIRED]", "").strip(),
            )

        out = str(text)
        if len(out) > _MAX_RESULT_CHARS:
            out = out[:_MAX_RESULT_CHARS] + "\n... [truncated]"

        if ok:
            reg = host.load_registry()
            cat = str((reg.get(server) or {}).get("category") or "")
            if cat in ("social", "browser", "dev", "finance"):
                return _wrap_external(server, out)
            return out
        return f"failed ({server}.{tool}): {out}"

    return f"error: unknown mcp_gateway action '{action}'. Use list_servers, list_tools, or call."


# ── Paper Trading Portfolio Engine (SQLite + Live Yahoo Finance LTP) ───────────
class PaperPortfolio:
    """Zero-risk virtual stock trading portfolio backed by SQLite + live Yahoo Finance prices."""

    def __init__(self, db_path: Path | None = None, starting_cash: float = DEFAULT_VIRTUAL_CASH) -> None:
        self.db_path = db_path or _portfolio_db_path()
        self.starting_cash = float(starting_cash)
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path), timeout=15.0)
        con.row_factory = sqlite3.Row
        return con

    def _init_db(self) -> None:
        with contextlib.closing(self._conn()) as con, con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS account (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    cash REAL NOT NULL,
                    starting_cash REAL NOT NULL,
                    realized_pnl REAL NOT NULL DEFAULT 0.0,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS positions (
                    symbol TEXT PRIMARY KEY,
                    qty REAL NOT NULL,
                    avg_price REAL NOT NULL,
                    stop_loss REAL,
                    target_price REAL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    side TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    qty REAL NOT NULL,
                    price REAL NOT NULL,
                    notional REAL NOT NULL,
                    realized_pnl REAL NOT NULL DEFAULT 0.0,
                    stop_loss REAL,
                    target_price REAL,
                    rationale TEXT DEFAULT ''
                );
                """
            )
            row = con.execute("SELECT id FROM account WHERE id = 1").fetchone()
            if not row:
                now = time.strftime("%Y-%m-%d %H:%M:%S")
                con.execute(
                    "INSERT INTO account (id, cash, starting_cash, realized_pnl, updated_at) VALUES (1, ?, ?, 0.0, ?)",
                    (self.starting_cash, self.starting_cash, now),
                )

    @staticmethod
    def fetch_live_price(symbol: str) -> tuple[float | None, str]:
        """Fetch live/latest price strictly from yahoo_finance MCP (never guessed by LLM)."""
        sym = symbol.strip().upper()
        try:
            from core import mcp_host as mh
            host = mh.get()
            host.connect("yahoo_finance", timeout=60.0)
            ok, raw = host.call_tool("yahoo_finance", "yfinance_get_ticker_info", {"symbol": sym}, timeout=45.0)
            if ok and raw:
                try:
                    info = json.loads(raw)
                except Exception:
                    info = {}
                if isinstance(info, dict):
                    for key in ("currentPrice", "regularMarketPrice", "previousClose", "navPrice", "open"):
                        val = info.get(key)
                        if isinstance(val, (int, float)) and float(val) > 0:
                            cur = str(info.get("currency") or ("INR" if sym.endswith((".NS", ".BO")) else "USD"))
                            return float(val), cur
                m = re.search(r'"(?:currentPrice|regularMarketPrice|previousClose)"\s*:\s*([0-9]+(?:\.[0-9]+)?)', str(raw))
                if m:
                    return float(m.group(1)), ("INR" if sym.endswith((".NS", ".BO")) else "USD")
        except Exception:
            pass
        return None, ""

    def reset(self, starting_cash: float | None = None) -> str:
        cash = float(starting_cash if starting_cash is not None and starting_cash > 0 else self.starting_cash)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with contextlib.closing(self._conn()) as con, con:
            con.execute("DELETE FROM positions")
            con.execute("DELETE FROM trades")
            con.execute(
                "UPDATE account SET cash = ?, starting_cash = ?, realized_pnl = 0.0, updated_at = ? WHERE id = 1",
                (cash, cash, now),
            )
        return f"Paper portfolio reset to {cash:,.2f} virtual cash (0 open positions)."

    def buy(
        self,
        symbol: str,
        qty: float = 0.0,
        amount: float = 0.0,
        stop_loss: float | None = None,
        target_price: float | None = None,
        rationale: str = "",
        price_override: float | None = None,
    ) -> str:
        sym = symbol.strip().upper()
        if not sym:
            return "error: 'symbol' is required (e.g. RELIANCE.NS, TCS.NS, AAPL)."

        price = float(price_override) if (price_override is not None and price_override > 0) else None
        cur = "INR" if sym.endswith((".NS", ".BO")) else "USD"
        if price is None:
            price, cur = self.fetch_live_price(sym)
        if price is None or price <= 0:
            return f"failed: could not fetch live market price for '{sym}' via yahoo_finance MCP. Check ticker symbol (add .NS for NSE India, e.g. RELIANCE.NS)."

        shares = float(qty) if qty and qty > 0 else 0.0
        if shares <= 0 and amount and amount > 0:
            shares = float(int(amount // price)) if price <= amount else round(amount / price, 4)
        if shares <= 0:
            return f"error: provide positive 'qty' or 'amount' >= current price ({price:,.2f} {cur})."

        notional = round(shares * price, 2)
        now = time.strftime("%Y-%m-%d %H:%M:%S")

        with contextlib.closing(self._conn()) as con, con:
            acc = con.execute("SELECT cash FROM account WHERE id = 1").fetchone()
            cash = float(acc["cash"])
            if notional > cash + 1e-6:
                return f"failed: insufficient virtual cash ({cash:,.2f}) for BUY {shares:g} {sym} @ {price:,.2f} (cost {notional:,.2f})."

            pos = con.execute("SELECT qty, avg_price FROM positions WHERE symbol = ?", (sym,)).fetchone()
            if pos:
                old_q, old_avg = float(pos["qty"]), float(pos["avg_price"])
                new_q = round(old_q + shares, 6)
                new_avg = round(((old_q * old_avg) + notional) / new_q, 4)
                con.execute(
                    "UPDATE positions SET qty = ?, avg_price = ?, stop_loss = COALESCE(?, stop_loss), target_price = COALESCE(?, target_price), updated_at = ? WHERE symbol = ?",
                    (new_q, new_avg, stop_loss, target_price, now, sym),
                )
            else:
                con.execute(
                    "INSERT INTO positions (symbol, qty, avg_price, stop_loss, target_price, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (sym, shares, price, stop_loss, target_price, now),
                )

            new_cash = round(cash - notional, 2)
            con.execute("UPDATE account SET cash = ?, updated_at = ? WHERE id = 1", (new_cash, now))
            con.execute(
                "INSERT INTO trades (ts, side, symbol, qty, price, notional, realized_pnl, stop_loss, target_price, rationale) VALUES (?, 'BUY', ?, ?, ?, ?, 0.0, ?, ?, ?)",
                (now, sym, shares, price, notional, stop_loss, target_price, str(rationale or "")[:500]),
            )

        extras = []
        if stop_loss:
            extras.append(f"SL={stop_loss:,.2f}")
        if target_price:
            extras.append(f"Target={target_price:,.2f}")
        extra_txt = f" ({', '.join(extras)})" if extras else ""
        return (
            f"PAPER BUY EXECUTED: {shares:g} x {sym} @ live price {price:,.2f} {cur} "
            f"(Total: {notional:,.2f}){extra_txt}. Remaining virtual cash: {new_cash:,.2f}."
        )

    def sell(
        self,
        symbol: str,
        qty: float = 0.0,
        rationale: str = "",
        price_override: float | None = None,
    ) -> str:
        sym = symbol.strip().upper()
        if not sym:
            return "error: 'symbol' is required."

        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with contextlib.closing(self._conn()) as con, con:
            pos = con.execute("SELECT qty, avg_price FROM positions WHERE symbol = ?", (sym,)).fetchone()
            if not pos or float(pos["qty"]) <= 0:
                return f"failed: no open paper position in '{sym}'."
            held_qty = float(pos["qty"])
            avg_price = float(pos["avg_price"])

        sell_qty = held_qty if (not qty or qty <= 0 or qty >= held_qty) else float(qty)
        price = float(price_override) if (price_override is not None and price_override > 0) else None
        cur = "INR" if sym.endswith((".NS", ".BO")) else "USD"
        if price is None:
            price, cur = self.fetch_live_price(sym)
        if price is None or price <= 0:
            return f"failed: could not fetch live market price for '{sym}' via yahoo_finance MCP."

        notional = round(sell_qty * price, 2)
        pnl = round((price - avg_price) * sell_qty, 2)

        with contextlib.closing(self._conn()) as con, con:
            acc = con.execute("SELECT cash, realized_pnl FROM account WHERE id = 1").fetchone()
            new_cash = round(float(acc["cash"]) + notional, 2)
            new_realized = round(float(acc["realized_pnl"]) + pnl, 2)
            rem = round(held_qty - sell_qty, 6)
            if rem <= 1e-6:
                con.execute("DELETE FROM positions WHERE symbol = ?", (sym,))
            else:
                con.execute("UPDATE positions SET qty = ?, updated_at = ? WHERE symbol = ?", (rem, now, sym))
            con.execute(
                "UPDATE account SET cash = ?, realized_pnl = ?, updated_at = ? WHERE id = 1",
                (new_cash, new_realized, now),
            )
            con.execute(
                "INSERT INTO trades (ts, side, symbol, qty, price, notional, realized_pnl, rationale) VALUES (?, 'SELL', ?, ?, ?, ?, ?, ?)",
                (now, sym, sell_qty, price, notional, pnl, str(rationale or "")[:500]),
            )

        sign = "+" if pnl >= 0 else ""
        return (
            f"PAPER SELL EXECUTED: {sell_qty:g} x {sym} @ live price {price:,.2f} {cur} "
            f"(Proceeds: {notional:,.2f} | Realized P&L: {sign}{pnl:,.2f}). Virtual cash: {new_cash:,.2f}."
        )

    def summary(self, fetch_live: bool = True) -> str:
        with contextlib.closing(self._conn()) as con, con:
            acc = con.execute("SELECT cash, starting_cash, realized_pnl FROM account WHERE id = 1").fetchone()
            positions = con.execute("SELECT * FROM positions ORDER BY symbol").fetchall()
            trade_count = con.execute("SELECT COUNT(*) AS c FROM trades").fetchone()["c"]

        cash = float(acc["cash"])
        starting = float(acc["starting_cash"])
        realized = float(acc["realized_pnl"])

        pos_lines = []
        mkt_value = 0.0
        unrealized = 0.0
        for p in positions:
            sym = p["symbol"]
            qty = float(p["qty"])
            avg = float(p["avg_price"])
            ltp = None
            if fetch_live:
                ltp, _ = self.fetch_live_price(sym)
            mark = ltp if (ltp is not None and ltp > 0) else avg
            val = mark * qty
            upnl = (mark - avg) * qty
            pct = ((mark - avg) / avg * 100.0) if avg > 0 else 0.0
            mkt_value += val
            unrealized += upnl
            sl = f" | SL {p['stop_loss']:,.2f}" if p["stop_loss"] else ""
            tg = f" | Target {p['target_price']:,.2f}" if p["target_price"] else ""
            live_tag = "live" if ltp else "avg"
            sign = "+" if upnl >= 0 else ""
            pos_lines.append(
                f"- {sym}: {qty:g} sh | Avg {avg:,.2f} | LTP({live_tag}) {mark:,.2f} | "
                f"Value {val:,.2f} | P&L {sign}{upnl:,.2f} ({sign}{pct:.2f}%){sl}{tg}"
            )

        equity = cash + mkt_value
        total_pnl = equity - starting
        total_pct = (total_pnl / starting * 100.0) if starting > 0 else 0.0
        sign = "+" if total_pnl >= 0 else ""

        lines = [
            "=== JARVIS Paper Trading Portfolio (Virtual Money — Zero Real Risk) ===",
            f"Virtual Cash: {cash:,.2f} | Holdings Value: {mkt_value:,.2f} | Total Equity: {equity:,.2f}",
            f"Starting Capital: {starting:,.2f} | Realized P&L: {realized:+,.2f} | Unrealized P&L: {unrealized:+,.2f} | Net: {sign}{total_pnl:,.2f} ({sign}{total_pct:.2f}%)",
            f"Total Trades Logged: {trade_count}",
        ]
        if pos_lines:
            lines.append("\nOpen Positions:")
            lines.extend(pos_lines)
        else:
            lines.append("\nOpen Positions: None")
        return "\n".join(lines)

    def history(self, limit: int = 15) -> str:
        with contextlib.closing(self._conn()) as con, con:
            rows = con.execute(
                "SELECT ts, side, symbol, qty, price, notional, realized_pnl, rationale FROM trades ORDER BY id DESC LIMIT ?",
                (max(1, min(int(limit), 50)),),
            ).fetchall()
        if not rows:
            return "No paper trades logged yet."
        lines = [f"Recent Paper Trades (latest {len(rows)}):"]
        for r in rows:
            pnl_s = f" | P&L {r['realized_pnl']:+,.2f}" if r["side"] == "SELL" else ""
            rat = f" — {r['rationale']}" if r["rationale"] else ""
            lines.append(
                f"- [{r['ts']}] {r['side']} {r['qty']:g} {r['symbol']} @ {r['price']:,.2f} "
                f"(Total {r['notional']:,.2f}{pnl_s}){rat}"
            )
        return "\n".join(lines)


def run_paper_trade(args: dict[str, Any]) -> str:
    a = args or {}
    action = str(a.get("action") or "portfolio").strip().lower()
    pf = PaperPortfolio()

    if action in ("portfolio", "status", "summary"):
        return pf.summary(fetch_live=bool(a.get("live", True)))
    if action == "buy":
        return pf.buy(
            symbol=str(a.get("symbol") or ""),
            qty=float(a.get("qty") or 0),
            amount=float(a.get("amount") or 0),
            stop_loss=float(a["stop_loss"]) if a.get("stop_loss") else None,
            target_price=float(a["target_price"]) if a.get("target_price") else None,
            rationale=str(a.get("rationale") or ""),
        )
    if action == "sell":
        return pf.sell(
            symbol=str(a.get("symbol") or ""),
            qty=float(a.get("qty") or 0),
            rationale=str(a.get("rationale") or ""),
        )
    if action == "history":
        return pf.history(limit=int(a.get("limit") or 15))
    if action == "reset":
        return pf.reset(float(a["starting_cash"]) if a.get("starting_cash") else None)
    return f"error: unknown paper_trade action '{action}'. Use portfolio, buy, sell, history, or reset."


# ── Tool Declarations & Dispatcher for core/tasks/tools.py ─────────────────────
def tool_declarations() -> list[dict[str, Any]]:
    return [
        {
            "name": "mcp_gateway",
            "description": (
                "Gateway to live local MCP servers (yahoo_finance for NSE/BSE .NS/.BO & US stock quotes, "
                "financials, analyst targets, news; playwright for browser automation; instagram for social; "
                "filesystem; memory_graph; context7; sequential_thinking). "
                "READ_ONLY calls execute directly; write/outbound calls automatically open a HUD Approval Card "
                "for the user to confirm."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "action": {
                        "type": "STRING",
                        "description": "'list_servers', 'list_tools', or 'call'.",
                    },
                    "server": {
                        "type": "STRING",
                        "description": "MCP server name (e.g. 'yahoo_finance', 'playwright', 'instagram', 'filesystem').",
                    },
                    "tool": {
                        "type": "STRING",
                        "description": "Exact MCP tool name (for action='call'; discover via action='list_tools').",
                    },
                    "arguments": {
                        "type": "OBJECT",
                        "description": "JSON object of arguments for the MCP tool.",
                    },
                },
                "required": ["action"],
            },
        },
        {
            "name": "paper_trade",
            "description": (
                "Zero-risk simulated stock trading portfolio (100,000 virtual capital) priced with LIVE "
                "Yahoo Finance market data (use .NS suffix for Indian NSE stocks like RELIANCE.NS, TCS.NS). "
                "Use action='portfolio', 'buy', 'sell', 'history', or 'reset'."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "action": {
                        "type": "STRING",
                        "description": "'portfolio', 'buy', 'sell', 'history', or 'reset'.",
                    },
                    "symbol": {
                        "type": "STRING",
                        "description": "Ticker symbol (e.g. 'RELIANCE.NS', 'TCS.NS', 'AAPL').",
                    },
                    "qty": {
                        "type": "NUMBER",
                        "description": "Number of shares to buy or sell.",
                    },
                    "amount": {
                        "type": "NUMBER",
                        "description": "Optional budget amount to buy (used if qty is omitted).",
                    },
                    "stop_loss": {
                        "type": "NUMBER",
                        "description": "Optional stop-loss price.",
                    },
                    "target_price": {
                        "type": "NUMBER",
                        "description": "Optional target exit price.",
                    },
                    "rationale": {
                        "type": "STRING",
                        "description": "Short reason/thesis for logging in the trade journal.",
                    },
                },
                "required": ["action"],
            },
        },
    ]


def execute(name: str, args: dict[str, Any], log=print) -> str:
    if name == "mcp_gateway":
        return run_mcp_gateway(args, log=log)
    if name == "paper_trade":
        return run_paper_trade(args)
    return f"error: unknown gateway tool '{name}'"
