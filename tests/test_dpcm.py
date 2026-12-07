import unittest

import numpy as np
from PIL import Image

from python_image_studio.dpcm import PREDICTORS, dpcm_roundtrip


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
