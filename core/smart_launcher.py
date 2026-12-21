from __future__ import annotations
import json, os, subprocess, sys, webbrowser, winreg

WEB_FALLBACK = {'whatsapp': 'https://web.whatsapp.com', 'telegram': 'https://web.telegram.org', 'spotify': 'https://open.spotify.com', 'discord': 'https://discord.com/app'}
PROTOCOLS = {'whatsapp': 'whatsapp', 'telegram': 'tg', 'spotify': 'spotify'}
_CACHE: dict[str, str] | None = None

def _has_proto(proto: str) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, proto): return True
    except OSError: return False

def scan_installed_apps(refresh: bool = False) -> dict[str, str]:
    global _CACHE
    if _CACHE is not None and not refresh: return _CACHE
    apps: dict[str, str] = {}
    if sys.platform == 'win32':
        try:
            cf = subprocess.CREATE_NO_WINDOW
            out = subprocess.check_output(['powershell', '-NoProfile', '-Command', 'Get-StartApps | ConvertTo-Json -Compress'], creationflags=cf, text=True, timeout=6)
            data = json.loads(out) if out.strip() else []
            if isinstance(data, dict): data = [data]
            for item in data:
                n, aid = str(item.get('Name', '')).strip().lower(), str(item.get('AppID', '')).strip()
                if n and aid: apps[n] = aid
        except Exception: pass
    _CACHE = apps
    return apps

def launch_smart(app_name: str) -> str:
    key = app_name.strip().lower()
    aliases = {'vscode': 'visual studio code', 'chrome': 'google chrome'}
    q = aliases.get(key, key)
    apps = scan_installed_apps()
    aid = apps.get(q) or next((v for k, v in apps.items() if q in k), None)
    if aid:
        subprocess.Popen(['explorer.exe', f'shell:AppsFolder\\{aid}'])
        return f'Desktop App: {app_name}'
    proto = PROTOCOLS.get(key)
    if proto and _has_proto(proto):
        os.startfile(f'{proto}:')
        return f'Desktop App: {app_name}'
    if key in WEB_FALLBACK:
        webbrowser.open(WEB_FALLBACK[key])
        return f'Web Fallback: {app_name}'
    return f'Not Found: {app_name}'
