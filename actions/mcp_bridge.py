"""
actions/mcp_bridge.py — Built-in MCP Hub tool for JARVIS.

Auto-discovered by core/action_loader.py. Connects lazily on demand to any
configured MCP server (Instagram, Telegram, Discord, Playwright, GitHub,
Filesystem, Context7, Sequential Thinking) and runs tools through the
Zero-Trust Policy Engine.
"""
from __future__ import annotations

import json
from core import mcp_host, outcome


def mcp_hub(parameters: dict | None = None, player=None, **kwargs) -> str:
    p = dict(parameters or {})
    action = str(p.get("action") or "list_servers").strip().lower()
    server = str(p.get("server") or "").strip()
    tool_name = str(p.get("tool") or "").strip()
    confirmed = bool(p.get("confirmed", False))

    raw_args = p.get("arguments")
    if isinstance(raw_args, str):
        try:
            arguments = json.loads(raw_args) if raw_args.strip() else {}
        except ValueError:
            return outcome.failed("mcp_hub", "arguments must be a valid JSON object")
    elif isinstance(raw_args, dict):
        arguments = raw_args
    else:
        arguments = {}

    host = mcp_host.get()

    if action == "list_servers":
        servers = host.list_servers()
        lines = []
        for s in servers:
            state = "connected" if s["connected"] else ("ready" if not s["missing_env"] else f"needs {', '.join(s['missing_env'])}")
            lines.append(f"- {s['name']} [{s['category']}] ({state}): {s['description']}")
        return outcome.done("mcp_hub", count=len(servers), servers="\n".join(lines))

    if not server:
        return outcome.failed("mcp_hub", "specify 'server' (e.g. instagram, telegram, discord, playwright, github, context7)")

    if action == "connect":
        try:
            info = host.connect(server)
            names = [t["name"] for t in info.get("tools", [])[:25]]
            return outcome.done("mcp_hub", server=server, tools_count=len(info.get("tools", [])), sample_tools=", ".join(names))
        except Exception as e:
            return outcome.failed("mcp_hub", str(e), server=server)

    if action == "disconnect":
        ok = host.disconnect(server)
        return outcome.done("mcp_hub", server=server, disconnected=ok)

    if action == "list_tools":
        try:
            tools = host.list_tools(server)
            lines = [f"- {t['name']}: {t['description']}" for t in tools[:35]]
            return outcome.done("mcp_hub", server=server, count=len(tools), tools="\n".join(lines))
        except Exception as e:
            return outcome.failed("mcp_hub", str(e), server=server)

    if action == "call":
        if not tool_name:
            return outcome.failed("mcp_hub", "specify 'tool' name to call (use action='list_tools' first if unsure)", server=server)
        ok, text = host.call_tool(server, tool_name, arguments, confirmed=confirmed)
        if not ok:
            if text.startswith("[CONFIRM_REQUIRED]"):
                return outcome.ask("mcp_hub", text.replace("[CONFIRM_REQUIRED]", "").strip(), server=server, tool=tool_name)
            return outcome.failed("mcp_hub", text, server=server, tool=tool_name)
        return outcome.done("mcp_hub", server=server, tool=tool_name) + "\n" + outcome.untrusted(f"mcp:{server}", text)

    return outcome.failed("mcp_hub", f"unknown action '{action}' (use list_servers | connect | list_tools | call | disconnect)")


TOOL = {
    "name": "mcp_hub",
    "description": (
        "Connects to and invokes external Model Context Protocol (MCP) servers on demand: "
        "instagram (DMs, feed, profile, posts), telegram (personal chats, unread messages, replies), "
        "discord (messages, channels, threads), playwright (browser automation), github, filesystem, "
        "context7 (live coding docs), and sequential_thinking. "
        "Workflow: use action='list_servers' to see available servers; action='list_tools' with "
        "server='<name>' to inspect its exact tools; action='call' with server='<name>', tool='<tool>', "
        "and arguments={...} to run a tool. Outbound social sends (Instagram/Telegram/Discord) require "
        "the user's explicit confirmation first (then pass confirmed=true)."
    ),
    "brief": "MCP server hub for Instagram, Telegram, Discord, Playwright, GitHub, Context7, and more.",
    "tier": "core",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["list_servers", "connect", "list_tools", "call", "disconnect"],
                "description": "list_servers | connect | list_tools | call | disconnect",
            },
            "server": {
                "type": "STRING",
                "description": "Server name from config/mcp_servers.json (e.g. instagram, telegram, discord, playwright, github, context7)",
            },
            "tool": {
                "type": "STRING",
                "description": "Exact MCP tool name for action='call'",
            },
            "arguments": {
                "type": "OBJECT",
                "description": "Tool arguments object for action='call'",
            },
            "confirmed": {
                "type": "BOOLEAN",
                "description": "Set true ONLY after the user explicitly approved an outbound social/destructive action.",
            },
        },
        "required": ["action"],
    },
    "handler": mcp_hub,
}
