@echo off
title Jarvis Mark 60 Pro Voice Engine v2 Installer
taskkill /F /IM pythonw.exe 2>nul
python "%~dp0INSTALL_PRO_ENGINE_V2.py"
echo.
pause
