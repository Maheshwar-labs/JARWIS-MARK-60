@echo off
cd /d "%~dp0"
python -m pip install numpy sounddevice psutil PyQt6 openwakeword onnxruntime vosk
python -c "import openwakeword.utils as u; u.download_models(['hey_jarvis'])"
python -c "import vosk; vosk.Model(lang='en-us')"
pause
