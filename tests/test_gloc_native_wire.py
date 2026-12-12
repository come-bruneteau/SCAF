import math
import struct
import unittest
from plugins.vr_hud.gloc.native_wire import (encode_intensity, decode_intensity,
                                             MAGIC, FORMAT, SIZE)


class NativeWireTests(unittest.TestCase):
    def test_wire_size(self):
        self.assertEqual(SIZE, 16)

    def test_active_round_trip(self):
        seq, intensity, active = decode_intensity(encode_intensity(42, .789))
        self.assertEqual(seq, 42)
        self.assertAlmostEqual(intensity, .789, places=6)
        self.assertTrue(active)

    def test_disabled_zeroes_intensity(self):
        self.assertEqual(decode_intensity(encode_intensity(1, .9, active=False)), (1, 0, False))

    def test_min_max(self):
        for intensity in (0, 1):
            self.assertEqual(decode_intensity(encode_intensity(0xFFFFFFFF, intensity))[1], intensity)

    def test_bad_values(self):
        for value in (float("nan"), float("inf"), -1, 1.1, True):
            with self.assertRaises(ValueError):
                encode_intensity(1, value)

    def test_bad_sequence(self):
        for value in (-1, 0x100000000, 1.0, True):
            with self.assertRaises(ValueError):
                encode_intensity(value, .2)

    def test_invalid_magic_or_flags(self):
        for raw in (struct.pack(FORMAT, b"NOPE", 1, .5, 1),
                    struct.pack(FORMAT, MAGIC, 1, .5, 2),
                    struct.pack(FORMAT, MAGIC, 1, float("nan"), 1)):
            with self.assertRaises(ValueError):
                decode_intensity(raw)

    def test_truncated(self):
        with self.assertRaises(ValueError):
            decode_intensity(encode_intensity(1, .2)[:10])


if __name__ == "__main__":
    unittest.main()
