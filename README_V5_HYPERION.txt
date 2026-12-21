JARVIS & FRIDAY — Study Protocol v5 HYPERION (Autonomous AI)
============================================================

1. ZERO-SPAM AI SEMANTIC YOUTUBE JUDGE (core/semantic_study_judge.py):
   - Never spams on YouTube lectures!
   - Ambiguous YouTube/browser titles are classified ONCE via JARVIS/FRIDAY's
     API fallback chain (Groq / Gemini / OpenRouter) and cached to disk.
   - Instagram, Reels, Shorts, Discord, and Games trigger instant alerts.

2. 100% SILENT HEADLESS IRIS-GAZE & BIOMETRICS (core/study_telemetry.py):
   - Never opens any OpenCV or JARVIS popup window.
   - MediaPipe Iris Gaze Tracking + EAR/PERCLOS (drowsiness) + MAR (yawning) + 3D solvePnP Head Pose.
   - Releases webcam immediately after a 1.5s burst (zero lag on 8 GB RAM).

3. AUTONOMOUS INTERVENTION & MODES (plugins/study_protocol.py):
   - study_session: 15-min silent webcam burst + continuous 5s semantic screen watch.
   - pomodoro: 25m focus / 5m break (15m long break after 4 blocks) + 20-30m webcam burst.
   - Optional auto_minimize=True: autonomously minimizes repeat distracting windows (Instagram/Games).

INSTALL:
1. Extract inside Jarvis-Mark-60-PERSONAL or FRIDAY-Personal.
2. Run INSTALL_STUDY_PROTOCOL_V5.bat.
