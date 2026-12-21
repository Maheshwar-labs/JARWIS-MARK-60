# -*- coding: utf-8 -*-
"""
tests/test_pro_engine.py - Self-Verification Unit Test Suite for ProVoiceEngine v2
"""

import math
import struct
import tempfile
import unittest
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.voice_dsp import IntelligentBargeInFSM, analyze_pcm16_frame
from core.turn_intelligence import InterruptedContext, LatencyTelemetry, classify_user_utterance
from core.dual_engine_router import CircuitBreaker, DualEngineRouter


def _make_sine_pcm16(freq_hz: float, amp: int, duration_ms: int = 20, sr: int = 16000) -> bytes:
    n = int(sr * duration_ms / 1000)
    samples = [int(amp * math.sin(2.0 * math.pi * freq_hz * i / sr)) for i in range(n)]
    return struct.pack(f"<{n}h", *samples)


def _make_silence_pcm16(amp: int = 40, duration_ms: int = 20, sr: int = 16000) -> bytes:
    n = int(sr * duration_ms / 1000)
    samples = [amp if (i % 2 == 0) else -amp for i in range(n)]
    return struct.pack(f"<{n}h", *samples)


class TestVoiceDSP(unittest.TestCase):
    def test_rejects_ambient_noise_and_short_hmm(self) -> None:
        fsm = IntelligentBargeInFSM(min_rms_floor=300.0, sustained_ms=400.0, grace_ms=200.0)
        fsm.on_agent_speaking_started(now=10.0)

        # During echo grace window -> must never interrupt
        loud_speech = _make_sine_pcm16(440.0, amp=6000, duration_ms=20)
        hit, _ = fsm.process_frame(loud_speech, now=10.10)
        self.assertFalse(hit)

        # Short 160ms "hmm" burst -> must NOT interrupt
        for step in range(8):
            hit, _ = fsm.process_frame(loud_speech, now=10.30 + step * 0.02)
            self.assertFalse(hit)

        # Follow with silence -> FSM should cleanly reset to IDLE
        quiet = _make_silence_pcm16(amp=50)
        for step in range(12):
            hit, _ = fsm.process_frame(quiet, now=10.50 + step * 0.02)
            self.assertFalse(hit)
        self.assertEqual(fsm.state, fsm.STATE_IDLE)

    def test_triggers_on_sustained_speech(self) -> None:
        fsm = IntelligentBargeInFSM(min_rms_floor=300.0, sustained_ms=400.0, grace_ms=200.0)
        fsm.on_agent_speaking_started(now=20.0)

        loud_speech = _make_sine_pcm16(350.0, amp=7000, duration_ms=20)
        triggered = False
        for step in range(25):  # 500ms sustained voiced speech
            hit, _ = fsm.process_frame(loud_speech, now=20.25 + step * 0.02)
            if hit:
                triggered = True
                break
        self.assertTrue(triggered)

    def test_rejects_high_frequency_hiss_by_zcr(self) -> None:
        # 6000 Hz hiss has ZCR ~ 0.75 (way above speech band 0.28)
        hiss = _make_sine_pcm16(6000.0, amp=8000, duration_ms=20)
        m = analyze_pcm16_frame(hiss, noise_floor=300.0, min_rms_floor=300.0)
        self.assertFalse(m.is_voiced_speech)


class TestTurnIntelligence(unittest.TestCase):
    def test_stop_commands(self) -> None:
        for phrase in ("ruk ja bhai", "chup ho ja", "bas kar", "stop", "रुक जाओ", "सुनो"):
            self.assertEqual(classify_user_utterance(phrase, was_interruption=True), "STOP_FLOOR")

    def test_backchannels(self) -> None:
        for bc in ("hmm", "haan", "achha", "theek hai", "okay", "हाँ"):
            self.assertEqual(classify_user_utterance(bc, was_interruption=True), "BACKCHANNEL")
        # Normal question must NOT be treated as backchannel
        self.assertEqual(
            classify_user_utterance("aaj mausam kaisa hai", was_interruption=True),
            "NORMAL_TURN",
        )

    def test_interrupted_context_and_telemetry(self) -> None:
        ctx = InterruptedContext()
        ctx.record_agent_speech("Sir aaj Physics ka Kinematics chapter revise...")
        ctx.mark_interrupted()
        prefix = ctx.build_context_prefix()
        self.assertIn("interrupted", prefix.lower())
        # Should clear after being consumed once
        self.assertEqual(ctx.build_context_prefix(), "")

        tel = LatencyTelemetry()
        line = tel.record_and_format(280, 310, 200, "groq-whisper", "gemini-2.5")
        self.assertIn("TOTAL=790ms", line)


class TestCircuitBreakerAndConfig(unittest.TestCase):
    def test_circuit_breaker_opens_after_3_failures(self) -> None:
        cb = CircuitBreaker(failure_threshold=3, cooldown_s=30.0)
        self.assertTrue(cb.allow())
        cb.record_failure()
        cb.record_failure()
        self.assertTrue(cb.allow())
        cb.record_failure()
        self.assertFalse(cb.allow())

    def test_config_hot_reload_toggles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_p = Path(td) / "telegram_call_config.json"
            cfg_p.write_text(json.dumps({
                "enable_gemini_engine": False,
                "enable_groq_engine": True,
                "enable_smart_barge_in": True,
                "primary_voice_engine": "groq",
                "groq_api_key": "gsk_test_123",
            }), encoding="utf-8")
            router = DualEngineRouter(config_path=cfg_p)
            c = router.get_config()
            self.assertFalse(c.enable_gemini)
            self.assertTrue(c.enable_groq)
            self.assertEqual(c.primary_engine, "groq")
            self.assertEqual(c.groq_api_key, "gsk_test_123")


if __name__ == "__main__":
    unittest.main(verbosity=2)
