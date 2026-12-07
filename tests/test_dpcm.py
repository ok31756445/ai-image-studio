import unittest

import numpy as np
from PIL import Image

from python_image_studio.dpcm import PREDICTORS, _decode, dpcm_roundtrip, simulate_dpcm_channel


class DPCMTest(unittest.TestCase):
    def test_nine_bits_preserve_every_gray_value(self):
        source = np.tile(np.arange(256, dtype=np.uint8), (3, 1))
        source[1] = source[1, ::-1]
        for model in PREDICTORS:
            reference, decoded = dpcm_roundtrip(Image.fromarray(source), model, 9)
            np.testing.assert_array_equal(reference, decoded)

    def test_low_rate_uses_reconstructed_neighbors(self):
        source = Image.fromarray(np.array([[140, 150, 190]], dtype=np.uint8))
        _, decoded = dpcm_roundtrip(source, "left", 3)
        np.testing.assert_array_equal(decoded, [[128, 128, 213]])

    def test_model_and_bits_are_validated(self):
        source = Image.new("L", (2, 2))
        for model, bits in (("missing", 4), ("left", 1), ("mean", 10)):
            with self.subTest(model=model, bits=bits), self.assertRaises(ValueError):
                dpcm_roundtrip(source, model, bits)

    def test_zero_error_channel_matches_clean_reconstruction(self):
        source = Image.fromarray(np.arange(35, dtype=np.uint8).reshape(5, 7))
        _, clean, noisy, flips = simulate_dpcm_channel(source, "mean", 4, 0.0, 1)
        self.assertEqual(flips, 0)
        np.testing.assert_array_equal(clean, noisy)

    def test_same_seed_repeats_the_channel_errors(self):
        source = Image.new("L", (16, 16), 128)
        first = simulate_dpcm_channel(source, "left", 5, 0.05, 1)
        second = simulate_dpcm_channel(source, "left", 5, 0.05, 1)
        self.assertGreater(first[3], 0)
        self.assertEqual(first[3], second[3])
        np.testing.assert_array_equal(first[2], second[2])

    def test_one_changed_code_can_affect_following_pixels(self):
        codes = np.array([[7, 6, 7, 7]], dtype=np.uint16)
        np.testing.assert_array_equal(_decode(codes, "left", 4), [[128, 92, 92, 92]])
