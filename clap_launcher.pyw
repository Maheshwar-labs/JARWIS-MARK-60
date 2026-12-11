# -*- coding: utf-8 -*-
"""
Jarvis Mark 60 — Ultra-Hybrid v5 (Pro Edition)
==============================================
Fixes all 8 major + 5 minor architectural flaws:
  1. Keyboard-Only Guard: GetLastInputInfo() + GetCursorPos() — mouse movement
     never cancels claps; only real keyboard typing suppresses impulses.
     ZERO keyboard hooks, ZERO clipboard APIs (100% Ctrl+C / Ctrl+V safe).
  2. Real-Time Audio Isolation: PortAudio callback does ZERO DSP/FFT/I/O.
     Dedicated DSP worker + drop-oldest bounded queue (zero lag on Intel i3).
  3. 2nd-Order Butterworth High-Pass Filter (220 Hz) for clap path (kills 50Hz
     hum & fan rumble for 1m+ clap clarity) + 100 Hz HPF & soft AGC for voice.
  4. True Utensil Rejection: Evaluates both Attack (0-64ms) and Ringing Tail
     (96-192ms) via Tail Tonality (peak-to-mean FFT) + Spectral Flatness.
  5. Smart Sliding-Window Pair Matcher: Evaluates pairs without discarding a
     fresh clap when an older stray noise fails the gap check.
  6. Anti-Hallucination Voice Wake: Expanded distractor Vosk grammar + exact
     word-by-word sequence, per-word confidence, inter-word timing check, and
     4-frame stable partial lock + openWakeWord (Silero VAD) dual engine.
  7. Async Model Loading: Clap/Chutki & Tray start in <0.5s while Vosk/OWW
     load silently in background.
  8. Exact-Path jarvis_running() + Low-CPU PID Tracking (polls every 2.5s),
     Single-Instance Windows Mutex, Dead-Mic Watchdog, Auto Log Rotation,
     Audible Training Beeps + Tray Notifications, and Windows Startup Toggle.
"""

import ctypes
import json
import math
import os
import queue
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

# ── Paths & Constants ────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent
CONFIG_DIR = ROOT / "config"
LOG_DIR = ROOT / "logs"
CONFIG_DIR.mkdir(exist_ok=True)
LOG_DIR.mkdir(exist_ok=True)

PROFILE_PATH = CONFIG_DIR / "clap_hybrid_v5_profile.json"
LOG_PATH = LOG_DIR / "clap_launcher.log"
MAIN_SCRIPT = (ROOT / "main.py").resolve()

RATE = 16000
BLOCK = 512  # 32 ms per frame
MAX_LOG_BYTES = 256 * 1024  # 256 KB log rotation

# Clap / Chutki DSP constants
MIN_HF = 0.30
MAX_TAIL_RATIO = 0.36
MAX_TAIL_TONALITY = 11.5  # Ringing metal/utensils have sharp tonal peaks (>12-40)
MIN_FLATNESS = 0.032
GAP = (0.14, 0.78)
KEY_QUIET = 0.35

# Strict Voice Wake constants
WAKE_SCORE = 0.50
WAKE_INSTANT = 0.62
VOSK_CONF = 0.78
PHRASES = ("hey jarvis", "wake up jarvis")
# Distractor vocabulary prevents Vosk from forcing random Hindi/English words onto wake phrases
VOSK_DISTRACTORS = (
    "hey", "jarvis", "wake", "up", "yes", "no", "okay", "hello", "the", "is",
    "what", "this", "that", "wait", "service", "office", "just", "have", "are",
    "you", "can", "not", "done", "open", "close", "stop", "start", "please", "[unk]"
)

PRESETS = {
    "low":    (0.095, 0.56),
    "normal": (0.045, 0.46),
    "high":   (0.028, 0.38),
}

IPC_HOST = "127.0.0.1"
IPC_PORT = 47891
MUTEX_NAME = "Global\\JarvisMark60UltraHybridLauncherV5"
TEST = "--test" in sys.argv


# ── Rotating Logger ──────────────────────────────────────────────────────────
_log_lock = threading.Lock()


def log(msg: str):
    ts = time.strftime("%H:%M:%S")
    line = f"{ts}  {msg}"
    if TEST:
        print(line, flush=True)
    with _log_lock:
        try:
            if LOG_PATH.exists() and LOG_PATH.stat().st_size > MAX_LOG_BYTES:
                bak = LOG_PATH.with_suffix(".log.old")
                try:
                    bak.unlink(missing_ok=True)
                    LOG_PATH.rename(bak)
                except Exception:
                    LOG_PATH.write_text("", encoding="utf-8")
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass


# ── Single-Instance Windows Mutex ────────────────────────────────────────────
def acquire_single_instance():
    if os.name != "nt" or TEST:
        return None
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            return False
        return handle
    except Exception:
        return None


# ── Keyboard-Only Activity Detector (ZERO Hooks, ZERO Clipboard Touch) ───────
class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class KeyboardActivityGuard:
    """
    Distinguishes keyboard typing from mouse movement using ONLY read-only Win32
    queries (GetLastInputInfo + GetCursorPos). Never installs any hook and never
    touches the clipboard.
    """
    def __init__(self, quiet_sec: float = KEY_QUIET):
        self.quiet_sec = quiet_sec
        self._last_dw_time = 0
        self._last_cursor = (0, 0)
        self._last_key_mono = -999.0

    def is_typing(self, now: float) -> bool:
        if os.name != "nt":
            return False
        try:
            lii = _LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
            pt = _POINT()
            u32 = ctypes.windll.user32
            if u32.GetLastInputInfo(ctypes.byref(lii)) and u32.GetCursorPos(ctypes.byref(pt)):
                cur = (pt.x, pt.y)
                if lii.dwTime != self._last_dw_time:
                    # Input occurred — only treat as keyboard if cursor did NOT move
                    if cur == self._last_cursor and self._last_dw_time != 0:
                        self._last_key_mono = now
                    self._last_dw_time = lii.dwTime
                    self._last_cursor = cur
        except Exception:
            pass
        return (now - self._last_key_mono) < self.quiet_sec


# ── Pure-NumPy 2nd-Order Butterworth High-Pass Biquad Filter ─────────────────
class BiquadHPF:
    """Removes DC offset, 50/60Hz AC hum, and laptop fan rumble."""
    def __init__(self, cutoff_hz: float, fs: float = RATE, q: float = 0.7071):
        w0 = 2.0 * math.pi * cutoff_hz / fs
        cos_w0 = math.cos(w0)
        alpha = math.sin(w0) / (2.0 * q)
        b0 = (1.0 + cos_w0) * 0.5
        b1 = -(1.0 + cos_w0)
        b2 = (1.0 + cos_w0) * 0.5
        a0 = 1.0 + alpha
        a1 = -2.0 * cos_w0
        a2 = 1.0 - alpha
        self.b0, self.b1, self.b2 = b0 / a0, b1 / a0, b2 / a0
        self.a1, self.a2 = a1 / a0, a2 / a0
        self.z1 = 0.0
        self.z2 = 0.0

    def reset(self):
        self.z1 = 0.0
        self.z2 = 0.0

    def process(self, x: np.ndarray) -> np.ndarray:
        y = np.empty_like(x, dtype=np.float32)
        b0, b1, b2, a1, a2 = self.b0, self.b1, self.b2, self.a1, self.a2
        z1, z2 = self.z1, self.z2
        for i in range(x.size):
            xi = float(x[i])
            yi = b0 * xi + z1
            z1 = b1 * xi - a1 * yi + z2
            z2 = b2 * xi - a2 * yi
            y[i] = yi
        self.z1, self.z2 = z1, z2
        return y


# ── Profile Storage ──────────────────────────────────────────────────────────
class Profile:
    def __init__(self):
        self.data = {
            "sensitivity": "normal",
            "clap_template": None,
            "snap_template": None,
        }
        self.load()

    def load(self):
        if PROFILE_PATH.exists():
            try:
                saved = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    self.data.update(saved)
            except Exception:
                pass

    def save(self):
        try:
            tmp = PROFILE_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            tmp.replace(PROFILE_PATH)
        except Exception as e:
            log(f"profile save error: {e!r}")

    def set_template(self, slot: str, samples: list):
        if not samples:
            return
        keys = ("crest", "kurtosis", "centroid_khz", "flatness", "hf_ratio", "tkeo")
        avg = {k: round(float(np.mean([s[k] for s in samples])), 4) for k in keys}
        self.data[slot] = avg
        self.save()
        log(f"Saved {slot}: {avg}")


def _beep(freq: int = 880, dur_ms: int = 80):
    if os.name == "nt":
        try:
            import winsound
            threading.Thread(target=winsound.Beep, args=(freq, dur_ms), daemon=True).start()
        except Exception:
            pass


# ── Ultra-Hybrid v5 Clap & Chutki Detector ───────────────────────────────────
class ClapDetector:
    def __init__(self, profile=None):
        self.profile = profile or Profile()
        self.hpf = BiquadHPF(cutoff_hz=220.0, fs=RATE)
        self.learn = None
        self.learn_slot = None
        self.learn_target = 5
        self.on_learn_progress = None
        self.on_learn_done = None

        self._freqs = np.fft.rfftfreq(512, 1.0 / RATE).astype(np.float32)
        self._low_mask = (self._freqs >= 220) & (self._freqs < 850)
        self._mid_mask = (self._freqs >= 850) & (self._freqs < 2500)
        self._high_mask = (self._freqs >= 2500) & (self._freqs <= 7500)
        self._valid_mask = self._freqs >= 220
        self._win = np.hanning(512).astype(np.float32)
        self._bg_mag = np.full(257, 1e-4, dtype=np.float32)

        self.floor = 0.004
        self.prev = deque(maxlen=3)
        self.cap = None
        self.hits = deque(maxlen=6)  # Sliding window of recent valid hits
        self.key_at = -9.0

    def reset(self):
        self.hpf.reset()
        self.cap = None
        self.hits.clear()
        self.prev.clear()

    def start_learning(self, slot: str, count: int = 5, on_progress=None, on_done=None):
        self.learn = []
        self.learn_slot = slot
        self.learn_target = count
        self.on_learn_progress = on_progress
        self.on_learn_done = on_done
        self.hits.clear()
        _beep(660, 120)
        log(f"Training started for {slot} ({count}x)...")

    def feed(self, raw_x: np.ndarray, now: float, typing: bool = False):
        x = self.hpf.process(raw_x)

        if typing:
            self.key_at = now
            self.hits.clear()
            self.cap = None

        rms = float(np.sqrt(np.mean(x * x)))
        peak = float(np.max(np.abs(x)))

        # Capture 6 blocks (192 ms) so we can analyze both Attack and Ringing Tail
        if self.cap is not None:
            self.cap.append(x.copy())
            if len(self.cap) == 6:
                blocks, self.cap = self.cap, None
                self._judge(blocks, now - 5 * BLOCK / RATE)
        elif (
            peak >= max(PRESETS[self.profile.data["sensitivity"]][0], self.floor * 5.0)
            and (now - self.key_at) > KEY_QUIET
            and (not self.prev or min(self.prev) < peak * 0.18)
        ):
            self.cap = [x.copy()]
        else:
            self.floor = min(0.04, 0.97 * self.floor + 0.03 * rms)
            if x.size == 512:
                mag = np.abs(np.fft.rfft(x * self._win)).astype(np.float32)
                self._bg_mag = 0.94 * self._bg_mag + 0.06 * mag

        self.prev.append(rms)

        # Expire hits older than GAP[1] + 0.35s so stale noise never lingers
        while self.hits and (now - self.hits[0][0]) > (GAP[1] + 0.35):
            self.hits.popleft()

        # Smart Sliding-Window Pair Matcher:
        # Check the latest pair as soon as 0.25s elapses after the 2nd hit.
        # If the gap is too large (> GAP[1]), only drop the OLD hit and KEEP the latest hit
        # so it can still pair with an upcoming 2nd clap!
        if len(self.hits) >= 2 and self.cap is None and (now - self.hits[-1][0]) > 0.25:
            h1, h2 = self.hits[-2], self.hits[-1]
            (t1, p1, c1, k1), (t2, p2, c2, k2) = h1, h2
            gap = t2 - t1
            lvl_ratio = max(p1, p2) / (min(p1, p2) + 1e-9)
            freq_diff = abs(c1 - c2) / (max(c1, c2) + 1e-9)
            if TEST:
                log(dict(gap=round(gap, 2), level=round(lvl_ratio, 1), freqdiff=round(freq_diff, 2)))
            if GAP[0] <= gap <= GAP[1] and lvl_ratio < 4.5 and freq_diff < 0.65:
                self.hits.clear()
                return "chutki" if (k1 == k2 == "chutki" or (c1 + c2) / 2.0 > 2750.0) else "clap"
            else:
                # Keep only the newest hit in case it is the 1st clap of a new pair
                self.hits.clear()
                self.hits.append(h2)
        return None

    def _judge(self, blocks, t: float):
        sig = np.concatenate(blocks)
        i = int(np.argmax(np.abs(sig)))
        seg = sig[max(0, i - 128): max(0, i - 128) + 1024]
        power = np.abs(np.fft.rfft(seg, 1024)) ** 2
        f = np.fft.rfftfreq(1024, 1.0 / RATE)
        total = float(power[f > 220].sum()) + 1e-12
        hf = float(power[f > 1400].sum()) / total
        centroid = float((f * power)[f > 220].sum()) / total

        # Attack vs Tail energy decay (blocks 0..2 vs blocks 3..5)
        level = [float(np.sqrt(np.mean(b * b))) for b in blocks]
        tail_ratio = max(level[3:]) / (max(level[:3]) + 1e-9)

        # Tail Tonality (Utensil / Spoon Ringing Detector)
        tail_sig = np.concatenate(blocks[3:])
        tail_mag = np.abs(np.fft.rfft(tail_sig * np.hanning(tail_sig.size))) + 1e-8
        tail_tonality = float(np.max(tail_mag) / (np.mean(tail_mag) + 1e-8))
        is_ringing_utensil = (tail_ratio > 0.14) and (tail_tonality > MAX_TAIL_TONALITY)

        peak = float(np.abs(sig).max())
        start = max(0, i - 64)
        feats = self._extract_features(sig[start:start + 512])
        score, kind = self._score_impulse(feats)

        min_score = PRESETS[self.profile.data["sensitivity"]][1]
        ok = (
            not is_ringing_utensil
            and hf >= MIN_HF
            and tail_ratio <= MAX_TAIL_RATIO
            and feats["flatness"] >= MIN_FLATNESS
            and score >= min_score
        )
        # Close-range loud clap/snap fallback
        ok = ok or (
            not is_ringing_utensil
            and peak >= 0.42
            and hf >= 0.16
            and centroid >= 950.0
            and tail_ratio <= 0.28
            and feats["tkeo"] >= 15.0
            and feats["flatness"] >= 0.028
            and score >= 0.40
        )

        if TEST:
            tag = "RING_NO" if is_ringing_utensil else ("OK " if ok else "NO ")
            log(
                f"impulse {tag} peak={peak:.2f} hf={hf:.2f} score={score:.2f} "
                f"tail={tail_ratio:.2f} tonal={tail_tonality:.1f} flat={feats['flatness']:.2f} "
                f"freq={centroid:.0f} tkeo={feats['tkeo']:.1f} flux={feats['flux']:.1f}"
            )

        if self.learn is not None:
            if ok:
                self.learn.append(feats)
                _beep(1046, 70)
                n = len(self.learn)
                log(f"Training sample {n}/{self.learn_target} captured")
                if self.on_learn_progress:
                    self.on_learn_progress(self.learn_slot, n, self.learn_target)
                if n >= self.learn_target:
                    samples = list(self.learn)
                    slot = self.learn_slot
                    cb = self.on_learn_done
                    self.learn = None
                    self.profile.set_template(slot, samples)
                    _beep(1318, 180)
                    if cb:
                        cb(slot)
            return

        if ok:
            self.hits.append((t, peak, centroid, kind))

    def _extract_features(self, x: np.ndarray) -> dict:
        if x.size != 512:
            buf = np.zeros(512, dtype=np.float32)
            n = min(512, x.size)
            buf[:n] = x[:n]
            x = buf
        peak = float(np.max(np.abs(x)))
        rms = float(np.sqrt(np.mean(x * x)) + 1e-7)
        crest = peak / rms
        xc = x - float(np.mean(x))
        m2 = float(np.mean(xc * xc)) + 1e-12
        kurtosis = min(60.0, float(np.mean(xc ** 4)) / (m2 * m2))
        tk = np.abs(xc[1:-1] * xc[1:-1] - xc[:-2] * xc[2:])
        tkeo = min(150.0, float(np.max(tk) / (np.mean(tk) + 1e-9)))
        ax = np.abs(x)
        pi = int(np.argmax(ax))
        a15 = np.where(ax[:pi + 1] >= 0.15 * peak)[0]
        attack = min(1.0, (peak / max(1, pi - int(a15[0]) if len(a15) else 1)) * 8.0)

        mag = np.abs(np.fft.rfft(xc * self._win)) + 1e-8
        vm, vf = mag[self._valid_mask], self._freqs[self._valid_mask]
        cent = float(np.sum(vf * vm) / float(np.sum(vm))) / 1000.0
        flat = float(np.exp(np.mean(np.log(vm)))) / (float(np.mean(vm)) + 1e-8)
        lo = float(np.sum(mag[self._low_mask]))
        mid = float(np.sum(mag[self._mid_mask]))
        hi = float(np.sum(mag[self._high_mask]))
        flux = min(40.0, float(np.sum(np.maximum(0.0, mag - self._bg_mag)) / (float(np.sum(self._bg_mag)) + 1e-6)))
        return dict(
            peak=peak, rms=rms, crest=crest, kurtosis=kurtosis, attack=attack,
            centroid_khz=cent, flatness=flat,
            hf_ratio=(0.4 * mid + hi) / (lo + mid + hi + 1e-7),
            tkeo=tkeo, flux=flux,
        )

    def _template_similarity(self, f: dict, tpl: dict) -> float:
        scales = dict(crest=2.5, kurtosis=15.0, centroid_khz=2.0, flatness=0.25, hf_ratio=0.45, tkeo=35.0)
        diffs = [abs(float(f[k]) - float(tpl[k])) / v for k, v in scales.items() if k in tpl and k in f]
        if not diffs:
            return 0.0
        return max(-0.08, min(0.15, 0.15 - 0.12 * (sum(diffs) / len(diffs))))

    def _score_impulse(self, f: dict):
        c = lambda v, lo, sp: min(1.0, max(0.0, (v - lo) / sp))
        score = (
            0.22 * c(f["hf_ratio"], 0.20, 0.45)
            + 0.18 * c(f["crest"], 2.2, 2.2)
            + 0.14 * c(f["kurtosis"], 5.0, 18.0)
            + 0.12 * c(f["centroid_khz"], 1.0, 2.2)
            + 0.08 * c(f["flatness"], 0.035, 0.25)
            + 0.08 * c(f["attack"], 0.0, 1.0)
            + 0.10 * c(f["tkeo"], 12.0, 45.0)
            + 0.08 * c(f["flux"], 2.0, 12.0)
        )
        kind = "chutki" if f["centroid_khz"] >= 2.6 else "clap"
        if self.profile:
            best = 0.0
            for slot, lbl in (("clap_template", "clap"), ("snap_template", "chutki")):
                tpl = self.profile.data.get(slot)
                if isinstance(tpl, dict):
                    bonus = self._template_similarity(f, tpl)
                    if bonus > best:
                        best, kind = bonus, lbl
            score = min(1.0, max(0.0, score + best))
        return round(score, 3), kind


# ── Strict Anti-Hallucination Voice Wake Engine (Async Load + Real-Time) ─────
class VoiceWake:
    def __init__(self, on_wake):
        self.on_wake = on_wake
        self.q = queue.Queue(maxsize=16)  # ~0.5s max; drop-oldest prevents i3 lag
        self.hpf = BiquadHPF(cutoff_hz=100.0, fs=RATE)
        self._agc_gain = 1.0
        self._last_wake = 0.0
        self._part_hits = {}
        self._oww_hits = 0
        self.oww = None
        self.vosk = None
        self.ready = False

        threading.Thread(target=self._init_and_run, daemon=True).start()

    def _load_models(self):
        try:
            from openwakeword.model import Model
            try:
                self.oww = Model(wakeword_models=["hey_jarvis"], vad_threshold=0.45, inference_framework="onnx")
            except Exception:
                self.oww = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
            log("openWakeWord loaded.")
        except Exception as e:
            log(f"openwakeword off: {e!r}")

        try:
            import vosk
            vosk.SetLogLevel(-1)
            grammar = json.dumps(list(dict.fromkeys([*PHRASES, *VOSK_DISTRACTORS])))
            self.vosk = vosk.KaldiRecognizer(vosk.Model(lang="en-in"), RATE, grammar)
            self.vosk.SetWords(True)
            log("Vosk anti-hallucination grammar loaded.")
        except Exception as e:
            log(f"vosk off: {e!r}")
        self.ready = True

    def feed(self, x_float: np.ndarray):
        if not self.ready:
            return
        try:
            self.q.put_nowait(x_float)
        except queue.Full:
            try:
                self.q.get_nowait()  # Drop oldest frame to stay 100% real-time
                self.q.put_nowait(x_float)
            except Exception:
                pass

    def reset(self):
        while not self.q.empty():
            try:
                self.q.get_nowait()
            except Exception:
                break
        try:
            self.q.put_nowait(None)
        except Exception:
            pass

    def _fire(self, phrase: str):
        now = time.monotonic()
        if (now - self._last_wake) < 2.0:
            return
        self._last_wake = now
        self._part_hits.clear()
        self._oww_hits = 0
        if self.oww:
            self.oww.reset()
        if self.vosk:
            self.vosk.Reset()
        self.on_wake(phrase)

    def _prepare_pcm(self, x: np.ndarray) -> tuple:
        xf = self.hpf.process(x)
        rms_f = float(np.sqrt(np.mean(xf * xf)) + 1e-7)
        # Soft AGC for distant speech (only boosts real speech, capped at 5x)
        if rms_f > 0.008:
            target = min(5.0, max(1.0, 0.12 / rms_f))
            self._agc_gain = 0.85 * self._agc_gain + 0.15 * target
        else:
            self._agc_gain = 0.95 * self._agc_gain + 0.05 * 1.0
        boosted = np.clip(xf * self._agc_gain, -1.0, 1.0)
        pcm = (boosted * 32767.0).astype(np.int16)
        raw_rms_i16 = rms_f * 32767.0
        return pcm, raw_rms_i16

    @staticmethod
    def _valid_word_timing(tail: list) -> bool:
        """Ensure words are spoken naturally as one connected phrase, not random distant words."""
        if len(tail) < 2:
            return False
        total_dur = float(tail[-1]["end"]) - float(tail[0]["start"])
        if not (0.28 <= total_dur <= 1.85):
            return False
        for a, b in zip(tail, tail[1:]):
            gap = float(b["start"]) - float(a["end"])
            if gap > 0.40:
                return False
        return True

    def _init_and_run(self):
        self._load_models()
        buf = np.zeros(0, np.int16)
        while True:
            item = self.q.get()
            try:
                if item is None:
                    buf = buf[:0]
                    self.hpf.reset()
                    self._part_hits.clear()
                    self._oww_hits = 0
                    if self.oww:
                        self.oww.reset()
                    if self.vosk:
                        self.vosk.Reset()
                    continue

                pcm, raw_rms = self._prepare_pcm(item)

                # 1. openWakeWord
                if self.oww:
                    buf = np.concatenate([buf, pcm])
                    while len(buf) >= 1280:
                        sc = max(self.oww.predict(buf[:1280]).values())
                        buf = buf[1280:]
                        if sc >= WAKE_INSTANT:
                            self._fire("hey jarvis")
                        elif sc >= WAKE_SCORE:
                            self._oww_hits += 1
                            if self._oww_hits >= 2:
                                self._fire("hey jarvis")
                        else:
                            self._oww_hits = 0

                # 2. Vosk word-by-word + timing + 4-frame stable partial lock
                if self.vosk:
                    if self.vosk.AcceptWaveform(pcm.tobytes()):
                        self._part_hits.clear()
                        words = json.loads(self.vosk.Result()).get("result", [])
                        if TEST and words:
                            log(dict(heard=[(round(w["conf"], 2), w["word"]) for w in words]))
                        for ph in PHRASES:
                            target = ph.split()
                            if len(words) >= len(target):
                                tail = words[-len(target):]
                                if (
                                    [w["word"] for w in tail] == target
                                    and min(w["conf"] for w in tail) >= VOSK_CONF
                                    and self._valid_word_timing(tail)
                                ):
                                    self._fire(ph)
                                    break
                    else:
                        part = json.loads(self.vosk.PartialResult()).get("partial", "").strip()
                        tokens = part.split()
                        matched = None
                        for ph in PHRASES:
                            pt = ph.split()
                            if len(tokens) >= len(pt) and tokens[-len(pt):] == pt:
                                matched = ph
                                break
                        if matched and raw_rms > 170.0:
                            self._part_hits[matched] = self._part_hits.get(matched, 0) + 1
                            if self._part_hits[matched] >= 4:
                                if TEST:
                                    log(f"confirmed-partial: {part!r}")
                                self._fire(matched)
                        else:
                            self._part_hits.clear()
            except Exception as e:
                log(f"voice error: {e!r}")


# ── Exact-Path Process Tracker (Low CPU on i3) ───────────────────────────────
class JarvisProcessTracker:
    def __init__(self):
        self._tracked_pid = None
        self._last_scan = 0.0
        self._cached_running = False

    def register_pid(self, pid: int):
        self._tracked_pid = pid
        self._cached_running = True
        self._last_scan = time.monotonic()

    def is_running(self) -> bool:
        now = time.monotonic()
        try:
            import psutil
        except Exception:
            return False

        # Fast path: check tracked PID first
        if self._tracked_pid is not None:
            if psutil.pid_exists(self._tracked_pid):
                try:
                    p = psutil.Process(self._tracked_pid)
                    if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                        return True
                except Exception:
                    pass
            self._tracked_pid = None

        # Slow scan at most once every 2.5 seconds (exact MAIN_SCRIPT path match)
        if (now - self._last_scan) < 2.5:
            return self._cached_running

        self._last_scan = now
        target = str(MAIN_SCRIPT).lower()
        found = False
        try:
            for p in psutil.process_iter(["pid", "cmdline"]):
                cmd = p.info.get("cmdline") or []
                for arg in cmd:
                    try:
                        if str(Path(arg).resolve()).lower() == target:
                            self._tracked_pid = p.info["pid"]
                            found = True
                            break
                    except Exception:
                        if target in str(arg).lower():
                            self._tracked_pid = p.info["pid"]
                            found = True
                            break
                if found:
                    break
        except Exception:
            pass
        self._cached_running = found
        return found


# ── Windows Startup Registry Helper ──────────────────────────────────────────
def is_startup_enabled() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ) as k:
            winreg.QueryValueEx(k, "JarvisClapLauncher")
            return True
    except Exception:
        return False


def set_startup(enable: bool):
    if os.name != "nt":
        return
    try:
        import winreg
        py = sys.executable
        if py.lower().endswith("python.exe"):
            pyw = py[:-10] + "pythonw.exe"
            if Path(pyw).exists():
                py = pyw
        cmd = f'"{py}" "{Path(__file__).resolve()}"'
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
            if enable:
                winreg.SetValueEx(k, "JarvisClapLauncher", 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(k, "JarvisClapLauncher")
                except FileNotFoundError:
                    pass
        log(f"Windows startup {'enabled' if enable else 'disabled'}.")
    except Exception as e:
        log(f"Startup toggle error: {e!r}")


# ── Main Launcher Application ────────────────────────────────────────────────
def _bring_to_front(pid):
    if os.name != 'nt': return
    u32 = ctypes.windll.user32
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    for _ in range(40):
        time.sleep(0.25)
        found = []
        def _cb(hwnd, _lp):
            if u32.IsWindowVisible(hwnd):
                wpid = ctypes.c_ulong()
                u32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
                if wpid.value == pid: found.append(hwnd)
            return True
        u32.EnumWindows(WNDENUMPROC(_cb), 0)
        if found:
            u32.AllowSetForegroundWindow(pid)
            for h in found:
                u32.ShowWindow(h, 9)
                u32.SetWindowPos(h, -1, 0, 0, 0, 0, 3)
                u32.SetWindowPos(h, -2, 0, 0, 0, 0, 3)
                u32.SetForegroundWindow(h)
            return

class LauncherApp:
    def __init__(self):
        self.profile = Profile()
        self.kb_guard = KeyboardActivityGuard(KEY_QUIET)
        self.clap = ClapDetector(self.profile)
        self.voice = VoiceWake(on_wake=self._on_trigger)
        self.tracker = JarvisProcessTracker()

        self.audio_q = queue.Queue(maxsize=24)
        self.paused = False
        self.listening = False
        self.stop_event = threading.Event()
        self._last_trigger = 0.0
        self.tray_icon = None

    def notify(self, title: str, msg: str):
        log(f"[{title}] {msg}")
        if self.tray_icon is not None:
            try:
                self.tray_icon.notify(msg, title)
            except Exception:
                pass

    def launch_jarvis(self, reason: str):
        log(f">>> TRIGGER: {reason}")
        if TEST:
            return
        if self.tracker.is_running():
            log("Jarvis already running; skipping launch.")
            return
        if not MAIN_SCRIPT.exists():
            log(f"main.py not found at {MAIN_SCRIPT}")
            return
        py = sys.executable
        if py.lower().endswith("python.exe"):
            pyw = py[:-10] + "pythonw.exe"
            if Path(pyw).exists():
                py = pyw
        try:
            flags = 0
            if os.name == "nt":
                flags = subprocess.CREATE_NEW_PROCESS_GROUP
            proc = subprocess.Popen(
                [py, str(MAIN_SCRIPT)],
                cwd=str(ROOT),
                creationflags=flags,
                close_fds=True,
            )
            self.tracker.register_pid(proc.pid); threading.Thread(target=_bring_to_front, args=(proc.pid,), daemon=True).start()
            log(f"Launched Jarvis main.py (PID {proc.pid})")
        except Exception as e:
            log(f"Launch error: {e!r}")

    def _on_trigger(self, reason: str):
        now = time.monotonic()
        if (now - self._last_trigger) < 2.5:
            return
        self._last_trigger = now
        self.launch_jarvis(reason)

    def _start_ipc_server(self):
        """Native PyQt6 QLocalServer matching core/clap_ipc.py (HUD SETUP drawer)."""
        def _serve():
            try:
                from PyQt6.QtCore import QCoreApplication, QTimer
                from PyQt6.QtNetwork import QLocalServer
                from core import clap_ipc
                qapp = QCoreApplication.instance() or QCoreApplication([])
                name = clap_ipc.server_name()
                QLocalServer.removeServer(name)
                srv = QLocalServer()
                if not srv.listen(name):
                    log(f"QLocalServer failed on {name}"); return
                def _on_conn():
                    while srv.hasPendingConnections():
                        conn = srv.nextPendingConnection()
                        if conn and conn.waitForReadyRead(500):
                            cmd = bytes(conn.readAll()).decode("utf-8", "ignore").strip().lower()
                            if cmd == "ping": rep = "pong"
                            elif cmd == "status":
                                rep = json.dumps({"listening": self.listening, "paused": self.paused, "jarvis": self.tracker.is_running(), "pattern": "2", "preloaded": False})
                            elif cmd == "show":
                                self.notify("Jarvis Launcher", "Ultra-Hybrid v5 is already running in System Tray."); rep = "ok"
                            elif cmd == "pause": self.paused = True; rep = "ok"
                            elif cmd == "resume": self.paused = False; rep = "ok"
                            elif cmd == "quit":
                                rep = "ok"
                                self.stop_event.set()
                                if self.tray_icon:
                                    try: self.tray_icon.stop()
                                    except Exception: pass
                                QTimer.singleShot(150, qapp.quit)
                            else: rep = "err"
                            conn.write((rep + "\n").encode("utf-8"))
                            conn.flush(); conn.waitForBytesWritten(300)
                        if conn: conn.disconnectFromServer()
                srv.newConnection.connect(_on_conn)
                t = QTimer(); t.timeout.connect(lambda: qapp.quit() if self.stop_event.is_set() else None); t.start(500)
                log(f"QLocalServer IPC active: {name}")
                qapp.exec()
                srv.close()
            except Exception as e: log(f"IPC error: {e!r}")
        threading.Thread(target=_serve, daemon=True).start()

    def _dsp_worker(self):
        """Dedicated worker thread — keeps PortAudio callback 100% real-time."""
        while not self.stop_event.is_set():
            try:
                x, now = self.audio_q.get(timeout=0.3)
            except queue.Empty:
                continue
            if self.paused:
                continue
            typing = self.kb_guard.is_typing(now)
            trig = self.clap.feed(x, now, typing=typing)
            if trig:
                self._on_trigger(f"2 {trig}")
            self.voice.feed(x)

    def run_audio(self):
        import sounddevice as sd

        if not TEST:
            self._start_ipc_server()
        threading.Thread(target=self._dsp_worker, daemon=True).start()

        zero_frames = 0

        def callback(indata, frames, time_info, status):
            nonlocal zero_frames
            if self.paused or self.stop_event.is_set():
                return
            x = indata[:, 0].copy()
            if float(np.max(np.abs(x))) == 0.0:
                zero_frames += 1
            else:
                zero_frames = 0
            try:
                self.audio_q.put_nowait((x, time.monotonic()))
            except queue.Full:
                try:
                    self.audio_q.get_nowait()
                    self.audio_q.put_nowait((x, time.monotonic()))
                except Exception:
                    pass

        while not self.stop_event.is_set():
            if not TEST and (self.paused or self.tracker.is_running()):
                self.listening = False
                self.voice.reset()
                self.clap.reset()
                time.sleep(0.6)
                continue
            try:
                zero_frames = 0
                with sd.InputStream(
                    samplerate=RATE, blocksize=BLOCK, channels=1,
                    dtype="float32", callback=callback
                ):
                    self.listening = True
                    log("Mic active (Ultra-Hybrid v5 | Zero-Hook | Clipboard-Safe).")
                    while not self.stop_event.is_set():
                        if not TEST and (self.paused or self.tracker.is_running()):
                            break
                        if zero_frames > 160:  # ~5 seconds of dead/zero mic after sleep/wake
                            log("Dead mic stream detected; reconnecting audio device...")
                            break
                        time.sleep(0.35)
            except Exception as e:
                log(f"Audio stream error: {e!r}")
                time.sleep(2.0)
            finally:
                self.listening = False


# ── System Tray UI ───────────────────────────────────────────────────────────
def run_tray(app: LauncherApp):
    try:
        import pystray
        from PIL import Image, ImageDraw
    except Exception:
        log("pystray/PIL not installed; running headless.")
        app.run_audio()
        return

    threading.Thread(target=app.run_audio, daemon=True).start()

    img = Image.new("RGBA", (64, 64), (10, 18, 36, 255))
    d = ImageDraw.Draw(img)
    d.ellipse((6, 6, 58, 58), outline=(0, 220, 255, 255), width=5)
    d.ellipse((22, 22, 42, 42), fill=(0, 220, 255, 255))

    def set_sens(level):
        def _inner(icon, item):
            app.profile.data["sensitivity"] = level
            app.profile.save()
            app.notify("Jarvis Launcher", f"Sensitivity set to {level.upper()}")
        return _inner

    def toggle_pause(icon, item):
        app.paused = not app.paused
        app.notify("Jarvis Launcher", "Paused" if app.paused else "Resumed")

    def toggle_startup(icon, item):
        set_startup(not is_startup_enabled())

    def train(slot, label):
        def _inner(icon, item):
            app.notify("Training Mode", f"Do 5 clear {label}s now (beep on each capture)...")
            app.clap.start_learning(
                slot,
                count=5,
                on_done=lambda s: app.notify("Training Complete", f"{label} profile saved!"),
            )
        return _inner

    def launch_now(icon, item):
        app.launch_jarvis("tray manual launch")

    def quit_app(icon, item):
        app.stop_event.set()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Launch Jarvis Now", launch_now),
        pystray.MenuItem(lambda item: "Resume" if app.paused else "Pause", toggle_pause),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Sensitivity: Low", set_sens("low"), checked=lambda item: app.profile.data["sensitivity"] == "low"),
        pystray.MenuItem("Sensitivity: Normal", set_sens("normal"), checked=lambda item: app.profile.data["sensitivity"] == "normal"),
        pystray.MenuItem("Sensitivity: High", set_sens("high"), checked=lambda item: app.profile.data["sensitivity"] == "high"),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Train Clap (5x)", train("clap_template", "Clap")),
        pystray.MenuItem("Train Chutki (5x)", train("snap_template", "Chutki")),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Start with Windows", toggle_startup, checked=lambda item: is_startup_enabled()),
        pystray.MenuItem("Exit", quit_app),
    )
    icon = pystray.Icon("JarvisHybridV5", img, "Jarvis Ultra-Hybrid v5", menu)
    app.tray_icon = icon
    icon.run()


if __name__ == "__main__":
    mutex = acquire_single_instance()
    if mutex is False:
        log("Another instance of Ultra-Hybrid v5 is already running. Exiting.")
        sys.exit(0)

    app = LauncherApp()
    if TEST:
        log("TEST MODE (v5) - 2 clap / 2 chutki / 'Hey Jarvis' / 'Wake up Jarvis'. Ctrl+C to stop.")
        try:
            app.run_audio()
        except KeyboardInterrupt:
            app.stop_event.set()
    else:
        run_tray(app)
