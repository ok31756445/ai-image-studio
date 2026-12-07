"""Read individual frames from local image sequences and video streams."""

from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

MAX_FRAME_PIXELS = 8_000_000
MAX_VIDEO_FRAME = 300
MPEG_TYPES = ("mpeg", "mpg", "m1v", "m2v")
H264_TYPES = ("h264", "264", "avc")


@dataclass(frozen=True)
class SequenceHeader:
    width: int
    height: int
    yuv: bool
    frames: int


def parse_vcdemo_header(data):
    try:
        lines = data.decode("utf-8-sig").splitlines()
        numbers = [int(line.strip()) for line in lines if line.strip() and not line.lstrip().startswith("/*")]
        height, width, progressive, chroma, frames = numbers
    except (UnicodeError, ValueError) as error:
        raise ValueError(".hdr 需要五行數值：高、寬、掃描方式、色彩格式及總影格數。") from error
    if progressive != 1 or chroma not in (0, 2):
        raise ValueError("目前支援逐行掃描的灰階（0）及 YUV 4:2:0（2）標頭。")
    if width < 1 or height < 1 or frames < 1:
        raise ValueError(".hdr 的影像尺寸及影格數必須大於零。")
    return SequenceHeader(width, height, chroma == 2, frames)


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
    frames = iter_video_frames(data, extension, start=index, limit=1)
    with closing(frames):
        try:
            return next(frames)
        except StopIteration as error:
            raise ValueError(f"讀不到第 {index + 1} 格；請選擇更前面的影格。") from error


def iter_video_frames(data, extension, *, start=0, limit=120):
    """Yield decoded frames in display order, and release the file on close."""
    if extension not in (*MPEG_TYPES, *H264_TYPES) or not 0 <= start < MAX_VIDEO_FRAME:
        raise ValueError("不支援的影片格式或影格位置。")
    if not 1 <= limit <= MAX_VIDEO_FRAME - start:
        raise ValueError("讀取範圍超過支援的影格數。")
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
            for _ in range(start):
                if not capture.grab():
                    return
            for _ in range(limit):
                ok, frame = capture.read()
                if not ok:
                    return
                if frame.shape[0] * frame.shape[1] > MAX_FRAME_PIXELS:
                    raise ValueError("影片影格超過 800 萬像素，請先縮小。")
                yield Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        finally:
            capture.release()
