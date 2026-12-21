@echo off
cd /d "%~dp0"
echo Scanning Jarvis project for hooks/clipboard locks that break Ctrl+C / Ctrl+V on exit...
python -c "from pathlib import Path; keys=('pynput','import keyboard','keyboard.','OpenClipboard','pyperclip','SetWindowsHookEx','add_hotkey','on_press'); [print(f'{p}:', [k for k in keys if k in p.read_text(encoding='utf-8',errors='ignore')]) for p in Path('.').rglob('*.py') if '__pycache__' not in str(p) and any(k in p.read_text(encoding='utf-8',errors='ignore') for k in keys)]"
pause
