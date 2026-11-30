"""Reversible pixel permutation using two modular coordinate shears."""

import numpy as np

MAX_PERMUTATION_PIXELS = 8_000_000
MAX_ROUNDS = 100


def permute_pixels(
    pixels: np.ndarray, k: int, rounds: int, *, inverse: bool = False
) -> np.ndarray:
    """On squares, apply Tₖ (or its inverse) modulo the side length.

    On rectangles, wrap each shear by the size of its own axis:
    x' = (x + y) mod width, y' = (y + k*x') mod height.
    Each shear is bijective even when width and height differ.
    """
    height, width = pixels.shape[:2]
    if height * width > MAX_PERMUTATION_PIXELS:
        raise ValueError("像素打散支援最多 800 萬像素，請先縮小來源影像。")
    if not (1 <= rounds <= MAX_ROUNDS):
        raise ValueError("打散輪數須介於 1 和 100。")

    x = np.arange(width, dtype=np.int64)
    y = np.arange(height, dtype=np.int64)[:, None]
    # Build the map in row batches to bound the temporary coordinate arrays.
    destinations = np.empty((height, width), dtype=np.int32)
    batch_rows = max(1, 262_144 // width)
    for start in range(0, height, batch_rows):
        row_slice = slice(start, start + batch_rows)
        source_y = y[row_slice]
        next_x = (x + source_y) % width
        next_y = (source_y + (k % height) * next_x) % height
        destinations[row_slice] = next_y * width + next_x
    destinations = destinations.ravel()
    if inverse:
        # Gathering p[T(x)] undoes the forward scatter out[T(x)] = p[x].
        source_indices = destinations
    else:
        source_indices = np.empty_like(destinations)
        source_indices[destinations] = np.arange(height * width, dtype=np.int32)

    # Compose the index map by squaring, then reorder the image once.
    indices = np.arange(height * width, dtype=np.int32)
    while rounds:
        if rounds & 1:
            indices = indices[source_indices]
        rounds >>= 1
        if rounds:
            source_indices = source_indices[source_indices]
    flat = pixels.reshape((height * width,) + pixels.shape[2:])
    return flat[indices].reshape(pixels.shape)
