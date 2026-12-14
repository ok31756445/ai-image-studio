"""VcDemo-inspired sequence playback, motion estimation and video codecs."""

from dataclasses import dataclass
from hashlib import sha256
from math import atan2, cos, sin
from pathlib import Path

from PIL import Image, ImageDraw
import streamlit as st

from ..compression import difference_heatmap
from ..core import encode_image, psnr
from ..media import H264_TYPES, MPEG_TYPES, iter_video_frames, read_video_frame
from ..video import ENCODERS, FRAME_RATES, MAX_ENCODE_FRAMES, encode_video, estimate_motion
from . import sequence_player
from .file_source import Source

MODES = {
    "VPLY": "播放影像串列", "ME": "運動估測", "MEnc": "MPEG-1 編碼",
    "MDec": "MPEG 解碼", "HEnc": "H.264 編碼", "HDec": "H.264 解碼",
}


@dataclass(frozen=True)
class Encoded:
    data: bytes
    extension: str
    fps: int
    count: int


def _draw_vectors(image, vectors):
    overlay = image.convert("RGB")
    draw = ImageDraw.Draw(overlay)
    for x, y, dx, dy in vectors:
        if dx == dy == 0:
            continue
        tx, ty = x + dx, y + dy
        angle = atan2(dy, dx)
        draw.line([(x, y), (tx, ty)], fill="#FBBF24", width=2)
        for turn in (-0.55, 0.55):
            tip = (tx - 3.5 * cos(angle + turn), ty - 3.5 * sin(angle + turn))
            draw.line([(tx, ty), tip], fill="#FBBF24", width=2)
    return overlay


def _motion(source):
    if source is None or source.sequence is None or source.sequence.count < 2:
        st.info("從「開啟檔案 → 開啟影像序列」載入至少兩格，才能估測運動。")
        return
    sequence = source.sequence
    controls, results = st.columns([1, 2.7], gap="large")
    with controls, st.container(border=True, key="preview_card_motion"):
        st.subheader("ME 運動估測")
        target = st.number_input("目前影格", 2, sequence.count, value=max(2, sequence.current), key="motion_target")
        st.caption(f"參考影格：第 {target - 1} 格")
        block = st.select_slider("區塊邊長（px）", [8, 16, 32], value=16)
        radius = st.select_slider("搜尋半徑（px）", [4, 8, 16], value=8)
        settings = (sequence.key, target, block, radius)
        if st.button("估測區塊位移", type="primary", width="stretch"):
            try:
                with st.spinner("搜尋參考影格中的區塊…"):
                    previous = sequence.read(target - 1)
                    current = sequence.read(target)
                    estimate = estimate_motion(previous, current, block, radius)
                    current_gray = current.convert("L")
                    st.session_state.motion_result = (
                        settings, _draw_vectors(current, estimate.vectors), estimate.prediction,
                        difference_heatmap(current_gray, estimate.prediction), psnr(current_gray, estimate.prediction),
                    )
            except (ValueError, OSError, Image.DecompressionBombError) as error:
                st.error(str(error))
    with results, st.container(border=True, key="preview_stage_motion"):
        st.subheader("向量與預測結果")
        saved = st.session_state.get("motion_result")
        if saved is None or saved[0] != settings:
            st.info("選定相鄰影格後，執行區塊比對。")
            return
        _, vectors, prediction, heatmap, (score, mse) = saved
        view = st.radio("檢視結果", ["運動向量", "補償預測", "預測誤差"], horizontal=True)
        image = {"運動向量": vectors, "補償預測": prediction, "預測誤差": heatmap}[view]
        st.image(image, width="stretch")
        if view == "運動向量":
            st.caption("箭頭從目前區塊指向前一格的最佳匹配位置。零位移不繪製。")
        else:
            st.caption("預測結果以區塊匹配重建，並和目前影格的灰階亮度比較。")
        left, right = st.columns(2)
        left.metric("PSNR", "∞ dB" if score == float("inf") else f"{score:.2f} dB")
        right.metric("MSE", f"{mse:.3g}")


def _encode(source, codec, mode):
    if source is None or source.sequence is None:
        st.info("從「開啟檔案 → 開啟影像序列」載入來源影格後即可編碼。")
        return
    sequence = source.sequence
    key = f"encoded_{codec}"
    controls, results = st.columns([1, 2.7], gap="large")
    with controls, st.container(border=True, key="preview_card_encoder"):
        st.subheader(f"{mode} {MODES[mode]}")
        fps = st.selectbox("每秒影格", FRAME_RATES, index=1)
        start = st.number_input("起始影格", 1, sequence.count, value=1)
        maximum = min(MAX_ENCODE_FRAMES, sequence.count - start + 1)
        count = st.number_input("編碼格數", 1, maximum, value=maximum)
        gop = st.slider("GOP 長度（格）", 1, 30, 12)
        if codec == "mpeg":
            quality = st.slider("量化尺度 Q", 2, 31, 6)
        else:
            quality = st.slider("CRF 品質參數", 0, 51, 23)
        st.caption("數值越小，通常畫質越高。4:2:0 編碼需要偶數寬高。")
        settings = (sequence.key, start, count, fps, quality, gop)
        if st.button("開始編碼", type="primary", width="stretch"):
            try:
                with st.spinner("正在編碼片段…"):
                    data = encode_video(sequence.read, start=start, count=count, codec=codec,
                                        fps=fps, quality=quality, gop=gop)
                    st.session_state[key] = (settings, Encoded(data, ENCODERS[codec][1], fps, count))
            except (ValueError, OSError, Image.DecompressionBombError) as error:
                st.error(str(error))
    with results, st.container(border=True, key="preview_stage_encoder"):
        st.subheader("編碼結果")
        saved = st.session_state.get(key)
        if saved is None or saved[0] != settings:
            st.info("選定範圍和參數後開始編碼。")
            return
        encoded = saved[1]
        details = st.columns(3)
        details[0].metric("影格", encoded.count)
        details[1].metric("檔案大小", f"{len(encoded.data) / 1024:.2f} KiB")
        details[2].metric("實際位元率", f"{len(encoded.data) * 8 * fps / count / 1000:.1f} kb/s")
        st.download_button(
            "下載原始視訊串流", encoded.data, f"encoded.{encoded.extension}", "application/octet-stream",
            width="stretch", on_click="ignore",
        )
        st.caption(f"可切換到 {'MDec' if codec == 'mpeg' else 'HDec'}，直接解碼這份結果。")


def _decode(codec, mode):
    controls, results = st.columns([1, 2.7], gap="large")
    with controls, st.container(border=True, key="preview_card_decoder"):
        st.subheader(f"{mode} {MODES[mode]}")
        previous = st.session_state.get(f"encoded_{codec}")
        local = previous is not None and st.radio("來源", ["本次編碼結果", "上傳檔案"]) == "本次編碼結果"
        encoded = previous[1] if local else None
        if encoded is not None:
            data, extension, fps = encoded.data, encoded.extension, encoded.fps
        else:
            extensions = MPEG_TYPES if codec == "mpeg" else H264_TYPES
            uploaded = st.file_uploader("上傳原始視訊串流", type=list(extensions), key=f"decoder_upload_{codec}")
            data = uploaded.getvalue() if uploaded is not None else None
            extension = Path(uploaded.name).suffix.lower().lstrip(".") if uploaded is not None else None
            fps = 25
        count = st.number_input("最多解碼格數", 1, 120, value=min(120, encoded.count) if encoded else 60)
        settings = (sha256(data).hexdigest(), extension, count) if data is not None else None
        if st.button("開始解碼", type="primary", width="stretch", disabled=data is None):
            st.session_state.pop(f"decode_{codec}", None)
            try:
                with st.spinner("正在解碼並準備播放器…"):
                    frames = [sequence_player.player_frame(frame) for frame in iter_video_frames(data, extension, limit=count)]
                    if not frames:
                        raise ValueError("檔案沒有可解碼的視訊影格。")
                    st.session_state[f"decode_{codec}"] = (settings, frames)
            except (ValueError, OSError) as error:
                st.error(str(error))
    with results, st.container(border=True, key="preview_stage_decoder"):
        st.subheader("解碼預覽")
        saved = st.session_state.get(f"decode_{codec}")
        if saved is None or saved[0] != settings:
            st.info("選擇串流後執行解碼，可播放與逐格查看結果。")
            return
        frames = saved[1]
        st.caption(f"已解碼 {len(frames)} 格。播放器可自行調整 FPS。")
        sequence_player.show_player(frames, fps=fps)
        with st.expander("擷取原尺寸影格"):
            number = st.number_input("要擷取的影格", 1, len(frames), value=1)
            if st.button("準備 PNG"):
                try:
                    frame = read_video_frame(data, extension, number - 1)
                    st.session_state[f"snapshot_{codec}"] = (settings, number, encode_image(frame))
                except (ValueError, OSError) as error:
                    st.error(str(error))
            snapshot = st.session_state.get(f"snapshot_{codec}")
            if snapshot is not None and snapshot[:2] == (settings, number):
                st.download_button("下載影格 PNG", snapshot[2], f"frame-{number}.png", "image/png", on_click="ignore")


def render(source):
    mode = st.segmented_control(
        "串列工具", list(MODES), default="VPLY", selection_mode="single",
        key="sequence_tool", width="stretch",
    ) or "VPLY"
    if mode == "VPLY":
        sequence_player.render(source)
    elif mode == "ME":
        _motion(source)
    elif mode in ("MEnc", "HEnc"):
        _encode(source, "mpeg" if mode == "MEnc" else "h264", mode)
    else:
        _decode("mpeg" if mode == "MDec" else "h264", mode)
