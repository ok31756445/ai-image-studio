"""Grayscale raster-scan differential pulse-code modulation."""

import numpy as np
from PIL import Image

MAX_DPCM_PIXELS = 1_000_000
MIN_DPCM_BITS = 2
MAX_DPCM_BITS = 9
PREDICTORS = {"left": "左側像素", "mean": "左側與上方平均"}


def dpcm_roundtrip(image: Image.Image, predictor: str, bits: int) -> tuple[np.ndarray, np.ndarray]:
    """Quantize residuals and reconstruct using previously decoded pixels."""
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
    previous_row = [128] * image.width
    average_neighbors = predictor == "mean"

    for y, row in enumerate(reference.tolist()):
        decoded_row = []
        left = previous_row[0]
        for x, actual in enumerate(row):
            if average_neighbors and y > 0 and x > 0:
                prediction = (left + previous_row[x] + 1) // 2
            else:
                prediction = left
            residual = actual - prediction
            code = (abs(residual) * max_code + 127) // 255
            decoded = (code * 255 + max_code // 2) // max_code
            value = prediction - decoded if residual < 0 else prediction + decoded
            left = min(255, max(0, value))
            decoded_row.append(left)
        restored[y] = decoded_row
        previous_row = decoded_row

    return reference, restored
