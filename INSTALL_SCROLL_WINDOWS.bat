@echo off
title Jarvis Mark 60 Scrollable GUI Installer
taskkill /F /IM pythonw.exe 2>nul
python "%~dp0INSTALL_SCROLLABLE_ALL_GUI.py"
echo.
pause
