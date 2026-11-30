"""Pure NumPy/Pillow image-processing algorithms used by the Streamlit UI."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Literal

import numpy as np
from PIL import Image

ChannelMode = Literal["Original", "R", "G", "B", "Y", "U", "V"]
AdjustmentSpace = Literal["RGB", "YUV"]
NormalizationMode = Literal["權重總和", "不正規化", "自訂除數"]

MAX_IMAGE_PIXELS = 32_000_000
MAX_CONVOLUTION_PIXELS = 12_000_000
MAX_KERNEL_DIMENSION = 31


@dataclass(frozen=True)
class KernelSpec:
    weights: np.ndarray
    divisor: float
    bias: float


def ensure_rgb(image: Image.Image | np.ndarray) -> np.ndarray:
    if isinstance(image, Image.Image):
        array = np.asarray(image.convert("RGB"), dtype=np.uint8)
    else:
        array = np.asarray(image)
        if array.ndim == 2:
            array = np.repeat(array[..., None], 3, axis=2)
        if array.ndim != 3 or array.shape[2] < 3:
            raise ValueError("影像必須包含至少 3 個色彩通道")
        array = np.asarray(array[..., :3], dtype=np.uint8)
    return np.ascontiguousarray(array)


def image_metadata(image: Image.Image, filename: str, file_size: int) -> dict[str, str]:
    width, height = image.size
    channels = len(image.getbands())
    image_format = (image.format or filename.rsplit(".", 1)[-1]).upper()
    return {
        "檔名": filename,
        "解析度": f"{width:,} × {height:,} px",
        "像素": f"{width * height / 1_000_000:.2f} MP",
        "格式": "JPEG" if image_format == "JPG" else image_format,
        "檔案大小": format_bytes(file_size),
        "色彩維度": f"{image.mode} · {channels} 通道",
        "位元深度": "8 bit / channel",
    }


def format_bytes(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def channel_plane(image: Image.Image | np.ndarray, mode: ChannelMode) -> np.ndarray:
    rgb = ensure_rgb(image).astype(np.float32)
    red, green, blue = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    if mode == "Original":
        return ensure_rgb(image)
    if mode == "R":
        plane = red
    elif mode == "G":
        plane = green
    elif mode == "B":
        plane = blue
    elif mode == "Y":
        plane = 0.299 * red + 0.587 * green + 0.114 * blue
    elif mode == "U":
        plane = -0.168736 * red - 0.331264 * green + 0.5 * blue + 128
    elif mode == "V":
        plane = 0.5 * red - 0.418688 * green - 0.081312 * blue + 128
    else:
        raise ValueError(f"不支援的色彩通道：{mode}")
    return np.clip(np.rint(plane), 0, 255).astype(np.uint8)


def histogram(image: Image.Image | np.ndarray, mode: ChannelMode) -> np.ndarray:
    rgb = ensure_rgb(image)
    if mode == "Original":
        values = np.rint(
            0.2126 * rgb[..., 0].astype(np.float32)
            + 0.7152 * rgb[..., 1].astype(np.float32)
            + 0.0722 * rgb[..., 2].astype(np.float32)
        ).astype(np.uint8)
    else:
        values = channel_plane(rgb, mode)
    return np.bincount(values.reshape(-1), minlength=256).astype(np.int64)


def adjust_color(
    image: Image.Image | np.ndarray,
    space: AdjustmentSpace,
    first_gain: float = 1.0,
    second_gain: float = 1.0,
    third_gain: float = 1.0,
) -> np.ndarray:
    """Adjust RGB gains or BT.601 Y/U/V component gains.

    In YUV mode, U and V are scaled around the neutral chroma value 128 so a
    gain of zero removes that chroma component instead of shifting the image.
    """
    gains = np.asarray([first_gain, second_gain, third_gain], dtype=np.float32)
    if not np.isfinite(gains).all():
        raise ValueError("色彩增益必須是有限數值")
    if np.any(gains < 0) or np.any(gains > 2):
        raise ValueError("色彩增益必須介於 0% 與 200%")

    rgb = ensure_rgb(image)
    if np.allclose(gains, 1.0):
        return rgb.copy()

    source = rgb.astype(np.float32)
    if space == "RGB":
        adjusted = source * gains.reshape(1, 1, 3)
    elif space == "YUV":
        red, green, blue = source[..., 0], source[..., 1], source[..., 2]
        y = (0.299 * red + 0.587 * green + 0.114 * blue) * gains[0]
        u = (-0.168736 * red - 0.331264 * green + 0.5 * blue) * gains[1]
        v = (0.5 * red - 0.418688 * green - 0.081312 * blue) * gains[2]
        adjusted = np.stack(
            (
                y + 1.402 * v,
                y - 0.344136 * u - 0.714136 * v,
                y + 1.772 * u,
            ),
            axis=-1,
        )
    else:
        raise ValueError(f"不支援的色彩調整空間：{space}")
    return np.clip(np.rint(adjusted), 0, 255).astype(np.uint8)


def validate_kernel(
    matrix: np.ndarray | list[list[float]],
    normalization: NormalizationMode,
    custom_divisor: float = 1.0,
    bias: float = 0.0,
) -> KernelSpec:
    weights = np.asarray(matrix, dtype=np.float64)
    if weights.ndim != 2 or not weights.size:
        raise ValueError("卷積核必須是非空白二維矩陣")
    rows, columns = weights.shape
    if rows > MAX_KERNEL_DIMENSION or columns > MAX_KERNEL_DIMENSION:
        raise ValueError(f"卷積核列數與欄數不可超過 {MAX_KERNEL_DIMENSION}")
    if rows % 2 == 0 or columns % 2 == 0:
        raise ValueError("卷積核列數與欄數必須是奇數，才能確定中心錨點")
    if not np.isfinite(weights).all():
        raise ValueError("卷積核必須全部是有限數值")
    if normalization == "權重總和":
        divisor = float(weights.sum())
    elif normalization == "不正規化":
        divisor = 1.0
    elif normalization == "自訂除數":
        divisor = float(custom_divisor)
    else:
        raise ValueError("不支援的正規化模式")
    if not np.isfinite(divisor) or abs(divisor) < 1e-12:
        raise ValueError("正規化除數不可為 0；零和卷積核請改用不正規化或非零自訂除數")
    normalized_bias = float(bias)
    if not np.isfinite(normalized_bias):
        raise ValueError("偏移量必須是有限數值")
    return KernelSpec(weights=weights, divisor=divisor, bias=normalized_bias)


def apply_convolution(image: Image.Image | np.ndarray, kernel: KernelSpec) -> np.ndarray:
    rgb = ensure_rgb(image)
    height, width = rgb.shape[:2]
    # Keep the 3×3 workload as the baseline and lower the image limit as the
    # number of kernel coefficients grows. This prevents large custom kernels
    # from locking up a Streamlit worker while preserving exact convolution.
    pixel_limit = min(
        MAX_CONVOLUTION_PIXELS,
        max(1, MAX_CONVOLUTION_PIXELS * 9 // kernel.weights.size),
    )
    if height * width > pixel_limit:
        rows, columns = kernel.weights.shape
        raise ValueError(
            f"{rows}×{columns} 卷積核最多處理 {pixel_limit:,} 像素；請先縮小影像或改用較小矩陣"
        )
    row_radius = kernel.weights.shape[0] // 2
    column_radius = kernel.weights.shape[1] // 2
    # float32 keeps a 12 MP convolution within a practical memory budget while
    # still providing more than enough precision for an 8-bit output image.
    source = rgb.astype(np.float32)
    padded = np.pad(
        source,
        ((row_radius, row_radius), (column_radius, column_radius), (0, 0)),
        mode="edge",
    )
    output = np.zeros_like(source)
    for row in range(kernel.weights.shape[0]):
        for column in range(kernel.weights.shape[1]):
            weight = kernel.weights[row, column]
            if weight == 0:
                continue
            output += weight * padded[row : row + height, column : column + width]
    output = output / kernel.divisor + kernel.bias
    return np.clip(np.rint(output), 0, 255).astype(np.uint8)


def psnr(reference: Image.Image | np.ndarray, result: Image.Image | np.ndarray) -> tuple[float, float]:
    if isinstance(reference, np.ndarray) and isinstance(result, np.ndarray) and reference.ndim == result.ndim == 2:
        left = np.asarray(reference, dtype=np.uint8)
        right = np.asarray(result, dtype=np.uint8)
    else:
        left = ensure_rgb(reference)
        right = ensure_rgb(result)
    if left.shape != right.shape:
        raise ValueError("PSNR 比較影像的尺寸必須相同")
    difference = np.subtract(left, right, dtype=np.float32)
    np.square(difference, out=difference)
    mse = float(difference.mean())
    score = float("inf") if mse == 0 else float(10 * np.log10((255.0**2) / mse))
    return score, mse


def encode_image(image: Image.Image | np.ndarray, image_format: str = "PNG", quality: int = 92) -> bytes:
    pil_image = image if isinstance(image, Image.Image) else Image.fromarray(ensure_rgb(image))
    buffer = BytesIO()
    save_options = {"quality": int(quality)} if image_format.upper() in {"JPEG", "WEBP"} else {}
    if image_format.upper() == "JPEG":
        pil_image = pil_image.convert("RGB")
    pil_image.save(buffer, format=image_format.upper(), **save_options)
    return buffer.getvalue()
