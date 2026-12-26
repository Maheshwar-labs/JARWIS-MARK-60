@echo off
cd /d "%~dp0"
echo Stopping any old clap_launcher instances...
python -c "import os, psutil; me=os.getpid(); [p.kill() for p in psutil.process_iter(['pid','cmdline']) if p.pid!=me and p.info['cmdline'] and any('clap_launcher.pyw' in str(c).lower() for c in p.info['cmdline'])]"
timeout /t 1 /nobreak >nul
echo Starting Jarvis Ultra-Hybrid v5 in System Tray...
start "" pythonw clap_launcher.pyw
