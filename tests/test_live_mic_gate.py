# -*- coding: utf-8 -*-
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.live_mic_gate import LiveMicGate


class TestLiveMicGate(unittest.TestCase):
    def test_gate_non_blocking_and_clean_stop(self) -> None:
        gate = LiveMicGate(voiceprint_path=Path("nonexistent_vp.npy"))
        try:
            chunk = np.zeros((512, 1), dtype=np.int16)
            # Without voiceprint file, passes through cleanly
            self.assertTrue(gate.should_stream(chunk))
        finally:
            gate.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
