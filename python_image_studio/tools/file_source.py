"""File menu and source picker for the modern workstation preview."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from PIL import Image
import streamlit as st

from ..media import (
    H264_TYPES, MAX_VIDEO_FRAME, MPEG_TYPES, frame_sort_key,
    raw_frame_count, read_raw_frame, read_video_frame,
)

OPEN_IMAGE = "開啟圖片"
OPEN_SEQUENCE = "開啟影像序列"
OPEN_MPEG = "開啟 MPEG 串流"
OPEN_H264 = "開啟 H.264 串流"
SOURCE_MODES = (OPEN_IMAGE, OPEN_SEQUENCE, OPEN_MPEG, OPEN_H264)


@dataclass(frozen=True)
class Source:
    image: Image.Image
    name: str
    size: int
    token: tuple
    details: str = ""


def file_menu():
    with st.popover("檔案", width="stretch"):
        return st.radio("開啟來源", SOURCE_MODES, key="preview_source_mode")


def _image_source(upload, read_image, *, details=""):
    token = sha256(upload.getvalue()).hexdigest()
    return Source(read_image(upload), upload.name, upload.size, ("still", token, upload.name), details)


def _select_sequence(formats, read_image):
    kind = st.radio("序列格式", ["多張圖片", "原始 Y／YUV"], horizontal=True, key="preview_sequence_format")
    if kind == "多張圖片":
        uploads = st.file_uploader("依檔名排序的影像序列", type=formats,
                                   accept_multiple_files=True, key="preview_sequence")
        if not uploads:
            return None
        frames = sorted(uploads, key=lambda file: frame_sort_key(file.name))
        number = st.number_input("目前影格", min_value=1, max_value=len(frames), value=1)
        return _image_source(frames[number - 1], read_image, details=f"圖片序列 · 第 {number} / {len(frames)} 格")

    upload = st.file_uploader("原始 Y／YUV 檔", type=["y", "yuv"], key="preview_raw")
    if upload is None:
        return None
    yuv = Path(upload.name).suffix.lower() == ".yuv"
    st.caption("YUV 採 I420（8-bit 4:2:0）；.y 是 8-bit 灰階。請輸入檔案的原始尺寸。")
    w, h = st.columns(2)
    width = w.number_input("寬度（px）", 1, 8192, value=352)
    height = h.number_input("高度（px）", 1, 8192, value=288)
    count = raw_frame_count(upload.size, width, height, yuv=yuv)
    number = st.number_input("目前影格", min_value=1, max_value=count, value=1)
    data = upload.getbuffer()
    image = read_raw_frame(data, width, height, number - 1, yuv=yuv)
    token = ("raw", sha256(data).hexdigest(), width, height, number, yuv)
    return Source(image, upload.name, upload.size, token, f"原始序列 · 第 {number} / {count} 格")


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
