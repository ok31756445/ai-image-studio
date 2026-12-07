"""Haar subband transforms and educational embedded wavelet bitstreams."""

from collections import deque
from dataclasses import dataclass

import numpy as np

from .lab_spatial import _finish, _pad, grayscale

LEVELS = 3


def _haar(array, *, inverse=False, levels=LEVELS):
    values = array.astype(np.float64)
    height, width = values.shape
    scale = 2 ** -0.5
    order = reversed(range(levels)) if inverse else range(levels)
    for level in order:
        rows, cols = height >> level, width >> level
        band = values[:rows, :cols]
        if inverse:
            top, bottom = np.split(band.copy(), 2, axis=0)
            band[::2], band[1::2] = (top + bottom) * scale, (top - bottom) * scale
            left, right = np.split(band.copy(), 2, axis=1)
            band[:, ::2], band[:, 1::2] = (left + right) * scale, (left - right) * scale
        else:
            left, right = band[:, ::2].copy(), band[:, 1::2].copy()
            band[:, :cols // 2], band[:, cols // 2:] = (left + right) * scale, (left - right) * scale
            top, bottom = band[::2].copy(), band[1::2].copy()
            band[:rows // 2], band[rows // 2:] = (top + bottom) * scale, (top - bottom) * scale
    return values


def subband(image, step):
    gray = grayscale(image, 1_000_000)
    coefficients = _haar(_pad(gray, 1 << LEVELS).astype(np.float32) - 128)
    rows, cols = (size >> LEVELS for size in coefficients.shape)
    coarse = coefficients[:rows, :cols].copy()
    quantized = np.rint(coefficients / step) * step
    quantized[:rows, :cols] = np.rint(coarse)
    share = 1 - np.count_nonzero(quantized) / quantized.size
    return (*_finish(gray, _haar(quantized, inverse=True) + 128), {"零係數比例": f"{share:.1%}"})


def _orientation_tree(height, width, levels=LEVELS):
    """Build a forest from LL roots and the three same-orientation detail trees."""
    children = [()] * (height * width)
    coarse_h, coarse_w = height >> levels, width >> levels
    roots = []
    directions = ((0, 1), (1, 0), (1, 1))
    for y in range(coarse_h):
        for x in range(coarse_w):
            node = y * width + x
            roots.append(node)
            children[node] = tuple((y + dy * coarse_h) * width + x + dx * coarse_w for dy, dx in directions)
    for level in range(levels, 1, -1):
        rows, cols = height >> level, width >> level
        for dy, dx in directions:
            for y in range(rows):
                for x in range(cols):
                    node = (y + dy * rows) * width + x + dx * cols
                    cy, cx = 2 * (y + dy * rows), 2 * (x + dx * cols)
                    children[node] = (cy * width + cx, cy * width + cx + 1,
                                      (cy + 1) * width + cx, (cy + 1) * width + cx + 1)
    order, pending = [], list(roots)
    while pending:
        node = pending.pop()
        order.append(node)
        pending.extend(children[node])
    return roots, children, order


def _tree_bounds(amplitudes, children, order):
    tree = amplitudes.copy()
    descendants = [0] * len(tree)
    for node in reversed(order):
        if children[node]:
            descendants[node] = max(tree[child] for child in children[node])
            tree[node] = max(tree[node], descendants[node])
    return descendants


class _Bits:
    def __init__(self, limit, encoded=None):
        self.limit = limit
        self.encoded = encoded
        self.output = bytearray()
        self.position = 0

    def bit(self, value=False):
        if self.position >= self.limit:
            raise EOFError
        if self.encoded is None:
            value = int(bool(value))
            self.output.append(value)
        else:
            value = (self.encoded[self.position // 8] >> (7 - self.position % 8)) & 1
        self.position += 1
        return value


def _sign(stream, values, reconstructed, node, threshold):
    reconstructed[node] = -threshold if stream.bit(values[node] < 0) else threshold


def _refine(stream, amplitudes, reconstructed, significant, threshold):
    for node in significant:
        if stream.bit(amplitudes[node] & threshold):
            reconstructed[node] += threshold if reconstructed[node] > 0 else -threshold


def _ezw(stream, values, reconstructed, roots, children, order, threshold):
    amplitudes = [abs(value) for value in values]
    significant = []
    while threshold:
        previous = significant.copy()
        bounds = _tree_bounds([a if not reconstructed[i] else 0 for i, a in enumerate(amplitudes)], children, order)
        pending = list(reversed(roots))
        while pending:
            node = pending.pop()
            if not reconstructed[node]:
                if stream.bit(amplitudes[node] >= threshold):
                    _sign(stream, values, reconstructed, node, threshold)
                    significant.append(node)
                elif not stream.bit(bounds[node] >= threshold):
                    continue
            pending.extend(reversed(children[node]))
        _refine(stream, amplitudes, reconstructed, previous, threshold)
        threshold >>= 1


def _spiht(stream, values, reconstructed, roots, children, order, threshold):
    amplitudes = [abs(value) for value in values]
    descendants = _tree_bounds(amplitudes, children, order)
    deeper = [max((descendants[child] for child in offspring), default=0) for offspring in children]
    has_deeper = [any(children[child] for child in offspring) for offspring in children]
    insignificant = roots.copy()
    sets = deque((root, False) for root in roots if children[root])
    significant = []
    while threshold:
        previous = significant.copy()
        next_insignificant = []
        for node in insignificant:
            if stream.bit(amplitudes[node] >= threshold):
                _sign(stream, values, reconstructed, node, threshold)
                significant.append(node)
            else:
                next_insignificant.append(node)
        next_sets = deque()
        while sets:
            node, exclude_children = sets.popleft()
            bound = deeper[node] if exclude_children else descendants[node]
            if not stream.bit(bound >= threshold):
                next_sets.append((node, exclude_children))
            elif exclude_children:
                sets.extend((child, False) for child in children[node] if children[child])
            else:
                for child in children[node]:
                    if stream.bit(amplitudes[child] >= threshold):
                        _sign(stream, values, reconstructed, child, threshold)
                        significant.append(child)
                    else:
                        next_insignificant.append(child)
                if has_deeper[node]:
                    sets.append((node, True))
        insignificant, sets = next_insignificant, next_sets
        _refine(stream, amplitudes, reconstructed, previous, threshold)
        threshold >>= 1


@dataclass(frozen=True)
class EmbeddedStream:
    data: bytes
    bits: int
    shape: tuple[int, int]
    threshold: int
    method: str
    levels: int


def encode_coefficients(coefficients, method, budget, levels=LEVELS):
    roots, children, order = _orientation_tree(*coefficients.shape, levels)
    values = coefficients.ravel().tolist()
    peak = max(map(abs, values))
    threshold = 1 << (peak.bit_length() - 1) if peak else 0
    algorithm = {"EZW": _ezw, "SPIHT": _spiht}[method]
    writer = _Bits(budget)
    try:
        algorithm(writer, values, [0] * len(values), roots, children, order, threshold)
    except EOFError:
        pass
    packed = np.packbits(np.frombuffer(writer.output, dtype=np.uint8)).tobytes()
    return EmbeddedStream(packed, writer.position, coefficients.shape, threshold, method, levels)


def decode_coefficients(encoded, budget):
    roots, children, order = _orientation_tree(*encoded.shape, encoded.levels)
    algorithm = {"EZW": _ezw, "SPIHT": _spiht}[encoded.method]
    reader = _Bits(min(encoded.bits, budget), encoded.data)
    count = encoded.shape[0] * encoded.shape[1]
    restored = [0] * count
    try:
        algorithm(reader, [0] * count, restored, roots, children, order, encoded.threshold)
    except EOFError:
        pass
    return np.asarray(restored).reshape(encoded.shape), reader.position


def _embedded_coefficients(coefficients, method, budget):
    return decode_coefficients(encode_coefficients(coefficients, method, budget), budget)


def embedded_wavelet(image, method, bpp):
    gray = grayscale(image, 262_144)
    centered = _pad(gray, 1 << LEVELS).astype(np.float32) - 128
    coefficients = np.rint(_haar(centered)).astype(np.int32)
    recovered, bits = _embedded_coefficients(coefficients, method, int(gray.size * bpp))
    restored = _haar(recovered, inverse=True) + 128
    return (*_finish(gray, restored), {"位元流": f"{bits:,} bits", "有效位元率": f"{bits / gray.size:.3f} bit／像素"})


def spiht_encode(image, bpp, levels):
    gray = grayscale(image, 262_144)
    if not 1 <= levels <= min(7, min(gray.shape).bit_length() - 1):
        raise ValueError("小波分解層數超過影像尺寸可用的範圍。")
    centered = _pad(gray, 1 << levels).astype(np.float32) - 128
    coefficients = np.rint(_haar(centered, levels=levels)).astype(np.int32)
    stream = encode_coefficients(coefficients, "SPIHT", int(gray.size * bpp), levels)
    return gray, coefficients, stream


def spiht_decode(gray, stream, budget_bits):
    coefficients, bits = decode_coefficients(stream, budget_bits)
    _, image = _finish(gray, _haar(coefficients, inverse=True, levels=stream.levels) + 128)
    return image, coefficients, bits


def subband_previews(original, decoded, levels):
    """Use one symmetric log scale for both coefficient mosaics."""
    peak = max(np.abs(original).max(), np.abs(decoded).max())
    height, width = original.shape
    images = []
    for values in (original, decoded):
        signed = np.sign(values) * np.log1p(np.abs(values)) / np.log1p(peak) if peak else np.zeros(values.shape)
        preview = np.rint(128 + 127 * signed).astype(np.uint8)
        for level in range(1, levels + 1):
            rows, cols = height >> level, width >> level
            preview[rows - 1, :cols * 2] = 0
            preview[:rows * 2, cols - 1] = 0
        images.append(preview)
    return images
