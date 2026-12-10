import os
from pathlib import Path

def get_user_data_dir() -> Path:
    app_data = os.getenv('LOCALAPPDATA', os.path.expanduser('~'))
    d = Path(app_data) / 'JarvisAI'
    # Migration: earlier builds stored data in 'BrahmaAI'. Move over anything
    # that is not already in the new folder (safe to run on every start).
    legacy = Path(app_data) / ('Brahma' + 'AI')
    if legacy.exists() and legacy != d:
        try:
            import shutil
            d.mkdir(parents=True, exist_ok=True)
            for item in list(legacy.iterdir()):
                target = d / item.name
                if not target.exists():
                    shutil.move(str(item), str(target))
        except Exception:
            pass
    d.mkdir(parents=True, exist_ok=True)
    return d
