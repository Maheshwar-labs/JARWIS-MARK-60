@echo off
python -c "import os, psutil; me=os.getpid(); [p.kill() for p in psutil.process_iter(['pid','cmdline']) if p.pid!=me and p.info['cmdline'] and any('clap_launcher.pyw' in str(c).lower() for c in p.info['cmdline'])]"
echo Jarvis Clap Launcher v5 stopped.
timeout /t 2 /nobreak >nul
