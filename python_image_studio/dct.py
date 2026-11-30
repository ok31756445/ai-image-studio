"""Orthonormal 8×8 block DCT for grayscale images."""

from dataclasses import dataclass

import numpy as np
from PIL import Image

BLOCK_SIZE = 8
MAX_DCT_PIXELS = 8_000_000
MAX_QUANTIZATION_STEP = 255

_positions = np.arange(BLOCK_SIZE, dtype=np.float64)
_basis = 0.5 * np.cos(np.pi / 16 * _positions[:, None] * (2 * _positions + 1))
_basis[0] /= np.sqrt(2)
_basis = _basis.astype(np.float32)


@dataclass(frozen=True)
class DCTResult:
    grayscale: np.ndarray
    coefficients: np.ndarray  # (block rows, block columns, vertical frequency, horizontal frequency)

    @property
    def preview(self) -> np.ndarray:
        """Display log magnitude, with coefficients arranged by image block."""
        rows, columns, _, _ = self.coefficients.shape
        magnitude = np.log1p(np.abs(self.coefficients))
        peak = magnitude.max()
        if peak > 0:
            magnitude *= 255 / peak
        pixels = magnitude.transpose(0, 2, 1, 3).reshape(rows * BLOCK_SIZE, columns * BLOCK_SIZE)
        return np.rint(pixels).astype(np.uint8)


def forward_dct(image: Image.Image) -> DCTResult:
    """Convert to grayscale, pad by edge replication, and transform each block."""
    width, height = image.size
    pad_y, pad_x = (-height % BLOCK_SIZE, -width % BLOCK_SIZE)
    padded_height, padded_width = height + pad_y, width + pad_x
    if padded_height * padded_width > MAX_DCT_PIXELS:
        raise ValueError("補齊 8 × 8 區塊後超過 800 萬像素，請先縮小來源影像。")
    grayscale = np.asarray(image.convert("L"))
    centered = np.pad(grayscale, ((0, pad_y), (0, pad_x)), mode="edge").astype(np.float32)
    centered -= 128
    blocks = centered.reshape(
        padded_height // BLOCK_SIZE, BLOCK_SIZE, padded_width // BLOCK_SIZE, BLOCK_SIZE
    ).transpose(0, 2, 1, 3)
    return DCTResult(grayscale, _basis @ blocks @ _basis.T)


def inverse_dct(result: DCTResult) -> np.ndarray:
    """Reconstruct from the supplied coefficients and remove padding."""
    blocks = _basis.T @ result.coefficients @ _basis
    rows, columns, _, _ = blocks.shape
    height, width = result.grayscale.shape
    pixels = blocks.transpose(0, 2, 1, 3).reshape(rows * BLOCK_SIZE, columns * BLOCK_SIZE)
    return np.clip(np.rint(pixels[:height, :width] + 128), 0, 255).astype(np.uint8)


def quantize_dct(result: DCTResult, step: int) -> DCTResult:
    """Quantize with a uniform step, then return dequantized coefficients for IDCT."""
    if not isinstance(step, int) or not 1 <= step <= MAX_QUANTIZATION_STEP:
        raise ValueError(f"量化步長必須是 1 到 {MAX_QUANTIZATION_STEP} 的整數。")
    coefficients = result.coefficients / step
    np.rint(coefficients, out=coefficients)
    coefficients *= step
    return DCTResult(result.grayscale, coefficients)
