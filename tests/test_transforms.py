import unittest

import numpy as np
from PIL import Image

from python_image_studio.core import psnr
from python_image_studio.dct import DCTResult, forward_dct, inverse_dct, quantize_dct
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

    def test_quantization_rounds_coefficients_without_changing_source(self):
        coefficients = np.zeros((1, 1, 8, 8), dtype=np.float32)
        coefficients[0, 0, 0, :4] = [259, 18, -18, -15]
        result = DCTResult(np.zeros((8, 8), dtype=np.uint8), coefficients)

        quantized = quantize_dct(result, 32)

        np.testing.assert_array_equal(quantized.coefficients[0, 0, 0, :4], [256, 32, -32, 0])
        np.testing.assert_array_equal(result.coefficients[0, 0, 0, :4], [259, 18, -18, -15])

    def test_quantized_reconstruction_has_measurable_error(self):
        pixels = np.random.default_rng(11).integers(0, 256, (13, 21), dtype=np.uint8)
        result = forward_dct(Image.fromarray(pixels))
        mild_score, mild_mse = psnr(pixels, inverse_dct(quantize_dct(result, 16)))
        strong_score, strong_mse = psnr(pixels, inverse_dct(quantize_dct(result, 128)))

        self.assertGreater(mild_mse, 0)
        self.assertGreater(strong_mse, mild_mse)
        self.assertLess(strong_score, mild_score)

    def test_quantization_rejects_invalid_steps(self):
        result = forward_dct(Image.new("L", (8, 8)))
        for step in (0, 256, 1.5):
            with self.subTest(step=step), self.assertRaises(ValueError):
                quantize_dct(result, step)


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
