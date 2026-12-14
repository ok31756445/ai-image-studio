"""Streamlit interface for the Digital Darkroom workspaces."""

from hashlib import sha256
from html import escape
from io import BytesIO

import numpy as np
import pandas as pd
from PIL import Image, UnidentifiedImageError
import streamlit as st

from python_image_studio.core import (
    MAX_IMAGE_PIXELS, adjust_color, apply_convolution, channel_plane, encode_image,
    image_metadata, psnr, validate_kernel,
)
from python_image_studio.dct import MAX_QUANTIZATION_STEP, forward_dct, inverse_dct, quantize_dct
from python_image_studio.face import annotate_faces, detect_faces
from python_image_studio.permutation import MAX_ROUNDS, permute_pixels
from python_image_studio.tools.file_source import OPEN_CAMERA, OPEN_IMAGE, camera_source, file_menu, select_source
from python_image_studio.studio_ui import distribution, heading, metadata_panel, navigation, sample_source
from python_image_studio.workbench import FACE_MODEL, PRESETS, _preset_matrix, _render_compare

FORMATS = ["png", "jpg", "jpeg", "bmp"]
ODD_SIZES = list(range(1, 32, 2))
RESULT_KEYS = ("filter_result", "face_result", "dct_result", "idct_result", "scramble_result", "restore_result")


def clear_results():
    for key in (*RESULT_KEYS, "lab_result", "lab_curve", "spiht_stream", "spiht_result", "retouch_result"):
        st.session_state.pop(key, None)
    st.session_state.editor_revision = st.session_state.get("editor_revision", 0) + 1


def read_image(upload):
    with Image.open(BytesIO(upload.getvalue())) as image:
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise ValueError("影像超過 3,200 萬像素，請先縮小。")
        image.load()
        loaded = image.copy()
        loaded.format = image.format
        return loaded


def download(image, label, filename):
    if isinstance(image, np.ndarray):
        image = Image.fromarray(image)
    st.download_button(label, encode_image(image), filename, "image/png", on_click="ignore", width="stretch")


def show_metrics(values, *, zero_ratio=None):
    score, mse = values
    columns = st.columns(3 if zero_ratio is not None else 2)
    columns[0].metric("PSNR", "∞ dB" if np.isinf(score) else f"{score:.2f} dB")
    columns[1].metric("MSE", f"{mse:.4g}" if mse else "0.00")
    if zero_ratio is not None:
        columns[2].metric("零係數比例", f"{zero_ratio:.1%}")


def reset_color():
    for channel in "RGBYUV":
        st.session_state[f"preview_gain_{channel}"] = 100


def select_channel():
    st.session_state.studio_view = "調整後影像" if st.session_state.studio_channel == "Original" else "色彩通道"


def render_workbench(image, metadata, details):
    with st.container(key="studio_desk"):
        controls, stage, inspector = st.columns([1, 2.85, 1.04], gap="small")
    with controls, st.container(key="studio_controls"):
        heading("tune", "色彩調整")
        space = st.segmented_control("色彩空間", ["RGB", "YUV"], default="RGB", required=True,
                                     label_visibility="collapsed", width="stretch", key="studio_space")
        gains = [
            st.slider(f"{channel} 增益", 0, 200, key=f"preview_gain_{channel}", format="%d%%")
            for channel in space
        ]
        st.button("重設色彩", icon=":material/refresh:", on_click=reset_color, width="stretch")
        adjusted = adjust_color(image, space, *(value / 100 for value in gains))
        st.divider()
        heading("grid_on", "自訂卷積濾波")
        preset = st.selectbox("預設濾鏡", list(PRESETS))
        with st.expander("編輯矩陣與尺寸"):
            rows = st.select_slider("列數", ODD_SIZES, value=3)
            cols = st.select_slider("欄數", ODD_SIZES, value=3)
            matrix = st.data_editor(
                pd.DataFrame(_preset_matrix(preset, rows, cols)),
                key=f"preview_kernel_{rows}_{cols}_{preset}", hide_index=True, width="stretch",
                height=min(320, 42 + 35 * rows),
            )
        normalization = st.selectbox("正規化", ["權重總和", "不正規化", "自訂除數"])
        divisor = st.number_input("自訂除數", value=1.0) if normalization == "自訂除數" else 1.0
        bias = st.number_input("偏移量", value=0.0)
        signature = (space, *gains)
        if st.button("套用卷積濾波", type="primary", width="stretch"):
            try:
                spec = validate_kernel(matrix.to_numpy(), normalization, divisor, bias)
                with st.spinner("正在套用卷積濾波…"):
                    filtered = apply_convolution(adjusted, spec)
                    st.session_state.filter_result = (signature, filtered, psnr(adjusted, filtered))
                    st.session_state.studio_view = "濾波前後"
            except ValueError as error:
                st.error(str(error))
    with inspector, st.container(key="studio_inspector"):
        distribution_slot = st.container()
        st.session_state.setdefault("studio_channel", "Original")
        channel = st.segmented_control(
            "檢視通道", ["Original", *"RGBYUV"], required=True,
            format_func=lambda c: "全" if c == "Original" else c,
            key="studio_channel", on_change=select_channel, width="stretch", label_visibility="collapsed",
        )
        with distribution_slot:
            distribution(adjusted, channel)
        st.divider()
        metadata_panel(metadata, details)
        st.divider()
        heading("face", "人臉分析")
        if st.button("啟動人臉偵測", icon=":material/face:", width="stretch"):
            try:
                with st.spinner("正在偵測人臉…"):
                    detections = detect_faces(adjusted, FACE_MODEL)
                    st.session_state.face_result = (signature, detections, annotate_faces(adjusted, detections))
                    st.session_state.studio_view = "人臉結果"
            except (RuntimeError, ValueError, ImportError, OSError) as error:
                st.error(f"人臉偵測失敗：{error}")
        face_result = st.session_state.get("face_result")
        if face_result is not None and face_result[0] == signature:
            detections = face_result[1]
            st.metric("偵測人臉", len(detections))
            if detections:
                st.metric("平均信心度", f"{np.mean([d['confidence'] for d in detections]):.1%}")
                with st.expander("逐臉信心度與座標"):
                    st.dataframe([
                        {"信心度": f"{d['confidence']:.1%}", "邊界框": f"({d['x']}, {d['y']}) · {d['width']}×{d['height']}"}
                        for d in detections
                    ], hide_index=True, width="stretch")

    filtered = st.session_state.get("filter_result")
    views = ["調整後影像", "原始影像", "色彩通道", "調整前後"]
    if filtered is not None and filtered[0] == signature:
        views.append("濾波前後")
    if face_result is not None and face_result[0] == signature:
        views.append("人臉結果")
    if st.session_state.get("studio_view") not in views:
        st.session_state.studio_view = views[0]
    with stage, st.container(key="studio_canvas"):
        with st.container(horizontal=True, vertical_alignment="center", key="studio_toolbar"):
            filename = escape(metadata["檔名"])
            if st.session_state.source_token[0] == "sample":
                filename += ' <small>範例</small>'
            st.html(f'<div class="studio-file">{filename}</div>', width="stretch")
            view = st.selectbox("畫布檢視", views, key="studio_view", label_visibility="collapsed", width=156)
        export = adjusted
        if view == "濾波前後":
            export = filtered[1]
            _render_compare(adjusted, export)
            show_metrics(filtered[2])
        elif view == "調整前後":
            _render_compare(np.asarray(image.convert("RGB")), adjusted, labels=("原始影像", "調整後"))
        else:
            if view == "人臉結果":
                export = face_result[2]
            elif view == "色彩通道":
                export = channel_plane(adjusted, channel)
            elif view == "原始影像":
                export = image.convert("RGB") if image.mode in ("CMYK", "F") else image
            st.image(export, width="stretch")
        with st.container(horizontal=True, vertical_alignment="center", key="studio_footer"):
            st.caption(f"{metadata['解析度']}　·　{metadata['色彩維度']}", width="stretch")
            st.download_button("匯出 PNG", encode_image(export), "workbench.png", "image/png",
                               icon=":material/download:", on_click="ignore", type="primary")


def render_frequency(image):
    controls, stage = st.columns([1, 2.5], gap="large")
    with controls, st.container(border=True, key="preview_card_frequency"):
        st.subheader("頻域轉換")
        if st.button("轉灰階並執行 DCT", type="primary", width="stretch"):
            try:
                with st.spinner("正在執行 8×8 DCT…"):
                    st.session_state.dct_result = forward_dct(image)
                st.session_state.pop("idct_result", None)
            except ValueError as error:
                st.error(str(error))
        result = st.session_state.get("dct_result")
        if result is not None:
            rows, cols = result.coefficients.shape[:2]
            st.caption(f"{rows * cols:,} 個區塊 · 補齊後 {cols * 8} × {rows * 8} px")
            mode = st.radio("重建模式", ["完整係數", "有損量化"])
            step = st.slider("量化步長 Q", 1, MAX_QUANTIZATION_STEP, 32) if mode == "有損量化" else None
            if st.button("執行 IDCT", width="stretch"):
                with st.spinner("正在重建影像…"):
                    work = quantize_dct(result, step) if step is not None else result
                    reconstructed = inverse_dct(work)
                    zeros = None if step is None else 1 - np.count_nonzero(work.coefficients) / work.coefficients.size
                    st.session_state.idct_result = (step, reconstructed, psnr(result.grayscale, reconstructed), zeros)
            with st.expander("量化前的 DCT 頻譜"):
                st.image(result.preview, caption="對數幅值", width="stretch")
    with stage, st.container(border=True, key="preview_stage_frequency"):
        st.subheader("灰階重建比較")
        if result is None:
            st.info("從左側執行 DCT，即可建立灰階影像和頻率係數。")
            return
        original, reconstruction = st.columns(2)
        original.image(result.grayscale, caption="灰階原圖", width="stretch")
        output = st.session_state.get("idct_result")
        if output is None or output[0] != step:
            reconstruction.info("依目前設定執行 IDCT，即可查看重建圖與誤差。")
            return
        reconstruction.image(output[1], caption="IDCT 重建", width="stretch")
        show_metrics(output[2], zero_ratio=output[3])
        download(output[1], "下載灰階重建 PNG", "idct-grayscale.png")


def color_pixels(image):
    alpha = "A" in image.getbands() or "transparency" in image.info
    return np.asarray(image.convert("RGBA" if alpha else "RGB"))


def render_scramble(image):
    controls, stage = st.columns([1, 2.5], gap="large")
    with controls, st.container(border=True, key="preview_card_scramble"):
        st.subheader("打散參數")
        k = st.slider("矩陣參數 k", 0, 1024, 1)
        rounds = st.slider("打散輪數 r", 1, MAX_ROUNDS, 8)
        settings = (k, rounds)
        current = st.session_state.get("scramble_result")
        scrambled = current if current is not None and current[0] == settings else None
        if st.button("打散來源影像", type="primary", width="stretch", disabled=image is None):
            try:
                with st.spinner("正在打散像素…"):
                    pixels = permute_pixels(color_pixels(image), k, rounds)
                    scrambled = (settings, pixels, psnr(image, pixels))
                    st.session_state.scramble_result = scrambled
                st.session_state.pop("restore_result", None)
            except ValueError as error:
                st.error(str(error))
        external = st.file_uploader("上傳打散 PNG 還原", type=["png"], key="preview_scrambled_input")
        external_token = sha256(external.getvalue()).hexdigest() if external is not None else None
        restore_key = (settings, external_token)
        restore_label = "還原上傳的 PNG" if external is not None else "還原本次打散"
        if st.button(restore_label, width="stretch", disabled=external is None and scrambled is None):
            try:
                with st.spinner("正在還原像素…"):
                    source = color_pixels(read_image(external)) if external is not None else scrambled[1]
                    pixels = permute_pixels(source, k, rounds, inverse=True)
                    metrics = psnr(image, pixels) if external is None else None
                    st.session_state.restore_result = (restore_key, pixels, metrics)
            except (ValueError, OSError, Image.DecompressionBombError) as error:
                st.error(f"無法還原影像：{error}")
        st.caption("重新上傳打散影像時，請使用與打散時相同的 k 和 r。")

    with stage, st.container(border=True, key="preview_stage_scramble"):
        st.subheader("打散結果比較")
        original, permuted, restored = st.columns(3)
        with original:
            if image is not None:
                st.image(image, caption="原始影像", width="stretch")
            else:
                st.caption("尚未上傳原圖")
        with permuted:
            if scrambled is not None:
                st.image(scrambled[1], caption="打散圖", width="stretch")
                download(scrambled[1], "下載打散 PNG", f"scrambled-k{k}-r{rounds}.png")
            else:
                st.caption("等待打散")
        output = st.session_state.get("restore_result")
        with restored:
            if output is not None and output[0] == restore_key:
                st.image(output[1], caption="還原圖", width="stretch")
                download(output[1], "下載還原 PNG", f"restored-k{k}-r{rounds}.png")
            else:
                st.caption("等待還原")
        if scrambled is not None:
            st.markdown("**原圖與打散圖**")
            show_metrics(scrambled[2])
        if output is not None and output[0] == restore_key:
            if output[2] is None:
                st.info("外部打散圖沒有對應的原圖基準，因此不顯示還原 PSNR 與 MSE。")
            else:
                st.markdown("**原圖與還原圖**")
                show_metrics(output[2])


def run_darkroom(*, preview=False, compression_lab=False):
    page_title = "AI 光影研究室"
    if preview and compression_lab:
        page_title += " · 壓縮實驗室預覽"
    elif preview:
        page_title += " · Stitch 預覽"
    st.set_page_config(page_title=page_title, layout="wide", page_icon=":material/camera:")
    frequency_label = "壓縮實驗室" if compression_lab else "8×8 DCT／IDCT"
    names = ["影像工作台", frequency_label, "像素打散／還原"]
    if compression_lab:
        names.extend(["影像串列", "比較與紀錄"])
    active, picker = navigation(names, clear_results)
    source = None
    with picker:
        mode = file_menu() if compression_lab else OPEN_IMAGE
        if mode == OPEN_CAMERA:
            st.caption("在主畫面啟用攝影機並擷取照片。")
        else:
            st.session_state.pop("camera_capture", None)
            try:
                source = select_source(mode, FORMATS, read_image)
                if mode == OPEN_IMAGE and source is None:
                    source = sample_source()
                    st.caption("目前使用範例照片，選取圖片即可替換。")
                if source:
                    st.text(f"已載入 {source.name}")
            except (ValueError, UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
                st.error(f"無法讀取來源：{error}")
        st.caption("每檔上限 40 MB，單張圖片最多 32 MP。")

    if mode == OPEN_CAMERA:
        try:
            source = camera_source(read_image)
        except (ValueError, UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
            st.error(f"無法讀取攝影機照片：{error}")

    token = source.token if source else None
    if token != st.session_state.get("source_token"):
        st.session_state.source_token = token
        clear_results()
        reset_color()
        st.session_state.studio_view = "調整後影像"
        st.session_state.studio_channel = "Original"
    image = source.image if source else None
    for channel in "RGBYUV":
        key = f"preview_gain_{channel}"
        st.session_state[key] = st.session_state.get(key, 100)

    if source and active != "影像工作台":
        st.html(f'<div class="studio-file">{escape(source.name)}　·　{image.width} × {image.height} px　{escape(source.details)}</div>')
    if active == "影像工作台":
        if source:
            metadata = image_metadata(image, source.name, source.size)
            tool = st.segmented_control(
                "工作台工具", ["色彩、濾波與分析", "修補與去背", "自訂浮水印"], default="色彩、濾波與分析",
                wrap=True,
                required=True, key="workbench_tool", label_visibility="collapsed",
            )
            if tool == "修補與去背":
                from .tools.retouch import render

                render(source)
            elif tool == "自訂浮水印":
                from .tools.watermark import render

                render(source)
            else:
                render_workbench(image, metadata, source.details)
        elif mode != OPEN_CAMERA:
            st.info(f"請在「開啟檔案」中選擇來源。現在的模式為「{mode}」。")
    elif active == frequency_label:
        if compression_lab:
            from .tools.compression_lab import render, select_mode

            if image is None:
                select_mode()
                st.info("請從「開啟檔案」載入影像，再執行實驗。")
            else:
                render(image)
        elif image is None:
            st.info("請先載入影像。")
        else:
            render_frequency(image)
    elif active == "像素打散／還原":
        render_scramble(image)
    elif active == "影像串列":
        from .tools.video_tools import render

        render(source)
    elif active == "比較與紀錄":
        from .tools.lab_records import render

        render(source)
