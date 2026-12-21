# -*- coding: utf-8 -*-
"""
tests/test_voicelock_v3.py - Unit Tests for Voice Lock + Silero VAD v3
"""

import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.voice_lock_vad import VoiceLockVAD, cosine_similarity


class TestVoiceLockV3(unittest.TestCase):
    def test_cosine_similarity_math(self) -> None:
        v1 = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        v2 = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        v3 = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        self.assertAlmostEqual(cosine_similarity(v1, v2), 1.0, places=5)
        self.assertAlmostEqual(cosine_similarity(v1, v3), 0.0, places=5)

    def test_silence_rejected_by_vad(self) -> None:
        gate = VoiceLockVAD(voiceprint_path=Path("nonexistent_vp.npy"))
        silent = np.zeros(16000, dtype=np.float32)
        res = gate.check_audio(silent)
        self.assertFalse(res.allowed)
        self.assertEqual(res.reason, "silero_vad_no_speech")

    def test_no_audio_passed_gracefully_allows(self) -> None:
        gate = VoiceLockVAD(voiceprint_path=Path("nonexistent_vp.npy"))
        res = gate.check_audio(None)
        self.assertTrue(res.allowed)
        self.assertEqual(res.reason, "no_raw_audio_passed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
