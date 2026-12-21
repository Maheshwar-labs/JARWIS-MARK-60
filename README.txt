JARVIS MARK 60 - ULTRA-HYBRID v5 (PRO EDITION)
===============================================

All 8 Major + 5 Minor Flaws Fixed:
1. Keyboard-Only Guard (GetLastInputInfo + GetCursorPos):
   - Mouse/touchpad movement NEVER cancels claps.
   - Real keyboard typing suppresses impulses for 0.35s.
   - ZERO keyboard hooks, ZERO clipboard APIs (100% Ctrl+C / Ctrl+V safe).
2. Real-Time Audio Isolation:
   - PortAudio callback does ZERO DSP/FFT/disk I/O.
   - Drop-oldest bounded queue = zero lag on Intel i3.
   - Dead-mic watchdog auto-reconnects after Windows sleep/wake.
3. 220Hz Butterworth High-Pass Filter + Soft Voice AGC:
   - Removes 50Hz AC hum & laptop fan rumble for 1m+ clap detection.
   - Boosts distant speech cleanly for openWakeWord & Vosk.
4. Ringing Utensil Rejection + Smart Sliding-Window Pair Matcher:
   - Rejects metallic/utensil ringing via Tail Tonality + Spectral Flatness.
   - A stray noise before 2 real claps no longer cancels the pair.
5. Anti-Hallucination Voice Wake ("Hey Jarvis" & "Wake up Jarvis"):
   - Distractor grammar prevents random Hindi/English speech from false triggering.
   - Checks exact word-by-word sequence, per-word confidence (>= 0.78),
     natural inter-word timing, and 4-frame stable partial lock.
   - Loads Vosk & openWakeWord asynchronously so Tray & Clap start in <0.5s.
6. Exact-Path Process Tracking, Single-Instance Mutex, Rotating Logs (256KB),
   Audible Training Beeps + Tray Notifications, and Windows Startup Toggle.

Included Files:
- clap_launcher.pyw          : Ultra-Hybrid v5 launcher
- TEST_LIVE.bat              : Run live test in CMD (--test)
- START_BACKGROUND.bat       : Clean restart in System Tray
- STOP_LAUNCHER.bat          : Stop background launcher
- CHECK_CLIPBOARD_CULPRIT.bat: Scans main.py/plugins to find which file locks Ctrl+C/Ctrl+V on exit
