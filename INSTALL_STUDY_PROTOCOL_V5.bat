@echo off
title JARVIS & FRIDAY Study Protocol v5 HYPERION Installer
echo ============================================================
echo   Installing Study Protocol v5 HYPERION (Autonomous AI)
echo ============================================================
echo.
if not exist "core" mkdir core
if not exist "plugins" mkdir plugins
copy /Y "%~dp0core\semantic_study_judge.py" "core\semantic_study_judge.py" >nul
copy /Y "%~dp0core\study_telemetry.py" "core\study_telemetry.py" >nul
copy /Y "%~dp0plugins\study_protocol.py" "plugins\study_protocol.py" >nul
echo [OK] Installed core\semantic_study_judge.py, core\study_telemetry.py, plugins\study_protocol.py
echo.
echo [TEST] Verifying syntax and silent autonomous execution...
python -c "import py_compile; [py_compile.compile(f, doraise=True) for f in ('core/semantic_study_judge.py','core/study_telemetry.py','plugins/study_protocol.py')]; from plugins import study_protocol as sp; print('START:', sp.run({'action':'start','mode':'study_session','subject':'Physics'})); print('CHECK:', sp.run({'action':'check_now'})); print('STATUS:', sp.run({'action':'status'})); print('STOP:', sp.run({'action':'stop'}))"
echo.
echo Done! Restart JARVIS or FRIDAY to activate v5 HYPERION.
pause
