"""Grayscale raster-scan differential pulse-code modulation."""

import numpy as np
from PIL import Image

MAX_DPCM_PIXELS = 1_000_000
MIN_DPCM_BITS = 2
MAX_DPCM_BITS = 9
PREDICTORS = {"left": "左側像素", "mean": "左側與上方平均"}


def dpcm_roundtrip(image: Image.Image, predictor: str, bits: int) -> tuple[np.ndarray, np.ndarray]:
    """Quantize residuals and reconstruct using previously decoded pixels."""
    reference, restored, _ = _encode(image, predictor, bits)
    return reference, restored


def _encode(image, predictor, bits):
    if predictor not in PREDICTORS:
        raise ValueError("請選擇有效的 DPCM 預測模型。")
    if not isinstance(bits, int) or not MIN_DPCM_BITS <= bits <= MAX_DPCM_BITS:
        raise ValueError(f"DPCM 位元數須介於 {MIN_DPCM_BITS} 和 {MAX_DPCM_BITS}。")
    if image.width * image.height > MAX_DPCM_PIXELS:
        raise ValueError("DPCM 預覽支援最多 100 萬像素，請先縮小來源影像。")

    reference = np.asarray(image.convert("L"))
    # Reserve a code so the quantizer has an exact zero and symmetric endpoints.
    max_code = (1 << (bits - 1)) - 1
    restored = np.empty_like(reference)
    codes = np.empty(reference.shape, dtype=np.uint16)
    previous_row = [128] * image.width
    average_neighbors = predictor == "mean"

    for y, row in enumerate(reference.tolist()):
        decoded_row = []
        code_row = []
        left = previous_row[0]
        for x, actual in enumerate(row):
            prediction = _prediction(average_neighbors, x, y, left, previous_row)
            residual = actual - prediction
            magnitude = (abs(residual) * max_code + 127) // 255
            signed_code = -magnitude if residual < 0 else magnitude
            left = _reconstruct(prediction, signed_code, max_code)
            decoded_row.append(left)
            code_row.append(signed_code + max_code)
        restored[y] = decoded_row
        codes[y] = code_row
        previous_row = decoded_row

    return reference, restored, codes


def _prediction(average_neighbors, x, y, left, previous_row):
    if average_neighbors and y > 0 and x > 0:
        return (left + previous_row[x] + 1) // 2
    return left


def _reconstruct(prediction, signed_code, max_code):
    magnitude = (abs(signed_code) * 255 + max_code // 2) // max_code
    value = prediction - magnitude if signed_code < 0 else prediction + magnitude
    return min(255, max(0, value))


def _decode(codes, predictor, bits):
    max_code = (1 << (bits - 1)) - 1
    restored = np.empty(codes.shape, dtype=np.uint8)
    previous_row = [128] * codes.shape[1]
    average_neighbors = predictor == "mean"
    for y, row in enumerate(codes.tolist()):
        decoded_row = []
        left = previous_row[0]
        for x, code in enumerate(row):
            prediction = _prediction(average_neighbors, x, y, left, previous_row)
            # A flip can create the reserved symbol. Map it to the positive endpoint.
            signed_code = min(code - max_code, max_code)
            left = _reconstruct(prediction, signed_code, max_code)
            decoded_row.append(left)
        restored[y] = decoded_row
        previous_row = decoded_row
    return restored


def simulate_dpcm_channel(
    image: Image.Image, predictor: str, bits: int, bit_error_rate: float, seed: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """Return source, clean reconstruction, noisy reconstruction and flipped bit count."""
    if not 0 <= bit_error_rate <= 1:
        raise ValueError("通道錯誤機率須介於 0 和 1。")
    reference, clean, codes = _encode(image, predictor, bits)
    rng = np.random.default_rng(seed)
    flipped = 0
    for bit in range(bits):
        mask = rng.random(codes.shape) < bit_error_rate
        flipped += int(np.count_nonzero(mask))
        codes[mask] ^= 1 << bit
    return reference, clean, _decode(codes, predictor, bits), flipped
