"""
Power profile - switch the heavy camera / 3D / HUD plugins off for a low-RAM
machine (8 GB, no GPU) and back on again. Nothing is deleted and nothing asks
for confirmation: 'lite' disables, 'full' restores exactly what 'lite' turned off.
"""
from __future__ import annotations

PLUGIN = {
    "name": "power_profile",
    "description": (
        "Switch Jarvis between 'lite' mode (turns off the heavy camera, vision, "
        "3D and HUD plugins to save RAM and CPU) and 'full' mode (turns them back "
        "on). Use for: 'lite mode on', 'save RAM', 'my laptop is slow', "
        "'full power mode', 'power profile status'. Not for turning off a single "
        "named plugin."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "mode": {
                "type": "STRING",
                "description": "'lite', 'full' or 'status'",
            },
        },
        "required": ["mode"],
    },
}

# Tool names (verified against each plugin's PLUGIN["name"]) that are the
# biggest RAM / CPU users: webcam + mediapipe, vision models, 3D / HUD panels.
HEAVY = (
    "face_lock", "gesture_control", "pushup_counter", "vision_ultra",
    "screen_agent", "emotion_sense", "neural_mood_engine", "emotion_orchestrator",
    "brahmand_vfx", "antariksh_cinema", "planet_watch", "holo_desk", "omega_deck",
    "maheshwar_vision", "auto_pause_eyes", "ergonomic_guard", "network_radar",
    "live_panels", "mega_cyber_suite", "home_guard",
)
_NS = "power_profile"


def _cfg():
    from memory import config_manager as cm
    return cm


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        mode = str((parameters or {}).get("mode", "status")).strip().lower()
        cm = _cfg()
        stored = list(cm.get_plugin_config(_NS).get("disabled", []) or [])

        if mode == "lite":
            turned_off = list(stored)
            for name in HEAVY:
                if cm.get_plugin_enabled(name):
                    cm.save_plugin_enabled(name, False)
                    turned_off.append(name)
            turned_off = sorted(set(turned_off))
            cm.save_plugin_config(_NS, {"disabled": turned_off, "mode": "lite"})
            msg = (f"Lite mode on, sir. {len(turned_off)} heavy plugins are off "
                   f"to save RAM. Say 'full power mode' to bring them back.")
        elif mode == "full":
            for name in stored:
                cm.save_plugin_enabled(name, True)
            cm.save_plugin_config(_NS, {"disabled": [], "mode": "full"})
            msg = f"Full power mode, sir. {len(stored)} plugins are back on."
        elif mode == "status":
            cur = cm.get_plugin_config(_NS).get("mode", "full")
            msg = f"Power profile is {cur}. {len(stored)} plugins are switched off by it."
        else:
            return "Sir, the power profile can be lite, full or status."
        if player:
            try:
                player.write_log(f"JARVIS: {msg}")
            except Exception:
                pass
        return msg
    except Exception as e:
        return f"Sir, the power profile failed: {e}"
