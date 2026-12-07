"""JPEG round trips and image-domain difference maps."""

from io import BytesIO

import numpy as np
from PIL import Image, ImageOps

from .core import ensure_rgb, psnr

JPEG_MAX_PIXELS = 8_000_000


def jpeg_roundtrip(image: Image.Image, quality: int) -> tuple[bytes, Image.Image, tuple[float, float]]:
    """Encode a real JPEG, decode it, and compare RGB samples."""
    if not 1 <= quality <= 95:
        raise ValueError("JPEG 品質須介於 1 和 95。")
    if image.width * image.height > JPEG_MAX_PIXELS:
        raise ValueError("JPEG 實驗支援最多 800 萬像素，請先縮小影像。")
    reference = image.convert("RGB")
    buffer = BytesIO()
    reference.save(buffer, format="JPEG", quality=quality, optimize=True)
    with Image.open(buffer) as encoded:
        reconstructed = encoded.convert("RGB")
    return buffer.getvalue(), reconstructed, psnr(reference, reconstructed)


def difference_heatmap(reference: Image.Image, result: Image.Image, ceiling: int = 32) -> Image.Image:
    """Map mean absolute RGB difference to a fixed, comparable color scale."""
    left, right = ensure_rgb(reference), ensure_rgb(result)
    if left.shape != right.shape:
        raise ValueError("差異圖需要相同尺寸的影像。")
    diff = np.subtract(left, right, dtype=np.int16)
    np.abs(diff, out=diff)
    magnitude = np.clip(diff.mean(axis=2) * (255 / ceiling), 0, 255).astype(np.uint8)
    return ImageOps.colorize(Image.fromarray(magnitude), "#090E17", "#FFF4BC", "#E36723")
