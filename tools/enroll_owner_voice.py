# -*- coding: utf-8 -*-
"""
enroll_owner_voice.py - 10-Second Owner Voiceprint Enrollment for Jarvis Mark 60
================================================================================
Records 10 seconds of your normal speaking voice from the default microphone,
builds a 256-dim Resemblyzer voice embedding, and saves it to:
    config/owner_voiceprint.npy
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000
DURATION_SEC = 10
OUT_PATH = Path("config") / "owner_voiceprint.npy"


def record_audio(duration_s: int = DURATION_SEC, sr: int = SAMPLE_RATE) -> np.ndarray:
    try:
        import sounddevice as sd
        print(f"\n[MIC] Recording {duration_s} seconds using sounddevice...")
        print(">>> Ab 10 second tak normal aawaz mein bolo (jaise: 'Hey Jarvis, aaj ka mausam kaisa hai, open Chrome, volume up kar do')...")
        audio = sd.rec(int(duration_s * sr), samplerate=sr, channels=1, dtype="float32")
        for sec in range(duration_s, 0, -1):
            print(f"    Remaining: {sec:2d}s...", end="\r", flush=True)
            time.sleep(1)
        sd.wait()
        print("\n[MIC] Recording complete!")
        return audio.ravel()
    except Exception as e_sd:
        print(f"[INFO] sounddevice unavailable ({e_sd}), trying PyAudio...")

    import pyaudio
    pa = pyaudio.PyAudio()
    chunk = 1024
    stream = pa.open(format=pyaudio.paInt16, channels=1, rate=sr, input=True, frames_per_buffer=chunk)
    print(f"\n[MIC] Recording {duration_s} seconds using PyAudio...")
    print(">>> Ab 10 second tak normal aawaz mein bolo...")
    frames = []
    total_chunks = int(sr / chunk * duration_s)
    for _ in range(total_chunks):
        frames.append(stream.read(chunk, exception_on_overflow=False))
    stream.stop_stream()
    stream.close()
    pa.terminate()
    print("[MIC] Recording complete!")
    pcm = np.frombuffer(b"".join(frames), dtype=np.int16).astype(np.float32) / 32768.0
    return pcm


def main() -> None:
    print("============================================================")
    print("   JARVIS MARK 60 - OWNER VOICE LOCK ENROLLMENT (10 SEC)    ")
    print("============================================================")
    audio = record_audio()

    print("[AI] Extracting your unique 256-D voiceprint (Resemblyzer CPU)...")
    from resemblyzer import VoiceEncoder, preprocess_wav

    wav = preprocess_wav(audio, source_sr=SAMPLE_RATE)
    if wav.size < SAMPLE_RATE * 2:
        print("[ERROR] Aawaz bahut kam record hui! Mic check karke dobara chalao.", file=sys.stderr)
        sys.exit(1)

    encoder = VoiceEncoder("cpu")
    embed = encoder.embed_utterance(wav).astype(np.float32)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    np.save(str(OUT_PATH), embed)
    print(f"\n[SUCCESS] Owner voiceprint saved to: {OUT_PATH.resolve()}")
    print("Ab Jarvis sirf tumhari aawaz ko priority dega aur background logon ko ignore karega!")


if __name__ == "__main__":
    main()
