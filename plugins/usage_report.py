"""
Usage report - which Jarvis tools you use most, which are slow and which fail,
read from the silent run trace (core/trace_log.py).
"""
from __future__ import annotations

PLUGIN = {
    "name": "usage_report",
    "description": (
        "Report how Jarvis's plugins have been performing: most used, slowest and "
        "failing tools. Use for: 'which tools are slow', 'what keeps failing', "
        "'usage report', 'how did my plugins do today'."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "hours": {"type": "NUMBER", "description": "Look-back window in hours (default 24)"},
        },
        "required": [],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        from core import trace_log
        hours = float((parameters or {}).get("hours") or 24)
        s = trace_log.summary(hours)
        if not s["total_runs"]:
            return f"No plugin runs recorded in the last {hours:g} hours, sir."
        parts = [f"{s['total_runs']} plugin runs in the last {hours:g} hours."]
        if s["most_used"]:
            parts.append("Most used: " + ", ".join(f"{t['name']} ({t['runs']})" for t in s["most_used"][:3]) + ".")
        if s["slowest"]:
            t = s["slowest"][0]
            parts.append(f"Slowest: {t['name']} at {t['avg_ms']:.0f} milliseconds on average.")
        if s["failing"]:
            parts.append("Failing: " + ", ".join(f"{t['name']} ({t['fails']})" for t in s["failing"][:3]) + ".")
        else:
            parts.append("Nothing crashed.")
        text = " ".join(parts)
        if player:
            try:
                lines = ["Plugin usage (last %gh)" % hours, ""]
                for t in s["most_used"]:
                    lines.append(f"{t['name']:<28} runs {t['runs']:>4}  avg {t['avg_ms']:>8.0f} ms  fails {t['fails']}")
                player.show_content("Usage report", "\n".join(lines))
            except Exception:
                pass
        return text
    except Exception as e:
        return f"Sir, the usage report failed: {e}"
