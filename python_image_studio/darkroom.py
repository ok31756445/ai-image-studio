"""Streamlit interface for the Digital Darkroom workspaces."""

from hashlib import sha256
from io import BytesIO

import numpy as np
import pandas as pd
from PIL import Image, UnidentifiedImageError
import streamlit as st

from python_image_studio.core import (
    MAX_IMAGE_PIXELS, adjust_color, apply_convolution, channel_plane, encode_image,
    histogram, image_metadata, psnr, validate_kernel,
)
from python_image_studio.dct import MAX_QUANTIZATION_STEP, forward_dct, inverse_dct, quantize_dct
from python_image_studio.face import annotate_faces, detect_faces
from python_image_studio.permutation import MAX_ROUNDS, permute_pixels
from python_image_studio.tools.file_source import Source, file_menu, select_source
from python_image_studio.workbench import FACE_MODEL, PRESETS, _preset_matrix, _render_compare

FORMATS = ["png", "jpg", "jpeg", "bmp"]
ODD_SIZES = list(range(1, 32, 2))
RESULT_KEYS = ("filter_result", "face_result", "dct_result", "idct_result", "scramble_result", "restore_result")

STYLE = """
<style>
.stApp { --surface:#1B2029; --stage:#090E17; --edge:#2C303A; --accent:#F59E0B; }
.block-container { padding:3.5rem clamp(1rem, 3vw, 3rem) 2rem; max-width:96rem; }
[data-testid="stSidebar"] { border-right:1px solid var(--edge); }
[class*="st-key-preview_card"] { background:var(--surface); border-color:var(--edge); border-radius:12px; }
[class*="st-key-preview_stage"] { background:var(--stage); border-color:var(--edge); border-radius:16px; }
.st-key-preview_card_filebar { border-radius:8px; border-color:var(--edge); }
.st-key-preview_card_filebar [data-testid="stCaptionContainer"] { overflow-wrap:anywhere; }
[data-testid="stHeading"] h1 { font-size:clamp(1.75rem, 4vw, 2.65rem); letter-spacing:-.035em; }
[data-testid="stMetricValue"] { font-family:"Spline Sans Mono", Consolas, monospace; font-variant-numeric:tabular-nums; }
[data-testid="stBaseButton-primary"] { background:var(--accent); color:#14110c; font-weight:650; }
[data-testid="stButton"] button, [data-testid="stDownloadButton"] button { min-height:44px; }
button:focus-visible, input:focus-visible { outline:2px solid #FFBE53; outline-offset:2px; }
[role="tablist"] { flex-wrap:wrap; gap:.4rem 1.1rem; }
[role="tab"] { min-height:44px; white-space:normal; text-align:left; }
@media (max-width:767px) {
    .block-container { padding-inline:1rem; }
    [data-testid="stHorizontalBlock"] { flex-wrap:wrap; }
    [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { flex:1 1 100%; min-width:0; }
}
@media (prefers-reduced-motion:reduce) { *, *::before, *::after { animation:none!important; transition:none!important; } }
</style>
"""


def clear_results():
    for key in (*RESULT_KEYS, "lab_result", "lab_curve", "spiht_stream", "spiht_result"):
        st.session_state.pop(key, None)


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


def render_workbench(image):
    with st.sidebar:
        with st.container(border=True, key="preview_card_color"):
            st.subheader("色彩調整")
            space = st.radio("色彩空間", ["RGB", "YUV"], horizontal=True)
            gains = [
                st.slider(f"{channel} 增益", 0, 200, key=f"preview_gain_{channel}", format="%d%%")
                for channel in space
            ]
            st.button("重設色彩", on_click=reset_color, width="stretch")
        adjusted = adjust_color(image, space, *(value / 100 for value in gains))
        with st.container(border=True, key="preview_card_kernel"):
            st.subheader("自訂卷積濾波")
            rows = st.select_slider("列數", ODD_SIZES, value=3)
            cols = st.select_slider("欄數", ODD_SIZES, value=3)
            preset = st.selectbox("預設濾鏡", list(PRESETS))
            matrix = st.data_editor(
                pd.DataFrame(_preset_matrix(preset, rows, cols)),
                key=f"preview_kernel_{rows}_{cols}_{preset}", hide_index=True, width="stretch",
                height=min(320, 42 + 35 * rows),
            )
            normalization = st.selectbox("正規化", ["權重總和", "不正規化", "自訂除數"])
            divisor = st.number_input("自訂除數", value=1.0, disabled=normalization != "自訂除數")
            bias = st.number_input("偏移量", value=0.0)
            signature = (space, *gains)
            if st.button("套用卷積濾波", type="primary", width="stretch"):
                try:
                    spec = validate_kernel(matrix.to_numpy(), normalization, divisor, bias)
                    with st.spinner("正在套用卷積濾波…"):
                        filtered = apply_convolution(adjusted, spec)
                        st.session_state.filter_result = (signature, filtered, psnr(adjusted, filtered))
                except ValueError as error:
                    st.error(str(error))

    stage, inspector = st.columns([2, 1], gap="large")
    with inspector:
        with st.container(border=True, key="preview_card_inspect"):
            channels, faces = st.tabs(["色彩與直方圖", "人臉偵測"])
            with channels:
                channel = st.selectbox("檢視通道", list(("Original", *"RGBYUV")))
                bins = histogram(adjusted, channel)
                st.bar_chart(pd.DataFrame({"像素數量": bins}).rename_axis("像素強度"), height=185)
                st.caption(f"0–255 · {int(bins.sum()):,} 個像素")
            with faces:
                if st.button("啟動人臉偵測", width="stretch"):
                    try:
                        with st.spinner("正在偵測人臉…"):
                            detections = detect_faces(adjusted, FACE_MODEL)
                            st.session_state.face_result = (signature, detections, annotate_faces(adjusted, detections))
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
    views = ["調整後影像", "原始影像", "色彩通道"]
    if filtered is not None and filtered[0] == signature:
        views.insert(0, "濾波前後")
    if face_result is not None and face_result[0] == signature:
        views.append("人臉結果")
    with stage, st.container(border=True, key="preview_stage_workbench"):
        view = st.selectbox("畫布檢視", views)
        if view == "濾波前後":
            _render_compare(adjusted, filtered[1])
            show_metrics(filtered[2])
        elif view == "人臉結果":
            st.image(face_result[2], caption="人臉邊界框與關鍵點", width="stretch")
        elif view == "色彩通道":
            st.image(channel_plane(adjusted, channel), caption=f"{channel} 通道", width="stretch")
        elif view == "原始影像":
            st.image(image, caption="原始影像", width="stretch")
        else:
            st.image(adjusted, caption="RGB／YUV 調整結果", width="stretch")
        export = filtered[1] if "濾波前後" in views else adjusted
        download(export, "下載處理後 PNG", "workbench.png")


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
    st.set_page_config(page_title=page_title, layout="wide", initial_sidebar_state="expanded")
    st.markdown(STYLE, unsafe_allow_html=True)
    title, status = st.columns([3, 1], gap="large")
    with title:
        st.title("AI 光影研究室")
        if preview and compression_lab:
            st.caption("壓縮實驗室預覽")
        else:
            st.caption("Stitch 介面預覽" if preview else "影像處理與視覺分析工作台")
    with status:
        st.caption("上傳限 40 MB · 32 MP · CPU 推論")
        st.button("清除處理結果", on_click=clear_results, width="stretch")

    show_file_menu = compression_lab
    if show_file_menu:
        with st.container(border=True, key="preview_card_filebar"):
            menu, active = st.columns([1, 5], vertical_alignment="center")
            with menu:
                source_mode = file_menu()
            status_area = active.empty()

    with st.sidebar:
        source = None
        try:
            if show_file_menu:
                source = select_source(source_mode, FORMATS, read_image)
            else:
                st.subheader("來源影像")
                upload = st.file_uploader("上傳 PNG、JPG／JPEG 或 BMP", type=FORMATS)
                if upload is not None:
                    token = sha256(upload.getvalue()).hexdigest()
                    source = Source(read_image(upload), upload.name, upload.size, ("still", token))
        except (ValueError, UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
            st.error(f"無法讀取來源：{error}")
        token = source.token if source is not None else None
        if token != st.session_state.get("source_token"):
            st.session_state.source_token = token
            clear_results()
            reset_color()
        image = source.image if source is not None else None
        if source is not None:
            with st.container(border=True, key="preview_card_metadata"):
                metadata = image_metadata(image, source.name, source.size)
                st.text(metadata["檔名"])
                st.caption(f"{metadata['解析度']} · {metadata['像素']} · {metadata['格式']}")
                st.caption(f"{metadata['檔案大小']} · {metadata['色彩維度']}")
                if source.details:
                    st.caption(source.details)
    if show_file_menu:
        if source is None:
            status_area.caption(f"{source_mode} · 請在側欄選擇來源")
        else:
            label = f"{source.name} · {source.details}" if source.details else source.name
            status_area.text(label)

    # Keep the color controls when an inactive workspace stops rendering them.
    for channel in "RGBYUV":
        key = f"preview_gain_{channel}"
        st.session_state[key] = st.session_state.get(key, 100)

    frequency_label = "壓縮實驗室" if compression_lab else "8×8 DCT／IDCT"
    tab_names = ["影像工作台", frequency_label, "像素打散／還原"]
    if compression_lab:
        tab_names.extend(["影像串列", "比較與紀錄"])
    workbench, frequency, scramble, *extra_tabs = st.tabs(
        tab_names,
        key="stitch_preview_tabs", on_change="rerun",
    )
    if workbench.open:
        with workbench:
            if image is None:
                with st.container(border=True, key="preview_stage_empty"):
                    st.subheader("從上傳影像開始")
                    if show_file_menu:
                        st.write("使用上方「檔案」選單切換來源，載入後即可查看或處理目前的圖片與影格。")
                    else:
                        st.write("從側欄選擇影像，即可查看色彩、套用卷積濾波或偵測人臉。")
            else:
                render_workbench(image)
    if frequency.open:
        with frequency:
            if compression_lab:
                from .tools.compression_lab import render, select_mode

                if image is None:
                    controls, stage = st.columns([1.05, 3.55], gap="medium")
                    with controls, st.container(border=True, key="preview_card_lab_controls"):
                        st.subheader("壓縮設定")
                        select_mode()
                    with stage, st.container(border=True, key="preview_stage_compression"):
                        st.subheader("重建比較")
                        st.info("請從側欄上傳來源影像，再執行選定的實驗模式。")
                else:
                    render(image)
            elif image is None:
                st.info("請先從側欄上傳來源影像。")
            else:
                render_frequency(image)
    if scramble.open:
        with scramble:
            render_scramble(image)
    if extra_tabs and extra_tabs[0].open:
        from .tools.video_tools import render

        with extra_tabs[0]:
            render(source)
    if extra_tabs and extra_tabs[1].open:
        from .tools.lab_records import render

        with extra_tabs[1]:
            render(source)
