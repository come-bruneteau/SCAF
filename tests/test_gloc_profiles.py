"""Regression checks for artistic preview profiles and vignette geometry."""
import inspect
import unittest
from plugins.vr_hud.gloc.engine import GlocEngine
from plugins.vr_hud.gloc.profiles import PROFILES, preview_geometry


class GlocProfileTests(unittest.TestCase):
    def test_cinematic_is_preview_default(self):
        from plugins.vr_hud.gloc.preview import Preview
        self.assertEqual(inspect.signature(Preview).parameters["profile"].default, "cinematic")

    def test_stronger_presets_on_recorded_g(self):
        # Representative sustained 4G section; do not infer physiological loss of consciousness.
        values = {}
        for name, config in PROFILES.items():
            eng = GlocEngine(config)
            eng.update(0, 4.0)
            values[name] = eng.update(6.0 / 3, 4.0).intensity
        self.assertLess(values["standard"], values["enhanced"])
        self.assertLess(values["enhanced"], values["cinematic"])

    def test_zero_effect_starts_at_screen_boundary(self):
        self.assertEqual(preview_geometry(0, 960, 540), (480, 270))

    def test_visible_even_with_small_nonzero_intensity(self):
        x, y = preview_geometry(0.1, 960, 540)
        self.assertLess(x, 480)
        self.assertLess(y, 270)

    def test_high_intensity_has_small_center_opening(self):
        x, y = preview_geometry(1, 960, 540)
        self.assertAlmostEqual(x, 105.6)
        self.assertAlmostEqual(y, 59.4)

    def test_invalid_visual_inputs_rejected(self):
        for i in (-0.1, 1.01):
            with self.assertRaises(ValueError):
                preview_geometry(i, 960, 540)
        with self.assertRaises(ValueError):
            preview_geometry(0.3, 0, 540)


if __name__ == '__main__':
    unittest.main()
