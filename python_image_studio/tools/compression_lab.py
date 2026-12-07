"""VcDemo-inspired image compression workspace."""

from math import isfinite

import numpy as np
import pandas as pd
from PIL import Image
import streamlit as st

from ..compression import difference_heatmap, jpeg_roundtrip
from ..core import psnr
from ..darkroom import download, show_metrics
from ..dct import MAX_QUANTIZATION_STEP, forward_dct, inverse_dct, quantize_dct
from ..dpcm import MAX_DPCM_BITS, MIN_DPCM_BITS, PREDICTORS, dpcm_roundtrip, simulate_dpcm_channel
from ..workbench import _render_compare
from .codec_options import ADDITIONAL_MODES, JP2, SPIHT, parameters, reconstruct
from .lab_records import record_button, stack_button

DPCM_MODE = "DPCM 預測壓縮"
DCT_MODES = ("DCT 完整係數", "DCT 有損量化")
MODES = (*DCT_MODES, "JPEG 壓縮", DPCM_MODE, *ADDITIONAL_MODES)
SWEEP_QUALITIES = (10, 25, 45, 65, 80, 95)


def _run_experiment(image, mode, parameter):
    if mode in ADDITIONAL_MODES:
        source, reconstruction, payload, details = reconstruct(image, mode, parameter)
        return source, reconstruction, psnr(source, reconstruction), payload, None, details
    if mode == "JPEG 壓縮":
        payload, reconstruction, measures = jpeg_roundtrip(image, parameter)
        return image.convert("RGB"), reconstruction, measures, payload, None
    if mode == DPCM_MODE:
        predictor, bits, channel = parameter
        if channel is None:
            reference, reconstruction = dpcm_roundtrip(image, predictor, bits)
            return Image.fromarray(reference), Image.fromarray(reconstruction), psnr(reference, reconstruction), None, None
        error_rate, seed = channel
        reference, clean, noisy, flipped = simulate_dpcm_channel(image, predictor, bits, error_rate, seed)
        report = (Image.fromarray(clean), flipped, psnr(reference, clean))
        return Image.fromarray(reference), Image.fromarray(noisy), psnr(reference, noisy), None, None, report
    dct = forward_dct(image)
    transform = dct if parameter is None else quantize_dct(dct, parameter)
    reconstruction = inverse_dct(transform)
    zeros = None if parameter is None else 1 - np.count_nonzero(transform.coefficients) / transform.coefficients.size
    return Image.fromarray(dct.grayscale), Image.fromarray(reconstruction), psnr(dct.grayscale, reconstruction), None, zeros


def _render_comparison(source, result, *, spectrum=False, clean=None):
    views = ["拖曳對照", "差異熱圖"]
    if spectrum:
        views.append("DCT 頻譜")
    if clean is not None:
        views.append("通道錯誤熱圖")
    mode = st.radio("檢視方式", views, horizontal=True, key="lab_comparison")
    if mode == "DCT 頻譜":
        with st.spinner("正在繪製量化前的頻譜…"):
            frequencies = forward_dct(source)
            rows, cols = frequencies.coefficients.shape[:2]
            st.image(frequencies.preview, caption="量化前的 DCT 頻譜（對數幅值）", width="stretch")
        st.caption(f"{rows * cols:,} 個區塊 · 補齊後 {cols * 8} × {rows * 8} px")
        return
    if mode in ("差異熱圖", "通道錯誤熱圖"):
        reference = clean if mode == "通道錯誤熱圖" else source
        heatmap = difference_heatmap(reference, result)
        heatmap.thumbnail((1200, 1200))
        st.image(heatmap, width="stretch")
        st.caption("深色 = 0；亮黃色 = 平均絕對差 ≥ 32（像素值 0–255）。")
        if mode == "通道錯誤熱圖":
            st.caption("比較相同模型和位元數下，有／無通道錯誤的兩張重建圖。")
    else:
        previews = (source.copy(), result.copy())
        for preview in previews:
            preview.thumbnail((1200, 1200))
        _render_compare(*(np.asarray(preview.convert("RGB")) for preview in previews), labels=("參考影像", "重建影像"))
        st.caption("預覽會縮放以便比較；PSNR 與 MSE 使用原尺寸像素。")


def _render_curve(image):
    with st.expander("檔案大小與畫質比較"):
        if st.button("測試 6 組 JPEG 品質", width="stretch"):
            try:
                with st.spinner("正在編碼與比較 6 組品質…"):
                    samples = []
                    for quality in SWEEP_QUALITIES:
                        payload, _, (score, mse) = jpeg_roundtrip(image, quality)
                        samples.append((quality, len(payload), score, mse))
                    st.session_state.lab_curve = samples
            except (ValueError, OSError) as error:
                st.error(str(error))
        samples = st.session_state.get("lab_curve")
        if not samples:
            st.caption("以相同來源影像比較 JPEG 品質 10、25、45、65、80、95。")
            return
        points = pd.DataFrame(
            [(size / 1024, score) for _, size, score, _ in samples if isfinite(score)],
            columns=["檔案大小 (KiB)", "PSNR (dB)"],
        ).sort_values("檔案大小 (KiB)")
        if not points.empty:
            st.line_chart(points, x="檔案大小 (KiB)", y="PSNR (dB)", height=240)
        st.dataframe(
            [
                {"JPEG 品質": quality, "大小 (bytes)": size, "PSNR": f"{score:.2f} dB" if isfinite(score) else "∞ dB", "MSE": f"{mse:.4g}"}
                for quality, size, score, mse in samples
            ],
            hide_index=True, width="stretch",
        )
        if len(points) != len(samples):
            st.caption("完全一致的結果列在表格中，∞ dB 無法繪在有限座標軸上。")


def select_mode():
    return st.selectbox("實驗模式", MODES, index=2, key="lab_mode")


def render(image):
    controls, stage, analysis = st.columns([1.05, 2.4, 1.15], gap="medium")
    with controls, st.container(border=True, key="preview_card_lab_controls"):
        st.subheader("壓縮設定")
        mode = select_mode()
        if mode == SPIHT:
            from . import spiht_lab

            state = spiht_lab.prepare(image)
            with stage, st.container(border=True, key="preview_stage_compression"):
                st.subheader("SPIHT 漸進解碼")
                spiht_lab.show_stage(state, _render_comparison)
            with analysis, st.container(border=True, key="preview_card_lab_metrics"):
                st.subheader("位元率與品質")
                spiht_lab.show_analysis(state)
            return
        parameter = None
        if mode in ADDITIONAL_MODES:
            parameter = parameters(mode)
        elif mode == "JPEG 壓縮":
            parameter = st.slider("JPEG 品質", 1, 95, 65)
            st.caption("編碼並解碼實際 JPEG，使用 RGB 影像作為比較基準。")
        elif mode == "DCT 有損量化":
            parameter = st.slider("量化步長 Q", 1, MAX_QUANTIZATION_STEP, 32)
            st.caption("灰階 8×8 DCT。步長較大時，較多係數可能取整為零。")
        elif mode == DPCM_MODE:
            predictor = st.selectbox("預測模型", list(PREDICTORS), format_func=PREDICTORS.__getitem__, key="dpcm_predictor")
            bits = st.slider("每像素差值位元數", MIN_DPCM_BITS, MAX_DPCM_BITS, 4, key="dpcm_bits")
            channel = None
            with st.expander("通道錯誤"):
                if st.checkbox("模擬位元翻轉", key="dpcm_channel_enabled"):
                    percentage = st.select_slider(
                        "每位元錯誤機率", options=[0.01, 0.05, 0.1, 0.5, 1.0, 2.0, 5.0],
                        value=0.5, format_func=lambda value: f"{value:g}%", key="dpcm_ber",
                    )
                    seed = st.number_input("隨機種子", 0, 999999, value=1, key="dpcm_channel_seed")
                    channel = (percentage / 100, int(seed))
                    st.caption("相同的參數和種子會重現同一次模擬。")
            parameter = (predictor, bits, channel)
            st.caption("用已重建的鄰近像素預測亮度，量化差值後，加回預測值重建。支援最多 100 萬像素。")
            with st.expander("量化階數與基準"):
                st.write(f"{bits} 位元提供 {(1 << bits) - 1} 個有效量化階（含零），保留一個未使用的編碼。")
                st.caption("9 位元可表示 −255 到 255 的所有整數差值，可作無量化誤差的基準。")
        else:
            st.caption("灰階 8×8 DCT，保留全部係數供 IDCT 重建。")
        settings = (mode, parameter)
        if st.button("執行重建", type="primary", width="stretch", key="lab_run"):
            try:
                with st.spinner("正在處理影像…"):
                    st.session_state.lab_result = (settings, _run_experiment(image, *settings))
            except (ValueError, OSError) as error:
                st.error(str(error))

    saved = st.session_state.get("lab_result")
    result = saved[1] if saved is not None and saved[0] == settings else None
    extra = result[5] if result is not None and len(result) > 5 else None
    channel_report = extra if mode == DPCM_MODE else None
    with stage, st.container(border=True, key="preview_stage_compression"):
        st.subheader("重建比較")
        if result is None:
            st.image(image, caption="來源影像", width="stretch")
            st.info("以目前設定執行重建後，即可查看前後對照。")
        else:
            clean = channel_report[0] if channel_report is not None else None
            _render_comparison(result[0], result[1], spectrum=mode in DCT_MODES, clean=clean)
        if mode == "JPEG 壓縮":
            _render_curve(image)

    with analysis, st.container(border=True, key="preview_card_lab_metrics"):
        st.subheader("畫質與大小")
        if result is None:
            st.caption("等待目前設定的重建結果。")
            return
        reference, reconstructed, measures, payload, zeros = result[:5]
        show_metrics(measures, zero_ratio=zeros)
        stack_button(reconstructed, f"{mode} 重建", "stack_compression")
        if payload is not None:
            record_button(mode, parameter, len(payload) * 8, reference.width * reference.height, measures, "實際檔案")
        if payload is not None:
            file_type = "JPEG 2000" if mode == JP2 else "JPEG"
            st.metric(f"{file_type} 檔案大小", f"{len(payload) / 1024:.2f} KiB")
            st.metric("壓縮率", f"{reference.width * reference.height * 3 / len(payload):.2f}:1")
            st.caption("比較基準為未壓縮 RGB 的 3 bytes／像素。")
            filename, mime = ("compression.jp2", "image/jp2") if mode == JP2 else (f"compression-q{parameter}.jpg", "image/jpeg")
            st.download_button(f"下載 {file_type}", payload, filename, mime, width="stretch", on_click="ignore")
        elif mode in ADDITIONAL_MODES:
            for label, value in extra.items():
                st.metric(label, value)
            download(reconstructed, "下載重建 PNG", "reconstructed.png")
        elif mode == DPCM_MODE:
            st.metric("名目位元率", f"{parameter[1]} bit／像素")
            st.caption("使用灰階原圖比較。位元率按固定長度差值代碼估算，下載為重建 PNG。")
            if channel_report is not None:
                _, flips, (clean_psnr, clean_mse) = channel_report
                total_bits = reference.width * reference.height * parameter[1]
                st.metric("實際翻轉位元", f"{flips:,} / {total_bits:,}")
                st.caption(f"實測位元錯誤率 {flips / total_bits:.3%}")
                st.markdown("**無通道錯誤基準**")
                show_metrics((clean_psnr, clean_mse))
            download(reconstructed, "下載重建 PNG", "dpcm-reconstructed.png")
        else:
            st.caption("DCT 模式的比較基準為灰階原圖。")
            download(reconstructed, "下載重建 PNG", "dct-reconstructed.png")
