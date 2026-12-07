import unittest

import numpy as np

from python_image_studio.media import frame_sort_key, raw_frame_count, read_raw_frame


class MediaTest(unittest.TestCase):
    def test_sequence_orders_frame_numbers_naturally(self):
        self.assertEqual(
            sorted(["frame10.bmp", "Frame2.bmp", "frame1.bmp"], key=frame_sort_key),
            ["frame1.bmp", "Frame2.bmp", "frame10.bmp"],
        )

    def test_raw_y_reads_selected_frame(self):
        data = bytes([32] * 6 + [192] * 6)
        self.assertEqual(raw_frame_count(len(data), 3, 2, yuv=False), 2)
        frame = read_raw_frame(data, 3, 2, 1, yuv=False)
        np.testing.assert_array_equal(np.asarray(frame), np.full((2, 3), 192))

    def test_rejects_odd_yuv_dimensions_and_partial_frames(self):
        with self.assertRaises(ValueError):
            raw_frame_count(24, 3, 2, yuv=True)
        with self.assertRaises(ValueError):
            raw_frame_count(25, 4, 4, yuv=True)
