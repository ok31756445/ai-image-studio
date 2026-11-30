import unittest

import numpy as np
from PIL import Image

from python_image_studio.dct import forward_dct, inverse_dct
from python_image_studio.permutation import permute_pixels


class DCTTest(unittest.TestCase):
    def test_constant_block_has_only_dc_coefficient(self):
        image = Image.new("L", (8, 8), 160)
        result = forward_dct(image)
        expected = np.zeros((8, 8))
        expected[0, 0] = 256
        np.testing.assert_allclose(result.coefficients[0, 0], expected, atol=1e-4)

    def test_color_source_reconstructs_grayscale_with_unaligned_dimensions(self):
        pixels = np.random.default_rng(11).integers(0, 256, (13, 21, 3), dtype=np.uint8)
        image = Image.fromarray(pixels)
        result = forward_dct(image)
        self.assertEqual(result.coefficients.shape, (2, 3, 8, 8))
        self.assertEqual(result.preview.shape, (16, 24))
        np.testing.assert_array_equal(inverse_dct(result), np.asarray(image.convert("L")))


class PermutationTest(unittest.TestCase):
    def test_square_matches_reference_matrix(self):
        pixels = np.arange(128 * 128).reshape(128, 128)
        k = 2
        actual = permute_pixels(pixels, k, 1)
        for x, y in [(0, 0), (0, 1), (1, 0), (127, 63), (2, 9)]:
            px = (x + y) % 128
            py = (k * x + (k + 1) * y) % 128
            self.assertEqual(actual[py, px], pixels[y, x])

    def test_rounds_match_repeated_application(self):
        pixels = np.arange(35).reshape(5, 7)
        repeated = pixels
        for _ in range(9):
            repeated = permute_pixels(repeated, 2, 1)
        np.testing.assert_array_equal(permute_pixels(pixels, 2, 9), repeated)

    def test_rectangular_rgba_round_trip(self):
        pixels = np.arange(5 * 11 * 4, dtype=np.uint8).reshape(5, 11, 4)
        scrambled = permute_pixels(pixels, 2, 19)
        self.assertFalse(np.array_equal(scrambled, pixels))
        np.testing.assert_array_equal(permute_pixels(scrambled, 2, 19, inverse=True), pixels)
