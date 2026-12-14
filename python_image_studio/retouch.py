"""Mask-based restoration and foreground segmentation."""

import numpy as np
from PIL import Image

from .media import _opencv

MAX_PIXELS = 4_000_000
MAX_STROKES = 60
MAX_POINTS = 400
BRUSH_SIZES = (8, 16, 32, 64)


def _point(value, width, height):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("選取座標格式錯誤。")
    if any(type(number) not in (int, float) or not 0 <= number <= 1 for number in value):
        raise ValueError("選取座標超出影像範圍。")
    return round(value[0] * (width - 1)), round(value[1] * (height - 1))


def process(image, request):
    """Return a result image and the selected area as a grayscale mask."""
    width, height = image.size
    if min(width, height) < 8 or width * height > MAX_PIXELS:
        raise ValueError("支援最多 400 萬像素，寬與高至少各 8 px。")
    if not isinstance(request, dict):
        raise ValueError("未收到選取範圍。")

    cv = _opencv()
    rgba = np.array(image.convert("RGBA"))
    rgb = np.ascontiguousarray(rgba[..., :3])
    mode = request.get("mode")
    if mode == "repair":
        mask = np.zeros((height, width), dtype=np.uint8)
        strokes = request.get("strokes")
        if not isinstance(strokes, list) or not 1 <= len(strokes) <= MAX_STROKES:
            raise ValueError("請在要修補的區域畫上筆刷。")
        for stroke in strokes:
            if not isinstance(stroke, dict) or stroke.get("size") not in BRUSH_SIZES:
                raise ValueError("筆刷尺寸無效。")
            points = stroke.get("points")
            if not isinstance(points, list) or not 1 <= len(points) <= MAX_POINTS:
                raise ValueError("筆劃太長，請分段塗抹。")
            thickness = int(stroke["size"])
            pixels = [_point(point, width, height) for point in points]
            cv.circle(mask, pixels[0], thickness // 2, 255, -1)
            for start, end in zip(pixels, pixels[1:]):
                cv.line(mask, start, end, 255, thickness)
        mask[rgba[..., 3] == 0] = 0
        if not mask.any() or mask.all():
            raise ValueError("請選取局部可見區域，保留周圍像素供修補。")
        rgba[..., :3] = cv.inpaint(rgb, mask, 3, cv.INPAINT_TELEA)
    elif mode == "cut":
        box = request.get("box")
        if not isinstance(box, list) or len(box) != 2:
            raise ValueError("請先框選要保留的主體。")
        first, last = [_point(point, width, height) for point in box]
        left, right = sorted((first[0], last[0]))
        top, bottom = sorted((first[1], last[1]))
        if right - left < 4 or bottom - top < 4:
            raise ValueError("框選範圍太小，請重新框住整個主體。")
        if left == top == 0 and right == width - 1 and bottom == height - 1:
            raise ValueError("框選時請在框外保留一部分背景。")
        labels = np.zeros((height, width), dtype=np.uint8)
        background = np.zeros((1, 65), dtype=np.float64)
        foreground = np.zeros((1, 65), dtype=np.float64)
        cv.grabCut(rgb, labels, (left, top, right-left+1, bottom-top+1),
                   background, foreground, 3, cv.GC_INIT_WITH_RECT)
        mask = (np.isin(labels, [cv.GC_FGD, cv.GC_PR_FGD]) & (rgba[..., 3] > 0)).astype(np.uint8) * 255
        if not mask.any():
            raise ValueError("未找到可保留的前景。請讓框貼近主體，並把背景留在框外。")
        rgba[..., 3] = np.minimum(rgba[..., 3], mask)
    else:
        raise ValueError("請選擇修補或框選去背。")
    return Image.fromarray(rgba), Image.fromarray(mask)
