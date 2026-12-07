import unittest

import numpy as np
from PIL import Image, features

from python_image_studio.lab_spatial import fractal, jpeg2000, pcm, subsample, vector_quantize
from python_image_studio.lab_wavelet import (
    _embedded_coefficients, _haar, embedded_wavelet, spiht_decode,
    spiht_encode, subband, subband_previews,
)


class LabCodecTest(unittest.TestCase):
    def setUp(self):
        self.pixels = np.random.default_rng(7).integers(0, 256, (23, 39), dtype=np.uint8)
        self.image = Image.fromarray(self.pixels)

    def test_pcm_roundtrip_and_level_count(self):
        _, exact, _ = pcm(self.image, 8)
        _, reduced, _ = pcm(self.image, 2)
        np.testing.assert_array_equal(exact, self.pixels)
        self.assertEqual(len(np.unique(reduced)), 4)

    def test_spatial_and_subband_modes_keep_odd_dimensions(self):
        for codec, settings in ((subsample, (4, True)), (vector_quantize, (8,)),
                                (fractal, (8, 6)), (subband, (16,))):
            with self.subTest(codec=codec.__name__):
                _, restored, details = codec(self.image, *settings)
                self.assertEqual(restored.size, self.image.size)
                self.assertTrue(details)
                self.assertFalse(np.array_equal(restored, self.pixels))

    def test_haar_is_invertible(self):
        source = np.arange(256).reshape(16, 16)
        np.testing.assert_allclose(_haar(_haar(source), inverse=True), source, atol=1e-9)

    def test_embedded_streams_recover_signed_coefficients_at_full_budget(self):
        source = np.random.default_rng(6).integers(-150, 151, (16, 24))
        for method in ("EZW", "SPIHT"):
            with self.subTest(method=method):
                decoded, bits = _embedded_coefficients(source, method, 100_000)
                np.testing.assert_array_equal(decoded, source)
                self.assertGreater(bits, 0)

    def test_embedded_truncation_yields_a_valid_preview(self):
        for method in ("EZW", "SPIHT"):
            with self.subTest(method=method):
                _, decoded, details = embedded_wavelet(self.image, method, 0.25)
                self.assertEqual(decoded.size, self.image.size)
                self.assertEqual(details["位元流"], f"{int(self.pixels.size * 0.25)} bits")

    def test_spiht_decodes_two_prefixes_from_one_stream(self):
        gray, original, stream = spiht_encode(self.image, 2, 4)
        short, _, short_bits = spiht_decode(gray, stream, 100)
        full, coefficients, full_bits = spiht_decode(gray, stream, stream.bits)
        self.assertEqual((short_bits, full_bits), (100, stream.bits))
        self.assertEqual(full.size, self.image.size)
        self.assertFalse(np.array_equal(short, full))
        previews = subband_previews(original, coefficients, stream.levels)
        self.assertEqual([preview.shape for preview in previews], [(32, 48), (32, 48)])

    @unittest.skipUnless(features.check("jpg_2000"), "OpenJPEG unavailable")
    def test_jp2_payload_and_reversible_roundtrip(self):
        source, restored, payload = jpeg2000(self.image, 1)
        self.assertEqual(payload[4:8], b"jP  ")
        np.testing.assert_array_equal(restored, source)
