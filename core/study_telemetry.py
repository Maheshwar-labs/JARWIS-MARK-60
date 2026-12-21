"""
core/study_telemetry.py — Silent Headless Iris-Gaze & Biometric Engine (v5.1 FULL HYPERION)

Supports MediaPipe 1.x Tasks API (FaceLandmarker) + Legacy mp.solutions + OpenCV Haar fallback.
100% silent background processing:
- NEVER opens any OpenCV/GUI window (zero cv2.imshow, zero focus stealing).
- Auto-downloads lightweight face_landmarker.task (~3.7 MB) once into models/face_landmarker.task.
- Biometrics:
  1. Iris Gaze Tracking (landmarks 468-477) -> detects if eyes are actually on screen.
  2. Eye Aspect Ratio (EAR) + PERCLOS -> drowsiness detection without blink false alarms.
  3. Mouth Aspect Ratio (MAR) -> yawning / fatigue detection.
  4. 3D Head Pose via cv2.solvePnP -> Yaw (left/right) & Pitch (looking down at phone).
"""

from __future__ import annotations

import ctypes
import math
import time
import urllib.request
from pathlib import Path
from typing import Any

R_EYE_IDX = [33, 159, 158, 133, 153, 145]
L_EYE_IDX = [362, 386, 385, 263, 380, 374]
R_IRIS_CENTER = 468
L_IRIS_CENTER = 473
MOUTH_IDX = [61, 291, 13, 14]
POSE_IDX = [1, 152, 33, 263, 61, 291]

MODEL_PATH = Path("models/face_landmarker.task")
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)


def _ensure_landmarker_model() -> Path | None:
    if MODEL_PATH.exists() and MODEL_PATH.stat().st_size > 100_000:
        return MODEL_PATH
    try:
        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = MODEL_PATH.with_suffix(".tmp")
        urllib.request.urlretrieve(MODEL_URL, str(tmp))
        if tmp.exists() and tmp.stat().st_size > 100_000:
            tmp.replace(MODEL_PATH)
            return MODEL_PATH
    except Exception:
        pass
    return None


def get_active_window_title() -> str:
    try:
        u32 = ctypes.windll.user32
        hwnd = u32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = u32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(max(length + 1, 256))
        u32.GetWindowTextW(hwnd, buf, len(buf))
        return buf.value.strip()
    except Exception:
        return ""


def minimize_foreground_window() -> bool:
    try:
        u32 = ctypes.windll.user32
        hwnd = u32.GetForegroundWindow()
        if hwnd:
            u32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
            return True
    except Exception:
        pass
    return False


def _dist2d(a: Any, b: Any) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def _compute_ear(lm: Any, indices: list[int]) -> float:
    p1, p2, p3, p4, p5, p6 = [lm[i] for i in indices]
    denom = 2.0 * _dist2d(p1, p4)
    return (_dist2d(p2, p6) + _dist2d(p3, p5)) / denom if denom > 1e-6 else 0.30


def _compute_mar(lm: Any) -> float:
    left, right, top, bot = [lm[i] for i in MOUTH_IDX]
    denom = _dist2d(left, right)
    return _dist2d(top, bot) / denom if denom > 1e-6 else 0.0


def _compute_iris_gaze_ratio(lm: Any) -> float:
    try:
        if len(lm) <= L_IRIS_CENTER:
            return 0.50
        r_span = max(1e-6, abs(lm[133].x - lm[33].x))
        r_ratio = (lm[R_IRIS_CENTER].x - min(lm[33].x, lm[133].x)) / r_span
        l_span = max(1e-6, abs(lm[263].x - lm[362].x))
        l_ratio = (lm[L_IRIS_CENTER].x - min(lm[362].x, lm[263].x)) / l_span
        return round((r_ratio + l_ratio) / 2.0, 3)
    except Exception:
        return 0.50


def _estimate_head_pose_deg(lm: Any, img_w: int, img_h: int) -> tuple[float, float]:
    try:
        import cv2
        import numpy as np

        model_points = np.array([
            (0.0, 0.0, 0.0),
            (0.0, -330.0, -65.0),
            (-225.0, 170.0, -135.0),
            (225.0, 170.0, -135.0),
            (-150.0, -150.0, -125.0),
            (150.0, -150.0, -125.0),
        ], dtype=np.float64)
        image_points = np.array(
            [(lm[i].x * img_w, lm[i].y * img_h) for i in POSE_IDX],
            dtype=np.float64,
        )
        cam_matrix = np.array([
            [float(img_w), 0, img_w / 2.0],
            [0, float(img_w), img_h / 2.0],
            [0, 0, 1],
        ], dtype=np.float64)
        ok, rvec, _ = cv2.solvePnP(
            model_points, image_points, cam_matrix, np.zeros((4, 1)), flags=cv2.SOLVEPNP_ITERATIVE
        )
        if not ok:
            return 0.0, 0.0
        rmat, _ = cv2.Rodrigues(rvec)
        angles, _, _, _, _, _ = cv2.RQDecomp3x3(rmat)
        return round(float(angles[1]), 1), round(float(angles[0]), 1)
    except Exception:
        return round((lm[1].x - 0.5) * 90.0, 1), round((lm[1].y - 0.5) * 90.0, 1)


def _aggregate_landmarks(landmarks_per_frame: list[tuple[Any, int, int]], total_frames: int, engine_name: str) -> dict[str, Any]:
    no_face = total_frames - len(landmarks_per_frame)
    if no_face >= max(1, int(total_frames * 0.7)):
        return {
            "engine": engine_name, "status": "away_no_face", "score": 15,
            "ear": 0.0, "perclos": 0.0, "mar": 0.0, "gaze": 0.5, "yaw": 0.0, "pitch": 0.0,
        }

    ears, mars, gazes, yaws, pitches = [], [], [], [], []
    closed_eye = 0
    for lm, w, h in landmarks_per_frame:
        ear = (_compute_ear(lm, R_EYE_IDX) + _compute_ear(lm, L_EYE_IDX)) / 2.0
        mar = _compute_mar(lm)
        gaze = _compute_iris_gaze_ratio(lm)
        yaw, pitch = _estimate_head_pose_deg(lm, w, h)
        ears.append(ear); mars.append(mar); gazes.append(gaze)
        yaws.append(yaw); pitches.append(pitch)
        if ear < 0.22:
            closed_eye += 1

    valid = max(1, len(ears))
    avg_ear = round(sum(ears) / valid, 3)
    perclos = round((closed_eye / valid) * 100.0, 1)
    avg_mar = round(sum(mars) / valid, 3)
    avg_gaze = round(sum(gazes) / valid, 3)
    avg_yaw = round(sum(yaws) / valid, 1)
    avg_pitch = round(sum(pitches) / valid, 1)

    if perclos >= 60.0 or avg_ear < 0.20:
        status, score = "drowsy_perclos", 30
    elif avg_mar > 0.55:
        status, score = "fatigue_yawning", 58
    elif avg_pitch > 22.0:
        status, score = "looking_down_phone", 45
    elif abs(avg_yaw) > 28.0 or avg_gaze < 0.28 or avg_gaze > 0.72:
        status, score = "gaze_off_screen", 50
    else:
        status, score = "focused_hyperion", 100

    return {
        "engine": engine_name, "status": status, "score": score,
        "ear": avg_ear, "perclos": perclos, "mar": avg_mar,
        "gaze": avg_gaze, "yaw": avg_yaw, "pitch": avg_pitch,
    }


def silent_webcam_burst_scan(burst_frames: int = 7, camera_index: int = 0) -> dict[str, Any]:
    """Headless background 7-frame burst scan. Never opens any window."""
    frames = []
    cap = None
    try:
        import cv2
        cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
        if cap.isOpened():
            for _ in range(2):
                cap.read()
            for _ in range(burst_frames):
                ok, fr = cap.read()
                if ok and fr is not None:
                    frames.append(fr)
                time.sleep(0.18)
    except Exception:
        pass
    finally:
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass

    if not frames:
        return {
            "engine": "none", "status": "camera_unavailable", "score": 80,
            "ear": 0.0, "perclos": 0.0, "mar": 0.0, "gaze": 0.5, "yaw": 0.0, "pitch": 0.0,
        }

    # Tier 1A: MediaPipe 1.x Tasks API (FaceLandmarker + 478 Iris Landmarks)
    try:
        import cv2
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision as mp_vision

        model_file = _ensure_landmarker_model()
        if model_file is not None:
            options = mp_vision.FaceLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=str(model_file)),
                running_mode=mp_vision.RunningMode.IMAGE,
                num_faces=1,
                min_face_detection_confidence=0.5,
                min_face_presence_confidence=0.5,
            )
            found = []
            with mp_vision.FaceLandmarker.create_from_options(options) as landmarker:
                for fr in frames:
                    h, w = fr.shape[:2]
                    rgb = cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)
                    mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                    res = landmarker.detect(mp_img)
                    if res.face_landmarks:
                        found.append((res.face_landmarks[0], w, h))
            return _aggregate_landmarks(found, len(frames), "mediapipe_tasks_iris")
    except Exception:
        pass

    # Tier 1B: Legacy MediaPipe mp.solutions.face_mesh
    try:
        import cv2
        import mediapipe as mp

        if hasattr(mp, "solutions") and hasattr(mp.solutions, "face_mesh"):
            found = []
            with mp.solutions.face_mesh.FaceMesh(
                static_image_mode=True, max_num_faces=1, refine_landmarks=True, min_detection_confidence=0.5
            ) as fm:
                for fr in frames:
                    h, w = fr.shape[:2]
                    res = fm.process(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB))
                    if res.multi_face_landmarks:
                        found.append((res.multi_face_landmarks[0].landmark, w, h))
            return _aggregate_landmarks(found, len(frames), "mediapipe_solutions_iris")
    except Exception:
        pass

    # Tier 2: OpenCV Haar Fallback
    try:
        import cv2
        cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        seen = sum(1 for fr in frames if len(cascade.detectMultiScale(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY), 1.2, 4)) > 0)
        present = seen >= max(1, len(frames) // 3)
        return {
            "engine": "opencv_haar", "status": "focused_haar" if present else "away_no_face",
            "score": 95 if present else 20, "ear": 0.0, "perclos": 0.0, "mar": 0.0, "gaze": 0.5, "yaw": 0.0, "pitch": 0.0,
        }
    except Exception:
        return {
            "engine": "fallback", "status": "frame_ok", "score": 85,
            "ear": 0.0, "perclos": 0.0, "mar": 0.0, "gaze": 0.5, "yaw": 0.0, "pitch": 0.0,
        }
