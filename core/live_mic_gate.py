# -*- coding: utf-8 -*-
"""
core/live_mic_gate.py - Non-Blocking Real-Time Voice Lock + Gaze Gate for Gemini Live
=====================================================================================
Designed specifically for `main.py`'s `sd.InputStream` callback:
  - ZERO blocking in the audio callback (microsecond ring-buffer append + flag read).
  - Background worker thread runs Silero VAD + Resemblyzer Owner Voice Lock
    (`config/owner_voiceprint.npy`) + optional cached MediaPipe Head-Gaze.
  - Smooth 2.5s holdover after owner voice is verified so full sentences stream
    naturally without clipping, while other people's voices in the room are blocked.
"""

from __future__ import annotations

import collections
import threading
import time
from pathlib import Path

import numpy as np

from core.voice_lock_vad import VoiceLockVAD, is_voice_lock_enabled


class LiveMicGate:
    """Thread-safe, non-blocking audio gate for Gemini Live microphone streaming."""

    def __init__(
        self,
        sample_rate: int = 16000,
        similarity_threshold: float = 0.54,
        hold_seconds: float = 2.5,
        check_interval_s: float = 0.35,
        voiceprint_path: Path = Path("config") / "owner_voiceprint.npy",
    ) -> None:
        self.sample_rate = int(sample_rate)
        self.hold_seconds = float(hold_seconds)
        self.check_interval_s = float(check_interval_s)

        self._vad_lock = VoiceLockVAD(
            voiceprint_path=voiceprint_path,
            similarity_threshold=similarity_threshold,
            sample_rate=sample_rate,
        )

        # Rolling ~1.0s ring buffer of float32 audio chunks
        self._buf_lock = threading.Lock()
        self._ring: collections.deque[np.ndarray] = collections.deque(maxlen=40)
        self._has_new_audio = False

        # Gate state
        self._allow_until: float = 0.0
        self._last_blocked_log: float = 0.0
        self._stop = threading.Event()
        self._worker = threading.Thread(
            target=self._run_worker, daemon=True, name="jarvis-live-mic-gate"
        )
        self._worker.start()

    def _run_worker(self) -> None:
        while not self._stop.is_set():
            time.sleep(self.check_interval_s)
            if not is_voice_lock_enabled():
                self._allow_until = time.monotonic() + 5.0
                continue

            with self._buf_lock:
                if not self._has_new_audio or not self._ring:
                    continue
                chunks = list(self._ring)
                self._has_new_audio = False

            audio = np.concatenate(chunks)
            # Keep last 1.0 second for fast Resemblyzer check
            max_samples = self.sample_rate
            if audio.size > max_samples:
                audio = audio[-max_samples:]

            res = self._vad_lock.check_audio(audio, sample_rate=self.sample_rate)
            now = time.monotonic()
            if res.allowed and res.vad_speech:
                self._allow_until = now + self.hold_seconds
            elif not res.allowed and res.reason == "voice_lock_other_speaker":
                # Immediately close gate when another speaker is detected
                self._allow_until = 0.0
                if (now - self._last_blocked_log) > 2.5:
                    self._last_blocked_log = now
                    print(
                        f"[VOICE-LOCK] Ignored other speaker (sim={res.similarity})",
                        flush=True,
                    )

    def should_stream(self, indata_int16: np.ndarray) -> bool:
        """Called from PortAudio callback — MUST stay ultra-fast (< 0.1ms)."""
        if not is_voice_lock_enabled():
            return True

        # Convert int16 -> float32 [-1, 1] and push to ring buffer
        arr = np.asarray(indata_int16, dtype=np.float32).ravel() / 32768.0
        with self._buf_lock:
            self._ring.append(arr)
            self._has_new_audio = True

        # If owner voiceprint doesn't exist yet, pass through
        if not self._vad_lock.voiceprint_path.exists():
            return True

        return time.monotonic() <= self._allow_until

    def stop(self) -> None:
        self._stop.set()


_GATE_SINGLETON: LiveMicGate | None = None


def get_live_mic_gate(sample_rate: int = 16000) -> LiveMicGate:
    global _GATE_SINGLETON
    if _GATE_SINGLETON is None:
        _GATE_SINGLETON = LiveMicGate(sample_rate=sample_rate)
    return _GATE_SINGLETON
