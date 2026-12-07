"""Motion estimation and bounded MPEG-1 / H.264 encoding."""

from dataclasses import dataclass
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from .media import _opencv

MAX_ENCODE_FRAMES = 120
MAX_ENCODE_PIXELS = 24_000_000
FRAME_RATES = (24, 25, 30)
ENCODERS = {"mpeg": ("mpeg1video", "m1v"), "h264": ("libx264", "h264")}


@dataclass(frozen=True)
class MotionEstimate:
    prediction: Image.Image
    vectors: tuple[tuple[int, int, int, int], ...]


def estimate_motion(reference, current, block=16, radius=8):
    """Find the matching reference patch for each current-frame block (SSD)."""
    if reference.size != current.size:
        raise ValueError("運動估測要求兩張影格尺寸相同。")
    if block not in (8, 16, 32) or radius not in (4, 8, 16):
        raise ValueError("不支援的區塊大小或搜尋半徑。")
    width, height = current.size
    if width * height > 1_000_000:
        raise ValueError("運動估測支援最多 100 萬像素的影格。")
    cv2 = _opencv()
    before = np.asarray(reference.convert("L"), dtype=np.float32)
    after = np.asarray(current.convert("L"), dtype=np.float32)
    predicted = np.empty_like(before)
    vectors = []
    for y in range(0, height, block):
        for x in range(0, width, block):
            patch = after[y:y + block, x:x + block]
            ph, pw = patch.shape
            min_y, min_x = max(0, y - radius), max(0, x - radius)
            max_y, max_x = min(height, y + radius + ph), min(width, x + radius + pw)
            scores = cv2.matchTemplate(before[min_y:max_y, min_x:max_x], patch, cv2.TM_SQDIFF)
            ys, xs = np.where(scores <= scores.min() + 0.5)
            closest = np.argmin((ys + min_y - y)**2 + (xs + min_x - x)**2)
            ry, rx = int(ys[closest] + min_y), int(xs[closest] + min_x)
            predicted[y:y + ph, x:x + pw] = before[ry:ry + ph, rx:rx + pw]
            vectors.append((x + pw // 2, y + ph // 2, rx - x, ry - y))
    return MotionEstimate(Image.fromarray(predicted.astype(np.uint8)), tuple(vectors))


def encode_video(read_frame, *, start, count, codec, fps, quality, gop):
    if codec not in ENCODERS or fps not in FRAME_RATES or not 1 <= count <= MAX_ENCODE_FRAMES:
        raise ValueError("編碼器、幀率或影格範圍不受支援。")
    if start < 1 or not 1 <= gop <= 30:
        raise ValueError("起始影格或 GOP 超過支援範圍。")
    if not (2 <= quality <= 31 if codec == "mpeg" else 0 <= quality <= 51):
        raise ValueError("編碼品質超過支援範圍。")
    try:
        from imageio_ffmpeg import get_ffmpeg_exe

        executable = get_ffmpeg_exe()
    except (ImportError, RuntimeError) as error:
        raise ValueError("找不到 FFmpeg 編碼器，請安裝 requirements.txt 的相依套件。") from error

    first = read_frame(start)
    width, height = first.size
    if width % 2 or height % 2 or min(width, height) < 16:
        raise ValueError("4:2:0 編碼要求寬高為偶數且至少 16 像素。")
    if width * height > 1_000_000 or width * height * count > MAX_ENCODE_PIXELS:
        raise ValueError("此片段超過編碼預覽上限，請縮小尺寸或減少影格數。")
    encoder, extension = ENCODERS[codec]
    quality_args = ["-q:v", str(quality)] if codec == "mpeg" else ["-preset", "veryfast", "-crf", str(quality)]
    with TemporaryDirectory(prefix="darkroom-encode-") as folder:
        raw = Path(folder) / "frames.rgb"
        output = Path(folder) / f"encoded.{extension}"
        with raw.open("wb") as target:
            for i in range(count):
                frame = first if i == 0 else read_frame(start + i)
                if frame.size != (width, height):
                    raise ValueError("影像序列的尺寸不一致，請選用相同尺寸的影格。")
                target.write(frame.convert("RGB").tobytes())
        command = [
            executable, "-nostdin", "-loglevel", "error", "-f", "rawvideo", "-pixel_format", "rgb24",
            "-video_size", f"{width}x{height}", "-framerate", str(fps), "-i", str(raw),
            "-an", "-c:v", encoder, "-pix_fmt", "yuv420p", "-g", str(gop),
            *quality_args, "-threads", "2", "-f", "mpeg1video" if codec == "mpeg" else "h264", str(output),
        ]
        try:
            result = subprocess.run(command, capture_output=True, check=False, timeout=60)
        except subprocess.TimeoutExpired as error:
            raise ValueError("編碼超過 60 秒，請縮短片段或縮小尺寸。") from error
        if result.returncode or not output.is_file() or not output.stat().st_size:
            raise ValueError("影片編碼失敗，請確認影像尺寸與編碼參數。")
        return output.read_bytes()
