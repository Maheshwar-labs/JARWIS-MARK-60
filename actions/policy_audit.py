"""
actions/policy_audit.py — Inspect the Zero-Trust Policy Audit Ledger & Event Bus.
"""
from __future__ import annotations

from core import event_bus, outcome, policy_engine


def audit_status(parameters: dict | None = None, player=None, **kwargs) -> str:
    p = dict(parameters or {})
    limit = max(1, min(25, int(p.get("limit") or 10)))
    pe = policy_engine.get()
    st = pe.stats()
    rows = pe.recent_audit(limit=limit)
    events = event_bus.get().recent(limit=8)
    audit_lines = [
        f"- {r['at']} [{r['source']}] {r['tool']} ({r['tier']}) -> {r['decision']} ({r['ms']}ms)"
        for r in rows
    ]
    return outcome.done(
        "audit_status",
        total_events=st["total_events"],
        gated_events=st["gated_events"],
        recent_audit="\n".join(audit_lines) or "none yet",
        bus_events=len(events),
    )


TOOL = {
    "name": "audit_status",
    "description": "Shows recent security policy decisions, MCP/tool audit logs, and system telemetry.",
    "brief": "Inspects recent security audit log and tool telemetry.",
    "tier": "extra",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "limit": {"type": "INTEGER", "description": "Number of recent audit entries (1-25, default 10)."},
        },
    },
    "handler": audit_status,
}
