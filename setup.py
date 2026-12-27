"""
MARK LIV / MAYA AI — Cross-Platform Auto-Wired Master Setup & Health Check (v5.6).
Auto-wired on: 2026-12-16 21:31

Supports Windows (primary), macOS, and Linux automatically:
  python setup.py                -> Full OS + hardware-aware install (core + OS native + auto-fitted optional pkgs + Playwright + FFmpeg)
  python setup.py --all-optional -> Attempt ALL optional/heavy packages regardless of RAM (best-effort per package)
  python setup.py --check        -> Fast cross-platform audit & verification only (no downloads)
  python setup.py --check      -> Backup setup.py and re-wire any newly added files/packages
"""
from __future__ import annotations

import ast
import importlib
import importlib.util
import platform
import shutil
import stat
import subprocess
import sys
import warnings
from pathlib import Path

OS = platform.system()  # "Windows" | "Darwin" | "Linux"
HERE = Path(__file__).resolve().parent

MIN_PY = (3, 11)
MAX_PY = (3, 13)

SKIP_DIRS = {
    ".venv", "venv", "env", "__pycache__", ".git", "backups",
    "build", "dist", "node_modules", "browser_use", "pw_client",
}

# 1. Cross-platform required packages (Windows + macOS + Linux)
COMMON_PACKAGES = [   'av',
    'babel',
    'beautifulsoup4',
    'browser_use',
    'certifi',
    'cryptography',
    'ddgs',
    'discord',
    'duckduckgo-search',
    'edge-tts',
    'fastapi',
    'faster-whisper',
    'google-api-python-client',
    'google-genai',
    'google_auth_httplib2',
    'google_auth_oauthlib',
    'gtts',
    'httplib2',
    'httpx',
    'instagrapi',
    'kasa',
    'matplotlib',
    'mediapipe',
    'mss',
    'numpy',
    'nvidia-ml-py',
    'opencv-python',
    'openpyxl',
    'openwakeword',
    'paho',
    'pandas',
    'pdfplumber',
    'phonenumbers',
    'Pillow',
    'playwright',
    'plyer',
    'psutil',
    'py-tgcalls',
    'py3langid',
    'pyaudio',
    'pyautogui',
    'pydantic-ai',
    'pyfiglet',
    'PyPDF2',
    'pyperclip',
    'PyQt6',
    'python-docx',
    'python-pptx',
    'pywinauto',
    'pywinctl',
    'PyYAML',
    'qrcode',
    'reportlab',
    'requests',
    'resemblyzer',
    'send2trash',
    'sgp4',
    'silero_vad',
    'sounddevice',
    'SpeechRecognition',
    'speedtest',
    'telethon',
    'tinytuya',
    'tzfpy',
    'uvicorn',
    'websockets',
    'wmi',
    'youtube_transcript_api',
    'yt-dlp',
    'zeroconf']

# 2. OS-specific native packages (Windows gets full priority native suite)
OS_SPECIFIC_PACKAGES = {   'Darwin': [   'pyobjc-framework-ApplicationServices',
                  'pyobjc-framework-Cocoa',
                  'pyobjc-framework-Quartz'],
    'Linux': ['jeepney', 'python-xlib', 'SecretStorage'],
    'Windows': [   'comtypes',
                   'pycaw',
                   'pygetwindow',
                   'pywin32',
                   'screen-brightness-control',
                   'uiautomation']}

# 3. Optional / heavy packages — ALL wired here; auto-fitted per machine RAM/OS (best-effort, never crashes setup)
#    Format: (pip_package_name, min_ram_gb, description)
OPTIONAL_PACKAGES = [   ('piper-tts', 4.0, 'Offline neural TTS engine (piper-tts)'),
    ('pydub', 4.0, 'Audio format helper (+ audioop-lts on Py 3.13+)'),
    ('rapidocr-onnxruntime', 6.0, 'Lightweight ONNX OCR fallback'),
    ('PySide6', 8.0, 'Alternate Qt6 GUI bindings'),
    ('shiboken6', 8.0, 'PySide6 C++ runtime binding'),
    ('paddleocr', 12.0, 'Heavy local OCR engine (auto-enabled on 12GB+ RAM PCs)')]

# 4. System-level package manager packages (non-PyPI)
LINUX_SYSTEM_PACKAGES = [
    "python3-pyatspi",
    "wmctrl",
    "xdg-utils",
    "pulseaudio-utils",
    "brightnessctl",
    "ffmpeg",
]

# 5. Complete auto-wired project file inventory
WIRED_PROJECT_FILES = {   'Root Scripts': [   'jarvis_brain_worker.py',
                        'jarvis_call_bridge.py',
                        'llm_client.py',
                        'main.py',
                        'or_client.py',
                        'tools/discord_bot.py',
                        'tools/enroll_owner_voice.py',
                        'ui.py'],
    'actions/': [   'actions/attention_monitor.py',
                    'actions/auto_heal_engine.py',
                    'actions/background_monitor.py',
                    'actions/background_tasks.py',
                    'actions/browser_control.py',
                    'actions/calendar_scheduler.py',
                    'actions/call_assistant.py',
                    'actions/calorie_counter.py',
                    'actions/circuit_assembler.py',
                    'actions/claude_code_bridge.py',
                    'actions/clipboard_processor.py',
                    'actions/code_helper.py',
                    'actions/computer_control.py',
                    'actions/computer_settings.py',
                    'actions/daily_briefing.py',
                    'actions/desktop.py',
                    'actions/desktop_organizer_mcp.py',
                    'actions/dev_agent.py',
                    'actions/docx_tools.py',
                    'actions/file_controller.py',
                    'actions/file_processor.py',
                    'actions/flight_finder.py',
                    'actions/game_sentinel.py',
                    'actions/game_updater.py',
                    'actions/geospatial_globe.py',
                    'actions/google_workspace.py',
                    'actions/google_workspace_mcp.py',
                    'actions/image_generator.py',
                    'actions/instagram_chat.py',
                    'actions/instagram_mcp.py',
                    'actions/jarvis_connect.py',
                    'actions/jarvis_dev_agent.py',
                    'actions/jarvis_features_hub.py',
                    'actions/mcp_bridge.py',
                    'actions/meeting_assistant.py',
                    'actions/mobile_autopilot.py',
                    'actions/net_sentinel.py',
                    'actions/office_builder.py',
                    'actions/office_generator.py',
                    'actions/open_app.py',
                    'actions/osint_hub.py',
                    'actions/pdf_tools.py',
                    'actions/playwright_mcp_client.py',
                    'actions/policy_audit.py',
                    'actions/ppt_template_workflow.py',
                    'actions/presence.py',
                    'actions/proactive.py',
                    'actions/pushup_counter.py',
                    'actions/rea_mcp_client.py',
                    'actions/recall_conversation.py',
                    'actions/reminder.py',
                    'actions/reverse_engineer.py',
                    'actions/routines.py',
                    'actions/screen_processor.py',
                    'actions/send_message.py',
                    'actions/spotify_controller.py',
                    'actions/study_controller.py',
                    'actions/study_flashcard.py',
                    'actions/study_guard.py',
                    'actions/study_mindmap.py',
                    'actions/study_quiz.py',
                    'actions/study_solver.py',
                    'actions/system_diagnostics_mcp.py',
                    'actions/system_manager.py',
                    'actions/system_monitor.py',
                    'actions/test_action.py',
                    'actions/unlock_device.py',
                    'actions/upload_video.py',
                    'actions/video_player.py',
                    'actions/weather_report.py',
                    'actions/web_search.py',
                    'actions/window_control.py',
                    'actions/youtube_video.py'],
    'core/': [   'core/_clap_tests.py',
                 'core/_mark59_tests.py',
                 'core/_mark60_tests.py',
                 'core/_smoke_harness.py',
                 'core/action_loader.py',
                 'core/anticipatory_watcher.py',
                 'core/appidentity.py',
                 'core/audio_devices.py',
                 'core/autonomous_caller.py',
                 'core/avatar.py',
                 'core/avatar_mesh.py',
                 'core/boot_sentry.py',
                 'core/briefing.py',
                 'core/cameras.py',
                 'core/circuit_hud.py',
                 'core/clap.py',
                 'core/clap_ipc.py',
                 'core/claude_tools.py',
                 'core/clipboard_sentry.py',
                 'core/cloud.py',
                 'core/code_checks.py',
                 'core/confirm.py',
                 'core/device_location.py',
                 'core/dual_engine_router.py',
                 'core/dynamic_registry.py',
                 'core/echo.py',
                 'core/edition.py',
                 'core/embedded_browser.py',
                 'core/event_bus.py',
                 'core/execution_reflection.py',
                 'core/flowstate.py',
                 'core/game_sentinel.py',
                 'core/gemini.py',
                 'core/gesture_utils.py',
                 'core/globe_window.py',
                 'core/hardware_profiler.py',
                 'core/hotkey.py',
                 'core/i18n.py',
                 'core/identity.py',
                 'core/inputlock.py',
                 'core/installed_apps.py',
                 'core/intent_dispatcher.py',
                 'core/language.py',
                 'core/lazyimport.py',
                 'core/learned_rules.py',
                 'core/live_mic_gate.py',
                 'core/live_voice_engine.py',
                 'core/local_brain.py',
                 'core/mcp_host.py',
                 'core/mcp_manager.py',
                 'core/mem_reduct.py',
                 'core/memory_cortex.py',
                 'core/model_router.py',
                 'core/net_sentinel.py',
                 'core/omega_dsp.py',
                 'core/omega_profile.py',
                 'core/omega_voice.py',
                 'core/omni_planner.py',
                 'core/openpages.py',
                 'core/osint_engine.py',
                 'core/oskey.py',
                 'core/outcome.py',
                 'core/paths.py',
                 'core/phonegate.py',
                 'core/platform_support.py',
                 'core/plugin_loader.py',
                 'core/policy_engine.py',
                 'core/presence.py',
                 'core/protocols.py',
                 'core/pw_api_client.py',
                 'core/pw_browser_agent.py',
                 'core/pw_cdp_bridge.py',
                 'core/qt/QtCore.py',
                 'core/qt/QtGui.py',
                 'core/qt/QtMultimedia.py',
                 'core/qt/QtMultimediaWidgets.py',
                 'core/qt/QtNetwork.py',
                 'core/qt/QtOpenGL.py',
                 'core/qt/QtWidgets.py',
                 'core/radar_hud.py',
                 'core/region.py',
                 'core/repw_tracker.py',
                 'core/routines/desktop.py',
                 'core/routines/engine.py',
                 'core/routines/rules.py',
                 'core/safe_sandbox.py',
                 'core/screenact.py',
                 'core/screenview.py',
                 'core/secretstore.py',
                 'core/semantic_study_judge.py',
                 'core/sensorium.py',
                 'core/sensors.py',
                 'core/service.py',
                 'core/shopping_agent.py',
                 'core/situation.py',
                 'core/skill_crucible.py',
                 'core/skill_discovery.py',
                 'core/skill_forge.py',
                 'core/skills_engine.py',
                 'core/smart_launcher.py',
                 'core/space_cleaner.py',
                 'core/space_cleaner_hud.py',
                 'core/speech_languages.py',
                 'core/study_canvas.py',
                 'core/study_guard.py',
                 'core/study_telemetry.py',
                 'core/subagent_orchestrator.py',
                 'core/tasks/agents.py',
                 'core/tasks/brain.py',
                 'core/tasks/desktop.py',
                 'core/tasks/engine.py',
                 'core/tasks/gateway.py',
                 'core/tasks/research.py',
                 'core/tasks/router.py',
                 'core/tasks/store.py',
                 'core/tasks/tools.py',
                 'core/tasks/web.py',
                 'core/tls.py',
                 'core/trace_log.py',
                 'core/turn_intelligence.py',
                 'core/uia/controls.py',
                 'core/uia/core.py',
                 'core/uia/enums.py',
                 'core/uia/events.py',
                 'core/uia/exceptions.py',
                 'core/uia/patterns.py',
                 'core/undo.py',
                 'core/updater.py',
                 'core/updater_ota.py',
                 'core/user_dirs.py',
                 'core/user_paths.py',
                 'core/v13_omega_engine.py',
                 'core/viseme.py',
                 'core/voice_dsp.py',
                 'core/voice_lock_vad.py',
                 'core/wake_word.py',
                 'core/weather_met.py',
                 'core/welcome_voice.py',
                 'core/window_context.py',
                 'core/writing.py'],
    'dashboard/': ['dashboard/server.py'],
    'features/': [   'features/check_current_stock_prices.py',
                     'features/crypto_live_price.py',
                     'features/flowstate.py',
                     'features/internet_speed_test.py',
                     'features/live_cricket_scores.py',
                     'features/market_analysis.py',
                     'features/net_sentinel.py',
                     'features/spotify_mcp.py',
                     'features/tracks_international_space_station.py'],
    'gui/': [   'gui/api_config_overlay.py',
                'gui/boot.py',
                'gui/brain_core.py',
                'gui/custom_holo.py',
                'gui/fx.py',
                'gui/gemini_key_vault.py',
                'gui/hud.py',
                'gui/humanoid.py',
                'gui/intro.py',
                'gui/jarvis_air_pro.py',
                'gui/jarvis_circle_ask.py',
                'gui/jarvis_gestures.py',
                'gui/jarvis_head_mode.py',
                'gui/jarvis_reticle.py',
                'gui/key_fallback.py',
                'gui/lock_screen.py',
                'gui/look.py',
                'gui/mcp_panel.py',
                'gui/metrics.py',
                'gui/nova.py',
                'gui/oracle.py',
                'gui/overlays.py',
                'gui/photo.py',
                'gui/providers_panel.py',
                'gui/quantum.py',
                'gui/reactor.py',
                'gui/stark.py',
                'gui/style.py',
                'gui/sun.py',
                'gui/telegram_call_overlay.py',
                'gui/theme.py',
                'gui/widgets.py',
                'gui/window.py'],
    'jarvis/': [   'jarvis/controller.py',
                   'jarvis/core/config.py',
                   'jarvis/core/sensor_frame.py',
                   'jarvis/filters/kinematics.py',
                   'jarvis/filters/one_euro.py',
                   'jarvis/fusion/pointer_fsm.py',
                   'jarvis/fusion/ui_magnet.py',
                   'jarvis/hud/radial_menu.py',
                   'jarvis/hud/radial_overlay.py',
                   'jarvis/hud/reticle.py',
                   'jarvis/hud/win32_flags.py',
                   'jarvis/io/inject.py'],
    'jarvis_connect/': [   'jarvis_connect/gateway/authentication.py',
                           'jarvis_connect/gateway/capability_manager.py',
                           'jarvis_connect/gateway/command_router.py',
                           'jarvis_connect/gateway/device_manager.py',
                           'jarvis_connect/gateway/discovery.py',
                           'jarvis_connect/gateway/mobile_portal.py',
                           'jarvis_connect/gateway/models.py',
                           'jarvis_connect/gateway/pairing.py',
                           'jarvis_connect/gateway/protocol.py',
                           'jarvis_connect/gateway/server.py',
                           'jarvis_connect/gateway/websocket.py',
                           'jarvis_connect/service.py'],
    'memory/': [   'memory/config_manager.py',
                   'memory/conversations.py',
                   'memory/memory_manager.py',
                   'memory/study_cache.py'],
    'plugins/': [   'plugins/_brahmand_research.py',
                    'plugins/_brahmand_vault.py',
                    'plugins/_build_diagram.py',
                    'plugins/_cyber_sentinel_checks.py',
                    'plugins/_cyber_sentinel_core.py',
                    'plugins/_disk_map_core.py',
                    'plugins/_electricity_cost_panel.py',
                    'plugins/_emotion_neural_core.py',
                    'plugins/_face_lock_core.py',
                    'plugins/_gods_eye_knowledge.py',
                    'plugins/_google_core.py',
                    'plugins/_gui_verifier.py',
                    'plugins/_hands.py',
                    'plugins/_holo_desk_core.py',
                    'plugins/_holodex_vfx.py',
                    'plugins/_holodex_window.py',
                    'plugins/_jarvis_api_fallback.py',
                    'plugins/_jarvis_unified_core.py',
                    'plugins/_lens_art.py',
                    'plugins/_lens_check.py',
                    'plugins/_lens_core.py',
                    'plugins/_lens_dock.py',
                    'plugins/_lens_holo.py',
                    'plugins/_live_panels_core.py',
                    'plugins/_mcp_core.py',
                    'plugins/_mega_extra_catalog.py',
                    'plugins/_mega_inspection_catalog.py',
                    'plugins/_mega_osint_catalog.py',
                    'plugins/_network_radar_panel.py',
                    'plugins/_nexus_core.py',
                    'plugins/_nexus_show.py',
                    'plugins/_nexus_store_fix.py',
                    'plugins/_nexus_think.py',
                    'plugins/_planet_hands.py',
                    'plugins/_planet_live.py',
                    'plugins/_planet_view.py',
                    'plugins/_printer_core.py',
                    'plugins/_screen_agent.py',
                    'plugins/_screen_eyes.py',
                    'plugins/_screen_loop.py',
                    'plugins/_shop_extract.py',
                    'plugins/_telegram_ops.py',
                    'plugins/_template.py',
                    'plugins/_video_core.py',
                    'plugins/_whatsapp_core.py',
                    'plugins/antariksh_cinema.py',
                    'plugins/arc_reactor_os.py',
                    'plugins/audio_ripper.py',
                    'plugins/auto_pause_eyes.py',
                    'plugins/barf_memory.py',
                    'plugins/brahmand_vfx.py',
                    'plugins/build_guide.py',
                    'plugins/calendar_control.py',
                    'plugins/cerebro_search.py',
                    'plugins/cloud_agent.py',
                    'plugins/connected_apps.py',
                    'plugins/cosmos_journey.py',
                    'plugins/cyber_sentinel.py',
                    'plugins/deep_coder_agent.py',
                    'plugins/disk_map.py',
                    'plugins/document_review.py',
                    'plugins/dume_workshop.py',
                    'plugins/edith_recon.py',
                    'plugins/emotion_master_orchestrator.py',
                    'plugins/emotion_sense_plugin.py',
                    'plugins/emotional_memory_vault.py',
                    'plugins/empathy_response_modulator.py',
                    'plugins/ergonomic_guard.py',
                    'plugins/event_countdown.py',
                    'plugins/excel_writer.py',
                    'plugins/face_lock.py',
                    'plugins/file_access.py',
                    'plugins/file_navigator.py',
                    'plugins/gesture_control.py',
                    'plugins/github_sentinel.py',
                    'plugins/gmail_control.py',
                    'plugins/gods_eye_launcher.py',
                    'plugins/hermes_skill_capability_check.py',
                    'plugins/holo_desk.py',
                    'plugins/holodex_hub.py',
                    'plugins/home_assistant.py',
                    'plugins/home_guard.py',
                    'plugins/human_personality_core.py',
                    'plugins/infinity_gauntlet.py',
                    'plugins/karen_suit.py',
                    'plugins/kimoyo_beads.py',
                    'plugins/live_panels.py',
                    'plugins/live_web_builder.py',
                    'plugins/maheshwar_vision.py',
                    'plugins/mcp_bridge.py',
                    'plugins/media_downloader.py',
                    'plugins/mega_cyber_suite.py',
                    'plugins/netradar.py',
                    'plugins/network_radar.py',
                    'plugins/neural_mood_engine.py',
                    'plugins/nexus.py',
                    'plugins/obsidian_brain.py',
                    'plugins/obsidian_vault.py',
                    'plugins/omega_deck.py',
                    'plugins/omnichannel_hub.py',
                    'plugins/open_jarvis_engine_helper.py',
                    'plugins/openclaw_skill_bridge.py',
                    'plugins/osint_scout.py',
                    'plugins/paper_trading.py',
                    'plugins/pc_electricity_cost.py',
                    'plugins/phoneinfoga_osint.py',
                    'plugins/planet_watch.py',
                    'plugins/pomodoro.py',
                    'plugins/power_profile.py',
                    'plugins/printer_control.py',
                    'plugins/pw_control.py',
                    'plugins/pym_particles.py',
                    'plugins/quiz.py',
                    'plugins/screen_agent.py',
                    'plugins/screen_lens.py',
                    'plugins/shield_insight.py',
                    'plugins/shop_assistant.py',
                    'plugins/shopping_list.py',
                    'plugins/sling_ring.py',
                    'plugins/social_vibe_mirror.py',
                    'plugins/soul.py',
                    'plugins/spaced_repetition.py',
                    'plugins/stark_core.py',
                    'plugins/stark_protocols.py',
                    'plugins/stark_vision.py',
                    'plugins/study_mentor.py',
                    'plugins/study_protocol.py',
                    'plugins/telegram_remote.py',
                    'plugins/temp_cleaner.py',
                    'plugins/time_ledger.py',
                    'plugins/trace_optimizer.py',
                    'plugins/tva_tempad.py',
                    'plugins/usage_report.py',
                    'plugins/video_summarizer.py',
                    'plugins/vision_ultra.py',
                    'plugins/water_reminder.py',
                    'plugins/whatsapp_call.py',
                    'plugins/whatsapp_guard.py',
                    'plugins/windows_advanced.py',
                    'plugins/yara_scanner.py',
                    'plugins/youtube_control.py'],
    'providers/': [   'providers/_tests.py',
                      'providers/audio.py',
                      'providers/base.py',
                      'providers/engine_pipeline.py',
                      'providers/llm_openai.py',
                      'providers/registry.py',
                      'providers/schema.py',
                      'providers/stt_whisper.py',
                      'providers/tts_elevenlabs.py',
                      'providers/tts_piper.py',
                      'providers/tts_system.py'],
    'smart_home/': [   'smart_home/providers/base.py',
                       'smart_home/providers/builtin.py',
                       'smart_home/service.py',
                       'smart_home/smart_device_manager.py',
                       'smart_home/storage.py'],
    'tests/': [   'tests/test_live_mic_gate.py',
                  'tests/test_pro_engine.py',
                  'tests/test_pw_ultimate.py',
                  'tests/test_voicelock_v3.py',
                  'tests/verify_agents_pack.py'],
    'tools/': [   'tools/ci_check.py',
                  'tools/discord_bot.py',
                  'tools/enroll_owner_voice.py',
                  'tools/live_mic_diagnose.py',
                  'tools/make_release.py',
                  'tools/omega_test_suite.py',
                  'tools/quantum_preview.py',
                  'tools/stark_preview.py',
                  'tools/sun_preview.py',
                  'tools/test_window_control.py',
                  'tools/v13_live_mic_check.py',
                  'tools/v13_omega_benchmark.py']}

# 6. OS-specific launcher scripts
OS_LAUNCHER_FILES = {   'Darwin': ['installer/install.sh', 'installer/uninstall.sh', 'launch_pw_chrome.sh'],
    'Linux': ['installer/install.sh', 'installer/uninstall.sh', 'launch_pw_chrome.sh'],
    'Windows': [   'CHECK_CLIPBOARD_CULPRIT.bat',
                   'FIX_DARK_SCROLL_WINDOWS.bat',
                   'INSTALL_GESTURE_LINK_WINDOWS.bat',
                   'INSTALL_SCROLL_WINDOWS.bat',
                   'INSTALL_STUDY_PROTOCOL_V5.bat',
                   'INSTALL_WINDOWS.bat',
                   'LAUNCH_PW_CHROME.bat',
                   'START_BACKGROUND.bat',
                   'STOP_LAUNCHER.bat',
                   'TEST_LIVE.bat',
                   'jarvis-connect-android/gradlew.bat']}

IMPORT_TO_PIP = {   'AppKit': 'pyobjc-framework-Cocoa',
    'ApplicationServices': 'pyobjc-framework-ApplicationServices',
    'Crypto': 'pycryptodome',
    'Foundation': 'pyobjc-framework-Cocoa',
    'PIL': 'Pillow',
    'PySide6': 'PySide6',
    'Quartz': 'pyobjc-framework-Quartz',
    'Xlib': 'python-xlib',
    'bs4': 'beautifulsoup4',
    'cv2': 'opencv-python',
    'dateutil': 'python-dateutil',
    'dns': 'dnspython',
    'docx': 'python-docx',
    'dotenv': 'python-dotenv',
    'duckduckgo_search': 'duckduckgo-search',
    'edge_tts': 'edge-tts',
    'faster_whisper': 'faster-whisper',
    'fitz': 'PyMuPDF',
    'google': 'google-genai',
    'googleapiclient': 'google-api-python-client',
    'jeepney': 'jeepney',
    'jwt': 'PyJWT',
    'nacl': 'PyNaCl',
    'objc': 'pyobjc-framework-Cocoa',
    'paddleocr': 'paddleocr',
    'piper': 'piper-tts',
    'pptx': 'python-pptx',
    'pydantic_ai': 'pydantic-ai',
    'pydub': 'pydub',
    'pynvml': 'nvidia-ml-py',
    'pytgcalls': 'py-tgcalls',
    'pythoncom': 'pywin32',
    'pywintypes': 'pywin32',
    'rapidocr_onnxruntime': 'rapidocr-onnxruntime',
    'screen_brightness_control': 'screen-brightness-control',
    'secretstorage': 'SecretStorage',
    'serial': 'pyserial',
    'shiboken6': 'shiboken6',
    'sklearn': 'scikit-learn',
    'speech_recognition': 'SpeechRecognition',
    'telegram': 'python-telegram-bot',
    'usb': 'pyusb',
    'win32api': 'pywin32',
    'win32clipboard': 'pywin32',
    'win32com': 'pywin32',
    'win32con': 'pywin32',
    'win32gui': 'pywin32',
    'win32process': 'pywin32',
    'win32service': 'pywin32',
    'yaml': 'PyYAML',
    'yt_dlp': 'yt-dlp'}

OS_EXCLUSIVE_IMPORTS = {   'Darwin': ['AppKit', 'ApplicationServices', 'Foundation', 'Quartz', 'objc'],
    'Linux': ['Xlib', 'jeepney', 'pyatspi', 'secretstorage'],
    'Windows': [   'comtypes',
                   'msvcrt',
                   'pycaw',
                   'pygetwindow',
                   'pythoncom',
                   'pywintypes',
                   'screen_brightness_control',
                   'uiautomation',
                   'win32api',
                   'win32clipboard',
                   'win32com',
                   'win32con',
                   'win32gui',
                   'win32process',
                   'win32service',
                   'winreg',
                   'winsound']}

OPTIONAL_IMPORTS = set([   'PySide6',
    'chromadb',
    'easyocr',
    'paddleocr',
    'piper',
    'pydub',
    'rapidocr_onnxruntime',
    'shiboken6',
    'torch',
    'torchvision',
    'transformers',
    'whisper'])


def _run(label: str, args: list[str]) -> None:
    print(f"\n▶ {label}")
    subprocess.run(args, check=True)


def _system_ram_gb() -> float:
    """Return total system RAM in GB (cross-platform, zero hard dependencies)."""
    try:
        import psutil
        return round(psutil.virtual_memory().total / (1024 ** 3), 1)
    except Exception:
        pass
    try:
        if OS == "Windows":
            import ctypes
            class _MEM(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            m = _MEM()
            m.dwLength = ctypes.sizeof(_MEM)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return round(m.ullTotalPhys / (1024 ** 3), 1)
        elif OS == "Linux":
            for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / (1024 ** 2), 1)
        elif OS == "Darwin":
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip()
            return round(int(out) / (1024 ** 3), 1)
    except Exception:
        pass
    return 8.0


def _free_disk_gb() -> float:
    try:
        return round(shutil.disk_usage(HERE).free / (1024 ** 3), 1)
    except Exception:
        return 10.0


def _check_python() -> None:
    v = sys.version_info[:2]
    if v > MAX_PY:
        print(f"\n⚠️  Python {v[0]}.{v[1]} is newer than tested {MAX_PY[0]}.{MAX_PY[1]}. Continuing...")
        return
    if v < MIN_PY:
        print(f"\n❌ Python {v[0]}.{v[1]} detected — requires Python {MIN_PY[0]}.{MIN_PY[1]}+.")
        sys.exit(1)


def _install_optional_packages(force_all: bool = False) -> None:
    """Install wired optional/heavy packages one-by-one based on system RAM/disk & wheel availability."""
    if not OPTIONAL_PACKAGES:
        return
    ram_gb = _system_ram_gb()
    disk_gb = _free_disk_gb()
    print(f"\n▶ Checking {len(OPTIONAL_PACKAGES)} wired optional/heavy package(s) [RAM: {ram_gb} GB | Free Disk: {disk_gb} GB]...")

    for pkg, min_ram, desc in OPTIONAL_PACKAGES:
        if not force_all and ram_gb < min_ram:
            print(f"   ⏭️  Skipped {pkg} ({desc}) — needs >= {min_ram} GB RAM (detected {ram_gb} GB; use --all-optional to force).")
            continue
        if not force_all and disk_gb < 3.0:
            print(f"   ⏭️  Skipped {pkg} — low free disk ({disk_gb} GB).")
            continue

        install_list = [pkg]
        if pkg == "pydub" and sys.version_info >= (3, 13):
            install_list.append("audioop-lts")

        try:
            res = subprocess.run(
                [sys.executable, "-m", "pip", "install", "--prefer-binary", *install_list],
                capture_output=True,
                text=True,
            )
            if res.returncode == 0:
                print(f"   ✅ Installed/Ready: {', '.join(install_list)} ({desc})")
            else:
                print(f"   ℹ️  Skipped on this system: {pkg} (no compatible wheel/build on {OS} Py{sys.version_info[0]}.{sys.version_info[1]})")
        except Exception as e:
            print(f"   ℹ️  Skipped {pkg}: {e}")


def _scan_imports_status() -> tuple[list[str], list[str], list[str], list[str]]:
    """Return (missing_required_this_os, installed_optional, missing_optional, other_os_wired)."""
    std = set(sys.stdlib_module_names)
    local: set[str] = set()
    py_files: list[Path] = []
    for p in HERE.rglob("*.py"):
        if any(part in SKIP_DIRS for part in p.relative_to(HERE).parts):
            continue
        py_files.append(p)
        local.add(p.stem)
    for d in HERE.iterdir():
        if d.is_dir() and d.name not in SKIP_DIRS:
            local.add(d.name)

    other_os: set[str] = set()
    for os_name, mods in OS_EXCLUSIVE_IMPORTS.items():
        if os_name != OS:
            other_os.update(mods)

    imps: set[str] = set()
    for f in py_files:
        if f.name in ("setup.py", "setup.py --check"):
            continue
        try:
            tree = ast.parse(f.read_text(encoding="utf-8-sig", errors="ignore"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                imps.add(node.module.split(".")[0])
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    imps.add(alias.name.split(".")[0])

    third = sorted(m for m in imps if m not in std and m not in local and not m.startswith("_"))
    req_missing: list[str] = []
    opt_installed: list[str] = []
    opt_missing: list[str] = []
    other_os_wired: list[str] = []

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for m in third:
            if m in other_os or m == "pyatspi":
                other_os_wired.append(m)
                continue
            try:
                spec = importlib.util.find_spec(m)
            except Exception:
                spec = None
            if m in OPTIONAL_IMPORTS:
                if spec is None:
                    opt_missing.append(m)
                else:
                    opt_installed.append(m)
            elif spec is None:
                req_missing.append(m)
    return req_missing, opt_installed, opt_missing, other_os_wired


def _ensure_ffmpeg(install_if_missing: bool = True) -> None:
    if shutil.which("ffmpeg"):
        print("✅ FFmpeg: READY (cross-platform PW HLS downloads enabled).")
        return
    if install_if_missing:
        if OS == "Windows" and shutil.which("winget"):
            try:
                _run("Installing FFmpeg via winget...", ["winget", "install", "--id", "Gyan.FFmpeg", "-e", "--silent"])
                if shutil.which("ffmpeg"):
                    print("✅ FFmpeg installed & ready.")
                    return
            except Exception as e:
                print(f"⚠️  FFmpeg winget install skipped: {e}")
        elif OS == "Darwin" and shutil.which("brew"):
            try:
                _run("Installing FFmpeg via Homebrew...", ["brew", "install", "ffmpeg"])
                if shutil.which("ffmpeg"):
                    print("✅ FFmpeg installed & ready.")
                    return
            except Exception as e:
                print(f"⚠️  FFmpeg brew install skipped: {e}")
    hint = {
        "Windows": "winget install --id Gyan.FFmpeg -e",
        "Darwin": "brew install ffmpeg",
        "Linux": "sudo apt install -y ffmpeg   # (or dnf/pacman equivalent)",
    }.get(OS, "Install ffmpeg via your package manager")
    print(f"⚠️  FFmpeg not in PATH. Install with: {hint}")


def _verify_all() -> None:
    """Verify all wired files, OS launchers, PW v5.4 hotfixes, E2E tests, plugin loader, and imports."""
    (HERE / "config").mkdir(parents=True, exist_ok=True)
    desk = Path.home() / "Desktop"
    base_dl = desk if desk.exists() else Path.home()
    for d in (base_dl / "PW_Downloads", base_dl / "PW_Slides"):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    sh_launcher = HERE / "launch_pw_chrome.sh"
    if OS != "Windows" and sh_launcher.exists():
        try:
            sh_launcher.chmod(sh_launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except Exception:
            pass

    face = HERE / "core" / "face_model.obj"
    if not face.exists() or face.stat().st_size < 4096:
        print("⚠️  core/face_model.obj missing/truncated (avatar will use glowing core fallback).")

    total_wired = 0
    total_missing = 0
    for group, files in WIRED_PROJECT_FILES.items():
        total_wired += len(files)
        missing = [rel for rel in files if not (HERE / rel).exists()]
        total_missing += len(missing)
        if missing:
            print(f"⚠️  {group} missing ({len(missing)}/{len(files)}): {', '.join(missing[:5])}")
        else:
            print(f"✅ {group}: {len(files)}/{len(files)} wired files verified.")

    os_files = OS_LAUNCHER_FILES.get(OS, [])
    missing_os = [rel for rel in os_files if not (HERE / rel).exists()]
    if missing_os:
        print(f"⚠️  {OS} Launchers missing: {', '.join(missing_os)}")
    elif os_files:
        print(f"✅ {OS} Launchers: {len(os_files)}/{len(os_files)} verified ({', '.join(os_files)}).")

    known_set = {f for files in WIRED_PROJECT_FILES.values() for f in files}
    new_unwired = []
    for p in HERE.rglob("*.py"):
        if any(part in SKIP_DIRS for part in p.relative_to(HERE).parts):
            continue
        rel = p.relative_to(HERE).as_posix()
        if p.name in ("__init__.py", "setup.py", "setup.py --check") or p.name.endswith(".bak"):
            continue
        if rel not in known_set:
            new_unwired.append(rel)
    if new_unwired:
        print(f"ℹ️  {len(new_unwired)} new unwired file(s) — run `python setup.py --check`: {', '.join(new_unwired[:6])}")
    else:
        print(f"✅ Full Repo Wiring: 100% ({total_wired - total_missing}/{total_wired} files wired & present).")

    cdp_file = HERE / "core" / "pw_cdp_bridge.py"
    ctrl_file = HERE / "plugins" / "pw_control.py"
    if cdp_file.exists() and ctrl_file.exists():
        cdp_txt = cdp_file.read_text(encoding="utf-8-sig", errors="ignore")
        ctrl_txt = ctrl_file.read_text(encoding="utf-8-sig", errors="ignore")
        v54_ok = (
            "cdp_browser_fetch" in cdp_txt
            and ("Lecture Timestamps:" + chr(92) * 2 + "n") in cdp_txt
            and "_launch_cdp_browser" in ctrl_txt
        )
        print("✅ PW v5.4 Cross-Platform Patches: ACTIVE." if v54_ok else "⚠️  PW v5.4 cross-platform markers incomplete.")

    e2e = HERE / "tests" / "test_pw_ultimate.py"
    if e2e.exists():
        res = subprocess.run([sys.executable, str(e2e)], cwd=str(HERE), capture_output=True, text=True)
        if res.returncode == 0:
            print(f"✅ PW E2E Tests: {res.stdout.strip()}")
        else:
            print(f"⚠️  PW E2E Test issue: {(res.stderr or res.stdout).strip()[:200]}")

    try:
        sys.path.insert(0, str(HERE))
        from core import plugin_loader as pl
        for mod_name, fname in (
            ("plugins.pw_control", "pw_control.py"),
            ("plugins.study_protocol", "study_protocol.py"),
        ):
            if (HERE / "plugins" / fname).exists():
                val = pl._validate(importlib.import_module(mod_name), fname)
                print(f"✅ Plugin Loader [{fname}]: valid={val.valid} (name={val.name})")
    except Exception as e:
        print(f"⚠️  Plugin loader check skipped: {e}")

    req_missing, opt_installed, opt_missing, other_os_wired = _scan_imports_status()
    if req_missing:
        pip_hints = [IMPORT_TO_PIP.get(m, m) for m in req_missing]
        print(f"⚠️  Missing required packages for {OS}: {', '.join(req_missing)}")
        print(f"    Install: python -m pip install {' '.join(sorted(set(pip_hints)))}")
    else:
        print(f"✅ Project Imports Audit ({OS}): 0 missing required packages.")

    opt_names = [p[0] for p in OPTIONAL_PACKAGES]
    print(f"✅ Optional/Heavy Packages WIRED in setup.py ({len(opt_names)}): {', '.join(opt_names)}")
    if opt_installed:
        print(f"   • Active on this PC    : {', '.join(opt_installed)}")
    if opt_missing:
        print(f"   • Auto-fitted on setup : {', '.join(opt_missing)} (run `python setup.py` or `--all-optional`)")
    if other_os_wired:
        print(f"✅ Other-OS Native Packages WIRED for macOS/Linux ({len(other_os_wired)}): {', '.join(other_os_wired)}")


# === M60_SETUP ===
def _bootstrap_runtime(create=True):
    made=False
    for d in("cache","logs","config","memory","data"):
        if create:(HERE/d).mkdir(parents=True,exist_ok=True)
    r,ex=HERE/"config"/"api_keys.json",HERE/"config"/"api_keys.example.json"
    if create and not r.exists() and ex.exists():
        import shutil;shutil.copy2(ex,r);made=True
        print("Created config/api_keys.json from template - paste your Gemini/Groq key before launch.")
    return made
def _install_req_safe(rf):
    if not rf.exists():return
    try:_run("Installing base requirements.txt...",[sys.executable,"-m","pip","install","-r",str(rf)]);return
    except (subprocess.CalledProcessError,FileNotFoundError) as e:print(f"Bulk pip failed ({e}); retrying 1-by-1...")
    bad=[]
    for ln in rf.read_text("utf-8-sig",errors="replace").splitlines():
        pkg=ln.split("#",1)[0].strip()
        if not pkg or pkg.startswith("-"):continue
        try:subprocess.run([sys.executable,"-m","pip","install",pkg],check=True)
        except Exception:bad.append(pkg)
    if bad:print("Skipped optional packages:",", ".join(bad))
# === END M60_SETUP ===

def main() -> None:
    check_only = "--check" in sys.argv
    force_all = "--all-optional" in sys.argv
    ram_gb = _system_ram_gb()
    mode_lbl = "AUDIT & VERIFY (--check)" if check_only else ("FULL + ALL-OPTIONAL" if force_all else "CROSS-PLATFORM AUTO-FIT INSTALL")
    print(f"⚙  J.A.R.V.I.S. Mark LX (60) Setup v6.0 [{mode_lbl}] — OS: {OS} ({platform.machine()}), RAM: {ram_gb} GB, Python {sys.version_info[0]}.{sys.version_info[1]}")
    _check_python()
    _made_keys = _bootstrap_runtime(create=not check_only)

    if not check_only:
        req_file = HERE / "requirements.txt"
        _install_req_safe(req_file)

        if COMMON_PACKAGES:
            try:
                _run(f"Installing {len(COMMON_PACKAGES)} cross-platform required packages...",
                     [sys.executable, "-m", "pip", "install", *COMMON_PACKAGES])
            except (subprocess.CalledProcessError, FileNotFoundError) as e:
                print(f"⚠️  Common packages pip warning: {e}")

        os_pkgs = OS_SPECIFIC_PACKAGES.get(OS, [])
        if os_pkgs:
            try:
                _run(f"Installing {OS}-specific native packages...",
                     [sys.executable, "-m", "pip", "install", *os_pkgs])
            except (subprocess.CalledProcessError, FileNotFoundError) as e:
                print(f"⚠️  {OS}-specific pip warning: {e}")

        # Hardware & compatibility auto-fit for all optional/heavy packages (best-effort, non-fatal)
        _install_optional_packages(force_all=force_all)

        try:
            _run("Installing Playwright browsers (chromium + firefox)...",
                 [sys.executable, "-m", "playwright", "install", "chromium", "firefox"])
        except (subprocess.CalledProcessError, FileNotFoundError) as e:
            print(f"⚠️  Playwright browsers skipped: {e}")

    _ensure_ffmpeg(install_if_missing=not check_only)
    _verify_all()

    if OS == "Windows":
        try:
            import win32com.client  # noqa: F401
        except ImportError:
            postinstall = Path(sys.executable).parent / "Scripts" / "pywin32_postinstall.py"
            print(f"⚠️  pywin32 fallback active. Fix: {sys.executable} {postinstall} -install")
    elif OS == "Linux":
        print(f"ℹ️  Linux system packages tip: sudo apt install -y {' '.join(LINUX_SYSTEM_PACKAGES)}")
    elif OS == "Darwin":
        print("ℹ️  macOS tip: allow Accessibility & Screen Recording permissions in System Settings for global hotkeys.")

    launch_hint = "scripts/LAUNCH_PW_CHROME.bat" if OS == "Windows" else "./scripts/launch_pw_chrome.sh"
    print("\n✅ J.A.R.V.I.S. Mark LX (60) Setup Complete!")
    if _made_keys:
        print("   0) Add API key       : open config/api_keys.json and paste your Gemini/Groq key")
    print("   1) Launch Jarvis     : python main.py")
    print(f"   2) Launch PW CDP     : {launch_hint} (or say 'PW kholo')")
    print("   3) Re-verify         : python setup.py --check")
    print("   4) Install optionals : python setup.py (auto-fit) OR python setup.py --all-optional")


if __name__ == "__main__":
    main()
