"""Safety-oriented regression checks for the experimental, isolated G-load engine."""
from __future__ import annotations

import math
import unittest
from plugins.vr_hud.gloc.engine import GlocConfig, GlocEngine
from plugins.vr_hud.gloc.demo import run


class GlocTests(unittest.TestCase):
    def test_baseline_remains_clear(self):
        eng = GlocEngine()
        for i in range(80):
            frame = eng.update(i * .1, 1.0)
        self.assertEqual(frame.intensity, 0.0)

    def test_high_load_builds_up(self):
        eng = GlocEngine()
        eng.update(0, 7.5)
        a = eng.update(1.0, 7.5).intensity
        b = eng.update(2.0, 7.5).intensity
        self.assertGreater(a, 0)
        self.assertGreater(b, a)

    def test_no_instant_effect_on_first_sample(self):
        self.assertEqual(GlocEngine().update(1.0, 10.0).intensity, 0.0)

    def test_recovery_is_gradual(self):
        eng = GlocEngine()
        eng.update(0, 7.5)
        peak = eng.update(2, 7.5).intensity
        after = eng.update(2.5, 1.0).intensity
        self.assertGreater(after, 0)
        self.assertLess(after, peak)

    def test_negative_g_does_not_drive_positive_gloc(self):
        eng = GlocEngine()
        eng.update(0, -3)
        self.assertEqual(eng.update(2, -3).intensity, 0)

    def test_sample_rate_invariance(self):
        a, b = GlocEngine(), GlocEngine()
        a.update(0, 7.5)
        b.update(0, 7.5)
        fa = a.update(2, 7.5)
        for i in range(1, 21):
            fb = b.update(i / 10, 7.5)
        self.assertAlmostEqual(fa.intensity, fb.intensity, places=10)

    def test_large_gap_resets(self):
        eng = GlocEngine()
        eng.update(0, 8)
        eng.update(2, 8)
        f = eng.update(7, 8)
        self.assertEqual(f.reason, 'stale_gap')
        self.assertEqual(f.intensity, 0)

    def test_backward_time_resets(self):
        eng = GlocEngine()
        eng.update(2, 8)
        eng.update(3, 8)
        f = eng.update(0, 8)
        self.assertEqual(f.reason, 'time_reset')
        self.assertEqual(f.intensity, 0)

    def test_missing_g_clears_effect(self):
        eng = GlocEngine()
        eng.update(0, 8)
        eng.update(1, 8)
        f = eng.update(2, None)
        self.assertFalse(f.valid)
        self.assertEqual(f.intensity, 0)

    def test_nan_g_clears_effect(self):
        eng = GlocEngine()
        eng.update(0, 8)
        eng.update(1, 8)
        self.assertEqual(eng.update(2, math.nan).intensity, 0)

    def test_inf_time_rejected(self):
        with self.assertRaises(ValueError):
            GlocEngine().update(math.inf, 1)

    def test_bad_config_rejected(self):
        for kwargs in ({'onset_g': 6, 'full_g': 5}, {'rise_tau_s': 0}, {'max_gap_s': -.5}, {'output_gamma': math.nan}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                GlocConfig(**kwargs)

    def test_duplicate_timestamp_no_effect_change(self):
        eng = GlocEngine()
        eng.update(0, 8)
        a = eng.update(1, 8)
        b = eng.update(1, 1)
        self.assertEqual(a.intensity, b.intensity)

    def test_intensity_bounds(self):
        eng = GlocEngine()
        eng.update(0, 99)
        for i in range(1, 300):
            f = eng.update(i*.1, 99)
            self.assertTrue(0 <= f.exposure <= 1)
            self.assertTrue(0 <= f.intensity <= 1)

    def test_synthetic_scenario(self):
        rows = run()
        self.assertEqual(len(rows), 240)
        self.assertTrue(any(row[3] > 0.3 for row in rows))
        self.assertLess(rows[-1][3], rows[159][3])

    def test_invalid_scenario_step(self):
        for step in (0, -1, 2):
            with self.assertRaises(ValueError):
                run(step)


if __name__ == '__main__':
    unittest.main()
