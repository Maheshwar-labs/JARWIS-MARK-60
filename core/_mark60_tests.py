"""Tests for Mark 60: run trace, power profile, usage report, skills, data-dir migration.
Run:  python -m unittest core._mark60_tests -v
They use temp folders and a fake config store - no real user data is touched."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class _Env(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self._tmp.name

    def tearDown(self):
        if self._old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self._old
        self._tmp.cleanup()


class TraceLogTests(_Env):
    def test_record_and_summary(self):
        from core import trace_log
        trace_log.record("alpha", 120, True)
        trace_log.record("alpha", 80, True)
        trace_log.record("beta", 500, False, "boom")
        s = trace_log.summary(1)
        self.assertEqual(s["total_runs"], 3)
        self.assertEqual(s["most_used"][0]["name"], "alpha")
        self.assertEqual(s["slowest"][0]["name"], "beta")
        self.assertEqual(s["failing"][0]["name"], "beta")

    def test_record_never_raises(self):
        from core import trace_log
        trace_log.record(None, "not-a-number", "x")  # must not raise


class _FakeCfg:
    def __init__(self):
        self.enabled, self.cfg = {}, {}

    def get_plugin_enabled(self, n, default=True):
        return self.enabled.get(n, default)

    def save_plugin_enabled(self, n, v):
        self.enabled[n] = v

    def get_plugin_config(self, ns):
        return dict(self.cfg.get(ns, {}))

    def save_plugin_config(self, ns, vals):
        self.cfg.setdefault(ns, {}).update(vals)


class PowerProfileTests(unittest.TestCase):
    def test_lite_then_full_restores(self):
        from plugins import power_profile as pp
        fake = _FakeCfg()
        fake.enabled["face_lock"] = True
        pp._cfg = lambda: fake
        pp.run({"mode": "lite"})
        self.assertFalse(fake.enabled["face_lock"])
        self.assertIn("lite", pp.run({"mode": "status"}))
        pp.run({"mode": "full"})
        self.assertTrue(fake.enabled["face_lock"])

    def test_bad_mode_is_polite(self):
        from plugins import power_profile as pp
        pp._cfg = lambda: _FakeCfg()
        self.assertIn("lite, full or status", pp.run({"mode": "turbo"}))

    def test_heavy_list_never_contains_itself(self):
        from plugins import power_profile as pp
        self.assertNotIn("power_profile", pp.HEAVY)


class UsageReportTests(_Env):
    def test_empty_and_filled(self):
        from plugins import usage_report as ur
        from core import trace_log
        self.assertIn("No plugin runs", ur.run({}))
        trace_log.record("alpha", 10, True)
        self.assertIn("1 plugin runs", ur.run({}))


class SkillsTests(_Env):
    def test_six_original_skills_load(self):
        import core.skills_engine as m
        eng = [v for k, v in vars(m).items() if isinstance(v, type) and "Engine" in k][0]()
        eng.reload_skills()
        names = {s["name"] for s in eng.list_skills()}
        for n in ("code-review", "debugging", "git-workflow",
                  "performance-profiler", "security-review", "test-writing"):
            self.assertIn(n, names)


class MigrationTests(_Env):
    def test_legacy_folder_is_moved_over(self):
        legacy = Path(self._tmp.name) / ("Brahma" + "AI")
        (legacy / "config").mkdir(parents=True)
        (legacy / "config" / "k.json").write_text("{}")
        from core.user_paths import get_user_data_dir
        d = get_user_data_dir()
        self.assertEqual(d.name, "JarvisAI")
        self.assertTrue((d / "config" / "k.json").exists())


if __name__ == "__main__":
    unittest.main()
