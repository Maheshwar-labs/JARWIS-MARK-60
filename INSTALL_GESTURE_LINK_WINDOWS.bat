@echo off
title Jarvis Mark 60 Voice-to-Gesture Link Installer
taskkill /F /IM pythonw.exe 2>nul
python "%~dp0INSTALL_VOICE_GESTURE_LINK.py"
echo.
pause
