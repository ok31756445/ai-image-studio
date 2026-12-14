"""File menu and source picker for the modern workstation preview."""

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re

from PIL import Image
import streamlit as st

from ..media import (
    H264_TYPES, MAX_VIDEO_FRAME, MPEG_TYPES, frame_sort_key,
    parse_vcdemo_header, raw_frame_count, read_raw_frame, read_video_frame,
)

OPEN_IMAGE = "開啟圖片"
OPEN_CAMERA = "即時攝影機"
OPEN_SEQUENCE = "開啟影像序列"
OPEN_MPEG = "開啟 MPEG 串流"
OPEN_H264 = "開啟 H.264 串流"
SOURCE_MODES = (OPEN_IMAGE, OPEN_CAMERA, OPEN_SEQUENCE, OPEN_MPEG, OPEN_H264)


@dataclass(frozen=True)
class ImageSequence:
    count: int
    current: int
    key: str
    read: Callable[[int], Image.Image]  # 1-based frame number


@dataclass(frozen=True)
class Source:
    image: Image.Image
    name: str
    size: int
    token: tuple
    details: str = ""
    sequence: ImageSequence | None = None


def file_menu():
    return st.radio("開啟來源", SOURCE_MODES, key="preview_source_mode")


def _image_source(upload, read_image, *, details=""):
    token = sha256(upload.getvalue()).hexdigest()
    return Source(read_image(upload), upload.name, upload.size, ("still", token, upload.name), details)


def camera_source(read_image):
    with st.container(border=True, key="preview_card_camera"):
        st.subheader("即時攝影機")
        enabled = st.toggle("啟用攝影機", key="preview_camera_enabled")
        if enabled:
            st.caption("允許瀏覽器使用攝影機，並按拍照。只有擷取的單張照片會送到工作區。")
            photo = st.camera_input("即時預覽與拍照", key="preview_camera_photo",
                                    resolution="720p", width=540)
            if photo is not None:
                st.session_state.camera_capture = _image_source(photo, read_image, details="攝影機擷取")
        source = st.session_state.get("camera_capture")
        if source is not None:
            st.caption("已擷取照片。可關閉攝影機並繼續使用這張影像。")
        elif not enabled:
            st.caption("開啟後可預覽鏡頭並擷取照片。")
        return source


def _move_frame(key, offset):
    st.session_state[key] += offset


def _frame_picker(count, key):
    if key not in st.session_state:
        st.session_state[key] = 1
    current = st.number_input("目前影格", min_value=1, max_value=count, key=key, disabled=count == 1)
    previous, following = st.columns(2)
    previous.button("上一格", on_click=_move_frame, args=(key, -1), disabled=current == 1, width="stretch")
    following.button("下一格", on_click=_move_frame, args=(key, 1), disabled=current == count, width="stretch")
    return current


def _select_sequence(formats, read_image):
    kind = st.radio("序列格式", ["多張圖片", "原始 Y／YUV"], horizontal=True, key="preview_sequence_format")
    if kind == "多張圖片":
        uploads = st.file_uploader("依檔名排序的影像序列", type=[*formats, "seq"],
                                   accept_multiple_files=True, key="preview_sequence")
        if not uploads:
            return None
        descriptors = [file for file in uploads if Path(file.name).suffix.lower() == ".seq"]
        if len(descriptors) > 1:
            raise ValueError("一次請只選一個 .seq 描述檔。")
        if descriptors:
            descriptor = descriptors[0]
            if not descriptor.getvalue().startswith(b"BM"):
                raise ValueError("VcDemo 的 .seq 應是第一張影格的 BMP 副本。")
            prefix = re.escape(Path(descriptor.name).stem)
            pattern = re.compile(rf"{prefix}([0-9]+)\.bmp", re.IGNORECASE)
            indexed = {1: descriptor}
            for file in uploads:
                match = pattern.fullmatch(file.name)
                if match and int(match[1]) > 1:
                    indexed[int(match[1])] = file
            numbers = sorted(indexed)
            frames = [indexed[n] for n in numbers]
            st.caption("後續影格請一併選取同名的編號 BMP；瀏覽器需要你選取原始檔案。")
            if numbers[-1] != len(numbers):
                st.warning("影格編號有缺號，預覽將依已上傳的影格依序播放。")
        else:
            frames = sorted(uploads, key=lambda file: frame_sort_key(file.name))
        digest = sha256()
        for frame in frames:
            digest.update(frame.name.encode("utf-8"))
            digest.update(sha256(frame.getbuffer()).digest())
        key = f"sequence_{digest.hexdigest()}"
        count = len(frames)
        number = _frame_picker(count, key)
        file = frames[number - 1]
        sequence = ImageSequence(count, number, key, lambda n: read_image(frames[n - 1]))
        return Source(sequence.read(number), file.name, file.size, (key, number),
                      f"圖片序列 · 第 {number} / {count} 格", sequence)

    upload = st.file_uploader("原始 Y／YUV 檔", type=["y", "yuv"], key="preview_raw")
    if upload is None:
        return None
    yuv = Path(upload.name).suffix.lower() == ".yuv"
    header_file = st.file_uploader("VcDemo .hdr 標頭（選填）", type=["hdr"], key="preview_raw_header")
    if header_file is None:
        st.caption("YUV 採 I420（8-bit 4:2:0）；.y 是 8-bit 灰階。請輸入檔案的原始尺寸。")
        w, h = st.columns(2)
        width = w.number_input("寬度（px）", 1, 8192, value=352)
        height = h.number_input("高度（px）", 1, 8192, value=288)
    else:
        header = parse_vcdemo_header(header_file.getvalue())
        width, height, yuv = header.width, header.height, header.yuv
        st.caption(f"已從 .hdr 讀入 {width} × {height} px · {header.frames} 格")
    count = raw_frame_count(upload.size, width, height, yuv=yuv)
    if header_file is not None and count != header.frames:
        raise ValueError(f".hdr 標示 {header.frames} 格，實際讀到 {count} 格。請確認配對檔案。")
    data = upload.getbuffer()
    key = f"sequence_{sha256(data).hexdigest()}_{width}_{height}_{int(yuv)}"
    number = _frame_picker(count, key)
    sequence = ImageSequence(count, number, key, lambda n: read_raw_frame(data, width, height, n - 1, yuv=yuv))
    return Source(sequence.read(number), upload.name, upload.size, (key, number),
                  f"原始序列 · 第 {number} / {count} 格", sequence)


def _select_video(mode):
    extensions = MPEG_TYPES if mode == OPEN_MPEG else H264_TYPES
    upload = st.file_uploader("本機影片串流檔", type=list(extensions), key=f"preview_stream_{extensions[0]}")
    if upload is None:
        return None
    number = st.number_input("目前影格", min_value=1, max_value=MAX_VIDEO_FRAME, value=1)
    data = upload.getbuffer()
    extension = Path(upload.name).suffix.lower().lstrip(".")
    token = ("stream", sha256(data).hexdigest(), extension, number)
    if st.button("讀取影格", type="primary", width="stretch"):
        st.session_state.pop("preview_video_frame", None)
        with st.spinner(f"正在解碼第 {number} 格…"):
            image = read_video_frame(data, extension, number - 1)
            st.session_state.preview_video_frame = Source(
                image, upload.name, upload.size, token, f"{extension.upper()} · 第 {number} 格"
            )
    source = st.session_state.get("preview_video_frame")
    if source is not None and source.token == token:
        return source
    st.caption("輸入影格編號後，按「讀取影格」。預覽最多讀取前 300 格。")
    return None


def select_source(mode, formats, read_image):
    st.subheader(mode)
    if mode == OPEN_IMAGE:
        upload = st.file_uploader("選擇一張圖片", type=formats, key="preview_still_input")
        return _image_source(upload, read_image) if upload is not None else None
    if mode == OPEN_SEQUENCE:
        return _select_sequence(formats, read_image)
    return _select_video(mode)
