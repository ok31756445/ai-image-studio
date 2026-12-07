"""Read individual frames from local image sequences and video streams."""

from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

MAX_FRAME_PIXELS = 8_000_000
MAX_VIDEO_FRAME = 300
MPEG_TYPES = ("mpeg", "mpg", "m1v", "m2v")
H264_TYPES = ("h264", "264", "avc")


def frame_sort_key(filename):
    return tuple(int(part) if index % 2 else part.casefold()
                 for index, part in enumerate(re.split(r"([0-9]+)", filename)))


def raw_frame_count(size, width, height, *, yuv):
    if width < 1 or height < 1 or width * height > MAX_FRAME_PIXELS:
        raise ValueError("請輸入有效的影格寬高，單張影格不得超過 800 萬像素。")
    if yuv and (width % 2 or height % 2):
        raise ValueError("YUV 4:2:0 的寬與高皆須為偶數。")
    frame_bytes = width * height
    if yuv:
        frame_bytes += frame_bytes // 2
    count, remaining = divmod(size, frame_bytes)
    if not count or remaining:
        raise ValueError("檔案大小不符合指定的寬高或格式，請確認參數與檔案是否完整。")
    return count


def read_raw_frame(data, width, height, index, *, yuv):
    count = raw_frame_count(len(data), width, height, yuv=yuv)
    if not 0 <= index < count:
        raise ValueError("影格超出序列範圍。")
    size = len(data) // count
    values = np.frombuffer(data, dtype=np.uint8, count=size, offset=index * size)
    if not yuv:
        return Image.fromarray(values.reshape(height, width))
    cv2 = _opencv()
    image = cv2.cvtColor(values.reshape(height * 3 // 2, width), cv2.COLOR_YUV2RGB_I420)
    return Image.fromarray(image)


def _opencv():
    try:
        import cv2
    except (ImportError, OSError) as error:
        raise ValueError("無法載入 OpenCV，請確認專案套件已安裝。") from error
    return cv2


def read_video_frame(data, extension, index):
    """Read the requested decoded frame in display order using OpenCV's FFmpeg backend."""
    if extension not in (*MPEG_TYPES, *H264_TYPES) or not 0 <= index < MAX_VIDEO_FRAME:
        raise ValueError("不支援的影片格式或影格位置。")
    cv2 = _opencv()
    with TemporaryDirectory(prefix="darkroom-video-") as folder:
        path = Path(folder) / f"source.{extension}"
        path.write_bytes(data)
        capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
        try:
            if not capture.isOpened():
                raise ValueError("無法解碼這個檔案，請確認格式和檔案是否完整。")
            width = capture.get(cv2.CAP_PROP_FRAME_WIDTH)
            height = capture.get(cv2.CAP_PROP_FRAME_HEIGHT)
            if width * height > MAX_FRAME_PIXELS:
                raise ValueError("影片影格超過 800 萬像素，請先縮小。")
            for frame_index in range(index + 1):
                ok = capture.grab()
                if not ok:
                    raise ValueError(f"讀不到第 {index + 1} 格，解碼於第 {frame_index + 1} 格停止。")
            ok, frame = capture.retrieve()
            if not ok:
                raise ValueError(f"無法取得第 {index + 1} 格。")
            if frame.shape[0] * frame.shape[1] > MAX_FRAME_PIXELS:
                raise ValueError("影片影格超過 800 萬像素，請先縮小。")
            return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        finally:
            capture.release()
