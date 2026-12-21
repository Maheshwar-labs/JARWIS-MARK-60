"""
core/mcp_host.py — Native Model Context Protocol (MCP) Host & Client for JARVIS.

Implements the official MCP JSON-RPC 2.0 protocol (2025-03-26 / 2024-11-05)
using ZERO extra third-party SDK dependencies:
  - Local `stdio` transport (spawns `npx`, `uvx`, or `python` MCP servers cleanly
    with CREATE_NO_WINDOW on Windows and clean shutdown on exit).
  - Remote Streamable HTTP transport (`POST` JSON-RPC 2.0 with `Mcp-Session-Id`).
  - Lazy on-demand connection: servers stay dormant until needed so startup stays
    instant and the LLM context is never bloated with 200+ unused schemas.
  - Integrated with `core/policy_engine.py` (Zero-Trust Guardrails + Audit Ledger)
    and `core/event_bus.py`.

Pre-configured in `config/mcp_servers.json` for:
  Instagram, Telegram, Discord, Playwright, GitHub, Filesystem, Memory Graph,
  Context7, and Sequential Thinking.
"""
from __future__ import annotations

import atexit
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

from core import event_bus, policy_engine

MCP_PROTOCOL_VERSION = "2025-03-26"


def _config_path() -> Path:
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
    return base / "config" / "mcp_servers.json"


def _expand_arg(arg: str) -> str:
    s = str(arg)
    if s.startswith("~"):
        return str(Path(s).expanduser())
    return s


class _StdioSession:
    """Thread-safe JSON-RPC 2.0 client over newline-delimited stdio."""

    def __init__(self, name: str, command: str, args: list[str], env_extra: dict[str, str]) -> None:
        self.name = name
        self.command = command
        self.args = [_expand_arg(a) for a in args]
        self.env_extra = dict(env_extra or {})
        self._proc: subprocess.Popen | None = None
        self._lock = threading.RLock()
        self._next_id = 0
        self._pending: dict[int, tuple[threading.Event, dict[str, Any]]] = {}
        self._reader: threading.Thread | None = None
        self.server_info: dict[str, Any] = {}
        self.tools: list[dict[str, Any]] = []

    def start(self, timeout: float = 25.0) -> None:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return
            resolved = shutil.which(self.command)
            if not resolved and platform.system() == "Windows" and self.command in ("npx", "npm", "node", "uvx"):
                resolved = shutil.which(f"{self.command}.cmd") or shutil.which(f"{self.command}.exe")
            if not resolved:
                raise RuntimeError(
                    f"Command '{self.command}' not found on PATH. "
                    f"Install Node.js (for npx) or Python/uv before enabling MCP server '{self.name}'."
                )
            env = dict(os.environ)
            for k, v in self.env_extra.items():
                if str(v).strip():
                    env[str(k)] = str(v)

            kwargs: dict[str, Any] = {
                "stdin": subprocess.PIPE,
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "env": env,
            }
            if platform.system() == "Windows":
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

            self._proc = subprocess.Popen([resolved, *self.args], **kwargs)
            self._reader = threading.Thread(
                target=self._read_loop, name=f"mcp-stdio-{self.name}", daemon=True
            )
            self._reader.start()

        # Perform MCP initialize handshake
        init_res = self.request(
            "initialize",
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"roots": {"listChanged": False}},
                "clientInfo": {"name": "JARVIS", "version": "60.0"},
            },
            timeout=timeout,
        )
        self.server_info = dict(init_res.get("serverInfo") or {})
        self.notify("notifications/initialized", {})
        tools_res = self.request("tools/list", {}, timeout=timeout)
        self.tools = list(tools_res.get("tools") or [])

    def _read_loop(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        try:
            for raw in proc.stdout:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("{"):
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                req_id = msg.get("id")
                if req_id is not None:
                    with self._lock:
                        slot = self._pending.pop(int(req_id), None)
                    if slot is not None:
                        ev, box = slot
                        box["msg"] = msg
                        ev.set()
        except Exception:
            pass
        finally:
            # Wake any waiting callers if the server exited
            with self._lock:
                for ev, box in list(self._pending.values()):
                    box.setdefault("error", f"MCP server '{self.name}' closed unexpectedly.")
                    ev.set()
                self._pending.clear()

    def _send(self, payload: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.poll() is not None:
            raise RuntimeError(f"MCP server '{self.name}' is not running.")
        data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        proc.stdin.write(data)
        proc.stdin.flush()

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        with self._lock:
            self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def request(self, method: str, params: dict[str, Any] | None = None, timeout: float = 25.0) -> dict[str, Any]:
        ev = threading.Event()
        box: dict[str, Any] = {}
        with self._lock:
            self._next_id += 1
            rid = self._next_id
            self._pending[rid] = (ev, box)
            self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        if not ev.wait(timeout=timeout):
            with self._lock:
                self._pending.pop(rid, None)
            raise TimeoutError(f"MCP server '{self.name}' timed out on '{method}' after {timeout:.0f}s.")
        if "error" in box:
            raise RuntimeError(box["error"])
        msg = box.get("msg") or {}
        if "error" in msg:
            err = msg["error"]
            raise RuntimeError(f"MCP error ({err.get('code')}): {err.get('message')}")
        return msg.get("result") or {}

    def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None, timeout: float = 35.0) -> dict[str, Any]:
        return self.request(
            "tools/call",
            {"name": tool_name, "arguments": dict(arguments or {})},
            timeout=timeout,
        )

    def close(self) -> None:
        with self._lock:
            proc, self._proc = self._proc, None
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


class _HttpSession:
    """JSON-RPC 2.0 Streamable HTTP MCP client (for remote/hosted MCP servers)."""

    def __init__(self, name: str, url: str, headers: dict[str, str] | None = None) -> None:
        self.name = name
        self.url = url.strip()
        self.headers = dict(headers or {})
        self._session_id = ""
        self._next_id = 0
        self._lock = threading.RLock()
        self.server_info: dict[str, Any] = {}
        self.tools: list[dict[str, Any]] = []

    def start(self, timeout: float = 20.0) -> None:
        init_res = self.request(
            "initialize",
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "JARVIS", "version": "60.0"},
            },
            timeout=timeout,
        )
        self.server_info = dict(init_res.get("serverInfo") or {})
        tools_res = self.request("tools/list", {}, timeout=timeout)
        self.tools = list(tools_res.get("tools") or [])

    def request(self, method: str, params: dict[str, Any] | None = None, timeout: float = 25.0) -> dict[str, Any]:
        with self._lock:
            self._next_id += 1
            rid = self._next_id
            hdrs = {
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
                **self.headers,
            }
            if self._session_id:
                hdrs["Mcp-Session-Id"] = self._session_id

        body = json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}).encode("utf-8")
        req = urllib.request.Request(self.url, data=body, headers=hdrs, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            sid = resp.headers.get("Mcp-Session-Id")
            if sid:
                self._session_id = sid
            raw = resp.read().decode("utf-8", errors="replace").strip()

        # Support both direct JSON and SSE-wrapped JSON-RPC frames
        if raw.startswith("data:") or "\ndata:" in raw:
            for line in raw.splitlines():
                if line.startswith("data:"):
                    cand = line[5:].strip()
                    if cand.startswith("{"):
                        raw = cand
                        break
        msg = json.loads(raw) if raw else {}
        if "error" in msg:
            err = msg["error"]
            raise RuntimeError(f"MCP HTTP error ({err.get('code')}): {err.get('message')}")
        return msg.get("result") or {}

    def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None, timeout: float = 35.0) -> dict[str, Any]:
        return self.request("tools/call", {"name": tool_name, "arguments": dict(arguments or {})}, timeout=timeout)

    def close(self) -> None:
        self._session_id = ""


def _format_mcp_result(res: dict[str, Any]) -> str:
    content = res.get("content")
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                if item.get("type") == "text" and item.get("text"):
                    parts.append(str(item["text"]))
                else:
                    parts.append(json.dumps(item, ensure_ascii=False)[:400])
        if parts:
            return "\n".join(parts)[:8000]
    return json.dumps(res, ensure_ascii=False)[:8000]


class MCPHost:
    """Manages all configured MCP servers lazily with Zero-Trust Policy Guardrails."""

    def __init__(self, config_path: Path | None = None) -> None:
        self._cfg_path = config_path or _config_path()
        self._lock = threading.RLock()
        self._sessions: dict[str, _StdioSession | _HttpSession] = {}

    def load_registry(self) -> dict[str, dict[str, Any]]:
        try:
            if self._cfg_path.exists():
                doc = json.loads(self._cfg_path.read_text(encoding="utf-8"))
                srvs = doc.get("servers")
                if isinstance(srvs, dict):
                    return srvs
        except Exception as e:
            print(f"[MCP] config read error: {e}")
        return {}

    def list_servers(self) -> list[dict[str, Any]]:
        reg = self.load_registry()
        out = []
        with self._lock:
            for name, spec in reg.items():
                env = dict(spec.get("env") or {})
                missing_env = [k for k, v in env.items() if not str(v or "").strip() and not os.environ.get(k)]
                sess = self._sessions.get(name)
                out.append({
                    "name": name,
                    "enabled": bool(spec.get("enabled", False)),
                    "connected": sess is not None,
                    "tools_count": len(sess.tools) if sess is not None else 0,
                    "tool_names": [str(t.get("name", "")) for t in sess.tools[:30]] if sess is not None else [],
                    "transport": str(spec.get("transport") or "stdio"),
                    "command": str(spec.get("command") or ""),
                    "args": list(spec.get("args") or []),
                    "url": str(spec.get("url") or ""),
                    "env": env,
                    "category": spec.get("category", "general"),
                    "policy_tier": spec.get("policy_tier", "LOCAL_WRITE"),
                    "missing_env": missing_env,
                    "description": spec.get("description", ""),
                })
        return out

    def save_registry(self, servers: dict[str, dict[str, Any]]) -> None:
        """Atomically persist the MCP servers registry to config/mcp_servers.json."""
        self._cfg_path.parent.mkdir(parents=True, exist_ok=True)
        existing_notes = (
            "JARVIS MCP Server Registry (Model Context Protocol JSON-RPC 2.0). "
            "Manage servers directly from the MCP GUI panel or edit here."
        )
        try:
            if self._cfg_path.exists():
                old_doc = json.loads(self._cfg_path.read_text(encoding="utf-8"))
                if isinstance(old_doc, dict) and old_doc.get("notes"):
                    existing_notes = str(old_doc["notes"])
        except Exception:
            pass
        payload = {"version": 1, "notes": existing_notes, "servers": servers}
        tmp = self._cfg_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self._cfg_path)
        event_bus.publish("mcp.registry_saved", {"count": len(servers)}, source="mcp_host")

    def get_server(self, name: str) -> dict[str, Any] | None:
        reg = self.load_registry()
        spec = reg.get(name)
        return dict(spec) if isinstance(spec, dict) else None

    def update_server(
        self,
        name: str,
        *,
        enabled: bool | None = None,
        env: dict[str, str] | None = None,
        command: str | None = None,
        args: list[str] | None = None,
        url: str | None = None,
        description: str | None = None,
        category: str | None = None,
    ) -> dict[str, Any]:
        reg = self.load_registry()
        if name not in reg:
            raise KeyError(f"Unknown MCP server '{name}'.")
        spec = dict(reg[name])
        if enabled is not None:
            spec["enabled"] = bool(enabled)
        if env is not None:
            spec["env"] = {str(k).strip(): str(v).strip() for k, v in env.items() if str(k).strip()}
        if command is not None and command.strip():
            spec["command"] = command.strip()
        if args is not None:
            spec["args"] = [str(a) for a in args if str(a).strip()]
        if url is not None:
            spec["url"] = url.strip()
        if description is not None:
            spec["description"] = description.strip()
        if category is not None and category.strip():
            spec["category"] = category.strip().lower()
        reg[name] = spec
        self.save_registry(reg)
        # If disabled or config changed while connected, disconnect cleanly so next connect uses fresh settings
        if enabled is False or env is not None or command is not None or args is not None or url is not None:
            self.disconnect(name)
        return spec

    def add_server(self, name: str, spec: dict[str, Any]) -> dict[str, Any]:
        slug = "".join(ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in str(name or "").strip().lower()).strip("_-")
        if not slug:
            raise ValueError("Server name cannot be empty.")
        reg = self.load_registry()
        transport = str(spec.get("transport") or "stdio").strip().lower()
        clean: dict[str, Any] = {
            "enabled": bool(spec.get("enabled", True)),
            "transport": transport if transport in ("stdio", "http") else "stdio",
            "category": str(spec.get("category") or "custom").strip().lower(),
            "policy_tier": str(spec.get("policy_tier") or "LOCAL_WRITE").strip().upper(),
            "description": str(spec.get("description") or "Custom MCP server").strip(),
            "env": {str(k).strip(): str(v).strip() for k, v in (spec.get("env") or {}).items() if str(k).strip()},
        }
        if clean["transport"] == "http":
            url = str(spec.get("url") or "").strip()
            if not url.startswith(("http://", "https://")):
                raise ValueError("HTTP MCP server requires a valid http:// or https:// URL.")
            clean["url"] = url
            if spec.get("headers"):
                clean["headers"] = dict(spec["headers"])
        else:
            cmd = str(spec.get("command") or "npx").strip()
            raw_args = spec.get("args") or []
            if isinstance(raw_args, str):
                raw_args = raw_args.split()
            clean["command"] = cmd
            clean["args"] = [str(a) for a in raw_args if str(a).strip()]
        reg[slug] = clean
        self.save_registry(reg)
        return clean

    def delete_server(self, name: str) -> bool:
        reg = self.load_registry()
        if name not in reg:
            return False
        self.disconnect(name)
        del reg[name]
        self.save_registry(reg)
        return True

    def node_available(self) -> tuple[bool, str]:
        p = shutil.which("npx") or (shutil.which("npx.cmd") if platform.system() == "Windows" else None)
        return (True, p) if p else (False, "")


    def connect(self, server_name: str, timeout: float = 25.0) -> dict[str, Any]:
        reg = self.load_registry()
        spec = reg.get(server_name)
        if not spec:
            raise KeyError(f"Unknown MCP server '{server_name}'. Available: {', '.join(sorted(reg))}")

        env = spec.get("env") or {}
        missing = [k for k, v in env.items() if not str(v or "").strip() and not os.environ.get(k)]
        if missing:
            raise RuntimeError(
                f"MCP server '{server_name}' needs credentials in config/mcp_servers.json "
                f"(or environment variables): {', '.join(missing)}"
            )

        with self._lock:
            existing = self._sessions.get(server_name)
            if existing is not None:
                return {"server": server_name, "tools": [t.get("name") for t in existing.tools]}

            transport = str(spec.get("transport") or "stdio").strip().lower()
            if transport == "http":
                sess: _StdioSession | _HttpSession = _HttpSession(
                    server_name, str(spec.get("url") or ""), spec.get("headers") or {}
                )
            else:
                sess = _StdioSession(
                    server_name,
                    str(spec.get("command") or "npx"),
                    list(spec.get("args") or []),
                    env,
                )

        sess.start(timeout=timeout)
        with self._lock:
            self._sessions[server_name] = sess
        event_bus.publish("mcp.connected", {"server": server_name, "tools": len(sess.tools)}, source="mcp_host")
        return {
            "server": server_name,
            "server_info": sess.server_info,
            "tools": [
                {"name": t.get("name", ""), "description": str(t.get("description", ""))[:140]}
                for t in sess.tools
            ],
        }

    def disconnect(self, server_name: str) -> bool:
        with self._lock:
            sess = self._sessions.pop(server_name, None)
        if sess is None:
            return False
        sess.close()
        event_bus.publish("mcp.disconnected", {"server": server_name}, source="mcp_host")
        return True

    def list_tools(self, server_name: str) -> list[dict[str, Any]]:
        if server_name not in self._sessions:
            self.connect(server_name)
        sess = self._sessions[server_name]
        return [
            {
                "name": t.get("name", ""),
                "description": str(t.get("description", ""))[:180],
                "inputSchema": t.get("inputSchema") or {},
            }
            for t in sess.tools
        ]

    def call_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        confirmed: bool = False,
        timeout: float = 35.0,
    ) -> tuple[bool, str]:
        reg = self.load_registry()
        spec = reg.get(server_name)
        if not spec:
            return False, f"Unknown MCP server '{server_name}'."

        server_tier = str(spec.get("policy_tier") or "LOCAL_WRITE")
        pe = policy_engine.get()
        decision, tier, reason = pe.evaluate(
            f"{server_name}.{tool_name}", arguments, server_tier=server_tier, confirmed=confirmed
        )
        if decision != "ALLOW":
            pe.record(
                source="mcp",
                tool_name=f"{server_name}.{tool_name}",
                tier=tier,
                decision=decision,
                reason=reason,
                args=arguments,
                outcome="awaiting_confirmation",
            )
            return False, f"[CONFIRM_REQUIRED] {reason} Ask the user for explicit approval, then call again with confirmed=true."

        if server_name not in self._sessions:
            self.connect(server_name)

        t0 = time.monotonic()
        try:
            raw = self._sessions[server_name].call_tool(tool_name, arguments, timeout=timeout)
            text = _format_mcp_result(raw)
            ms = int((time.monotonic() - t0) * 1000)
            pe.record(
                source="mcp",
                tool_name=f"{server_name}.{tool_name}",
                tier=tier,
                decision="ALLOW",
                reason=reason,
                args=arguments,
                duration_ms=ms,
                outcome="ok",
            )
            # Social/web MCP outputs can carry untrusted external text (DMs, web pages)
            if spec.get("category") in ("social", "browser", "dev"):
                pe.note_untrusted_content(f"mcp:{server_name}")
            return True, text
        except Exception as e:
            ms = int((time.monotonic() - t0) * 1000)
            pe.record(
                source="mcp",
                tool_name=f"{server_name}.{tool_name}",
                tier=tier,
                decision="ERROR",
                reason=str(e)[:180],
                args=arguments,
                duration_ms=ms,
                outcome="failed",
            )
            return False, f"MCP call '{server_name}.{tool_name}' failed: {e}"

    def shutdown_all(self) -> None:
        with self._lock:
            items = list(self._sessions.items())
            self._sessions.clear()
        for _name, sess in items:
            try:
                sess.close()
            except Exception:
                pass


_HOST = MCPHost()
atexit.register(_HOST.shutdown_all)


def get() -> MCPHost:
    return _HOST
