from __future__ import annotations
import ctypes, importlib, time, urllib.request
from pathlib import Path

FACE_MODEL_URL = 'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task'

class HeadPointerController:
    def __init__(self) -> None:
        self._landmarker = None
        self._img_lib = None
        self._ts_ms = 0
        self._center = None
        self._sx, self._sy = None, None
        self._cd = 0.0
    def _model_path(self) -> Path:
        p = Path(__file__).resolve().parent.parent / 'assets' / 'face_landmarker.task'
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            urllib.request.urlretrieve(FACE_MODEL_URL, str(p))
        return p
    def ensure_ready(self) -> bool:
        if self._landmarker is not None: return True
        try:
            tp = importlib.import_module('mediapipe.tasks.python')
            vis = importlib.import_module('mediapipe.tasks.python.vision')
            self._img_lib = importlib.import_module('mediapipe.tasks.python.vision.core.image')
            opts = vis.FaceLandmarkerOptions(base_options=tp.BaseOptions(model_asset_path=str(self._model_path())), running_mode=vis.RunningMode.VIDEO, num_faces=1, output_face_blendshapes=True)
            self._landmarker = vis.FaceLandmarker.create_from_options(opts)
            self._ts_ms, self._center = 0, None
            return True
        except Exception:
            return False
    def recalibrate(self) -> None:
        self._center = None
    def process_rgb(self, rgb) -> tuple[str, str]:
        if not self.ensure_ready(): return 'Head Mode Error', ''
        import numpy as np, pyautogui
        mp_img = self._img_lib.Image(self._img_lib.ImageFormat.SRGB, np.ascontiguousarray(rgb))
        self._ts_ms = max(int(time.monotonic() * 1000), self._ts_ms + 1)
        res = self._landmarker.detect_for_video(mp_img, self._ts_ms)
        if not res.face_landmarks: return 'Head Mode: Searching Face', ''
        nose = res.face_landmarks[0][1]
        nx, ny = float(nose.x), float(nose.y)
        if self._center is None: self._center = (nx, ny)
        dx, dy = -(nx - self._center[0]), (ny - self._center[1])
        sw, sh = ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
        tx = max(0.0, min(float(sw - 1), (0.5 + dx * 3.4) * sw))
        ty = max(0.0, min(float(sh - 1), (0.5 + dy * 3.8) * sh))
        if self._sx is None: self._sx, self._sy = tx, ty
        else:
            if abs(tx - self._sx) > 3.0 or abs(ty - self._sy) > 3.0:
                self._sx += (tx - self._sx) * 0.35; self._sy += (ty - self._sy) * 0.35
        ctypes.windll.user32.SetCursorPos(int(self._sx), int(self._sy))
        toast = ''
        now = time.monotonic()
        if res.face_blendshapes and now > self._cd:
            bs = {b.category_name: float(b.score) for b in res.face_blendshapes[0]}
            brow = (bs.get('browOuterUpLeft', 0.0) + bs.get('browOuterUpRight', 0.0)) * 0.5
            smile = (bs.get('mouthSmileLeft', 0.0) + bs.get('mouthSmileRight', 0.0)) * 0.5
            jaw = bs.get('jawOpen', 0.0)
            if jaw > 0.58:
                pyautogui.rightClick(); self._cd = now + 0.9; toast = 'Head Mode: Right Click (Jaw)'
            elif brow > 0.56:
                pyautogui.click(); self._cd = now + 0.7; toast = 'Head Mode: Left Click (Brow)'
            elif smile > 0.64:
                pyautogui.doubleClick(); self._cd = now + 1.0; toast = 'Head Mode: Double Click (Smile)'
        return 'Head Mode (Gameface)', toast
    def close(self) -> None:
        if self._landmarker is not None:
            try: self._landmarker.close()
            except Exception: pass
            self._landmarker = None
