import unittest

import numpy as np
from PIL import Image

from python_image_studio.media import iter_video_frames, read_video_frame
from python_image_studio.video import encode_video, estimate_motion


class VideoTest(unittest.TestCase):
    def test_estimates_known_horizontal_translation(self):
        original = np.random.default_rng(24).integers(0, 256, (32, 48), dtype=np.uint8)
        shifted = np.roll(original, 4, axis=1)
        result = estimate_motion(Image.fromarray(original), Image.fromarray(shifted), 16, 8)
        self.assertIn((24, 8, -4, 0), result.vectors)
        np.testing.assert_array_equal(np.asarray(result.prediction)[:, 16:32], shifted[:, 16:32])

    def test_mpeg_and_h264_bitstreams_decode(self):
        for codec, extension in (("mpeg", "m1v"), ("h264", "h264")):
            with self.subTest(codec=codec):
                data = encode_video(
                    lambda n: Image.new("RGB", (48, 32), (30 * n, 45 * n, 60 * n)),
                    start=1, count=3, codec=codec, fps=25, quality=6 if codec == "mpeg" else 23, gop=6,
                )
                frames = list(iter_video_frames(data, extension, limit=4))
                self.assertEqual(len(frames), 3)
                self.assertEqual(frames[0].size, (48, 32))
                np.testing.assert_array_equal(read_video_frame(data, extension, 1), frames[1])
                with self.assertRaises(ValueError):
                    read_video_frame(data, extension, 3)
