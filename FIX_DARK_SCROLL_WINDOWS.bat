@echo off
title Jarvis Mark 60 Dark Scroll Fix
taskkill /F /IM pythonw.exe 2>nul
python "%~dp0FIX_DARK_SCROLL_GUI.py"
echo.
pause
