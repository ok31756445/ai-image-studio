"""Spatial-domain tools for the image compression laboratory."""

from io import BytesIO
from math import ceil, log2

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from PIL import Image, features


def grayscale(image, pixel_limit):
    if image.width * image.height > pixel_limit:
        raise ValueError(f"此模式支援最多 {pixel_limit:,} 像素，請先縮小來源影像。")
    return np.asarray(image.convert("L"))


def subsample(image, factor, antialias):
    gray = Image.fromarray(grayscale(image, 8_000_000))
    reduced_size = (ceil(gray.width / factor), ceil(gray.height / factor))
    if antialias:
        small = gray.resize(reduced_size, Image.Resampling.BOX)
    else:
        small = Image.fromarray(np.asarray(gray)[::factor, ::factor])
    reconstructed = small.resize(gray.size, Image.Resampling.NEAREST)
    return gray, reconstructed, {"抽樣解析度": f"{small.width} × {small.height}"}


def pcm(image, bits):
    gray = grayscale(image, 8_000_000)
    levels = (1 << bits) - 1
    codes = (gray.astype(np.uint16) * levels + 127) // 255
    decoded = (codes * 255 + levels // 2) // levels
    return Image.fromarray(gray), Image.fromarray(decoded.astype(np.uint8)), {
        "量化階數": f"{levels + 1}", "名目位元率": f"{bits} bit／像素",
    }


def _block_vectors(padded, block):
    height, width = padded.shape
    return padded.reshape(height // block, block, width // block, block).transpose(0, 2, 1, 3).reshape(-1, block * block)


def _restore_blocks(vectors, shape, block):
    height, width = shape
    return vectors.reshape(height // block, width // block, block, block).transpose(0, 2, 1, 3).reshape(shape)


def _pad(gray, multiple):
    return np.pad(gray, ((0, -gray.shape[0] % multiple), (0, -gray.shape[1] % multiple)), mode="edge")


def _finish(gray, values):
    restored = np.rint(values[:gray.shape[0], :gray.shape[1]]).clip(0, 255).astype(np.uint8)
    return Image.fromarray(gray), Image.fromarray(restored)


def _nearest(vectors, centroids):
    score = np.sum(centroids**2, axis=1) - 2 * (vectors @ centroids.T)
    return np.argmin(score, axis=1)


def vector_quantize(image, entries):
    gray = grayscale(image, 1_000_000)
    block = 4
    padded = _pad(gray, block)
    vectors = _block_vectors(padded, block).astype(np.float32)
    rng = np.random.default_rng(0)
    sample = vectors[rng.choice(len(vectors), min(len(vectors), 4096), replace=False)]
    entries = min(entries, len(sample))
    centroids = sample[rng.choice(len(sample), entries, replace=False)].copy()
    for _ in range(10):
        labels = _nearest(sample, centroids)
        totals = np.zeros_like(centroids)
        np.add.at(totals, labels, sample)
        counts = np.bincount(labels, minlength=entries)
        occupied = counts > 0
        centroids[occupied] = totals[occupied] / counts[occupied, None]
    codebook = np.rint(centroids).astype(np.uint8)
    lookup = codebook.astype(np.float32)
    codes = np.concatenate([_nearest(vectors[i:i + 2048], lookup) for i in range(0, len(vectors), 2048)])
    restored = _restore_blocks(codebook[codes], padded.shape, block)
    bits = len(codes) * ceil(log2(entries)) + codebook.size * 8
    return (*_finish(gray, restored), {"碼本向量": str(entries), "名目位元率": f"{bits / gray.size:.3f} bit／像素"})


def _half_resolution(array):
    height, width = array.shape
    return array.reshape(height // 2, 2, width // 2, 2).mean(axis=(1, 3), dtype=np.float32)


def fractal(image, block, iterations):
    """Fit contractive domain-to-range mappings and iteratively decode them."""
    gray = grayscale(image, 262_144)
    padded = _pad(gray, block * 2)
    ranges = _block_vectors(padded, block).astype(np.float32)
    half = _half_resolution(padded)
    windows = sliding_window_view(half, (block, block))
    ys = np.arange(0, windows.shape[0], max(1, block // 2))
    xs = np.arange(0, windows.shape[1], max(1, block // 2))
    positions = np.linspace(0, len(ys) * len(xs) - 1, min(256, len(ys) * len(xs)), dtype=int)
    domain_y, domain_x = ys[positions // len(xs)], xs[positions % len(xs)]
    domains = windows[domain_y, domain_x].reshape(len(positions), -1)
    means = domains.mean(axis=1)
    centered = domains - means[:, None]
    variance = np.sum(centered**2, axis=1)
    indices, scales, offsets = [], [], []
    for start in range(0, len(ranges), 256):
        target = ranges[start:start + 256]
        target_means = target.mean(axis=1)
        covariance = (target - target_means[:, None]) @ centered.T
        scale = np.divide(covariance, variance, out=np.zeros_like(covariance), where=variance > 0)
        scale = np.rint(np.clip(scale, -0.84, 0.84) * 100) / 100
        offset = np.rint(target_means[:, None] - scale * means)
        mean_error = target_means[:, None] - (scale * means + offset)
        chosen = np.argmin(scale**2 * variance - 2 * scale * covariance + mean_error**2 * block**2, axis=1)
        rows = np.arange(len(chosen))
        indices.extend(chosen)
        scales.extend(scale[rows, chosen])
        offsets.extend(offset[rows, chosen])
    mapping = np.asarray(indices)
    scale, offset = np.asarray(scales)[:, None], np.asarray(offsets)[:, None]
    canvas = np.full(padded.shape, 128, dtype=np.float32)
    for _ in range(iterations):
        domains = sliding_window_view(_half_resolution(canvas), (block, block))
        domains = domains[domain_y[mapping], domain_x[mapping]].reshape(len(ranges), -1)
        canvas = _restore_blocks(np.clip(domains * scale + offset, 0, 255), padded.shape, block)
    return (*_finish(gray, canvas), {"區塊映射": str(len(ranges)), "解碼迭代": str(iterations)})


def jpeg2000(image, ratio):
    if not features.check("jpg_2000"):
        raise ValueError("目前環境的 Pillow 未啟用 OpenJPEG。")
    if image.width * image.height > 8_000_000:
        raise ValueError("JPEG 2000 支援最多 800 萬像素，請先縮小來源影像。")
    source = image.convert("RGB")
    buffer = BytesIO()
    options = {} if ratio == 1 else {"quality_mode": "rates", "quality_layers": [ratio], "irreversible": True}
    resolutions = min(6, min(source.size).bit_length())
    source.save(buffer, format="JPEG2000", num_resolutions=resolutions, **options)
    with Image.open(buffer) as encoded:
        restored = encoded.convert("RGB")
    return source, restored, buffer.getvalue()
