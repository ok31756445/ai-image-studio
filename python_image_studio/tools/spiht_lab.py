"""Interactive SPIHT encoder and independent prefix decoder."""

from math import isfinite, log10

import numpy as np
from PIL import Image, ImageFilter
import streamlit as st

from ..core import encode_image, psnr
from ..lab_wavelet import spiht_decode, spiht_encode, subband_previews
from .lab_records import record_button, stack_button


def prepare(image):
    maximum = min(7, min(image.size).bit_length() - 1)
    if maximum < 1:
        st.error("SPIHT 至少需要 2×2 的影像。")
        return None
    levels = st.number_input("Haar 小波分解層數", 1, maximum, value=min(3, maximum), key="spiht_levels")
    target = st.slider("目標編碼位元率（bpp）", 0.05, 8.0, 0.75, 0.05, key="spiht_target")
    settings = (st.session_state.get("source_token"), levels, target)
    if st.button("編碼 SPIHT 位元流", type="primary", width="stretch"):
        try:
            with st.spinner("正在分解小波並編碼…"):
                st.session_state.spiht_stream = (settings, spiht_encode(image, target, levels))
            st.session_state.pop("spiht_result", None)
        except ValueError as error:
            st.error(str(error))
    saved = st.session_state.get("spiht_stream")
    if saved is None or saved[0] != settings:
        return None

    gray, original, stream = saved[1]
    decode_percent = st.slider("解碼比例（%）", 1, 100, 100, key="spiht_decode_percent")
    budget = stream.bits * decode_percent // 100
    st.caption(f"約 {budget / gray.size:.3f} bpp。解碼只讀取已生成位元流的前綴。")
    smoothing = st.slider("解碼後平滑半徑（px）", 0.0, 2.0, 0.0, 0.25, key="spiht_smooth")
    decode_settings = (settings, decode_percent, smoothing)
    if st.button("解碼指定位元流", width="stretch"):
        with st.spinner("正在重建 SPIHT 影像…"):
            reconstructed, coefficients, bits = spiht_decode(gray, stream, budget)
            if smoothing:
                reconstructed = reconstructed.filter(ImageFilter.GaussianBlur(radius=smoothing))
            encoded_view, decoded_view = subband_previews(original, coefficients, levels)
            measures = psnr(gray, np.asarray(reconstructed))
            st.session_state.spiht_result = (decode_settings, reconstructed, bits, measures, encoded_view, decoded_view)
    result = st.session_state.get("spiht_result")
    if result is not None and result[0] != decode_settings:
        result = None
    return gray, stream, target, smoothing, result


def show_stage(state, compare):
    if state is None or state[4] is None:
        st.info("先編碼，再調整解碼比例或平滑，按「解碼指定位元流」。")
        return
    gray, _, _, _, result = state
    _, reconstructed, _, _, original_subbands, decoded_subbands = result
    view = st.radio("SPIHT 檢視", ["原圖與重建", "原始／解碼子頻帶"], horizontal=True)
    if view == "原圖與重建":
        compare(Image.fromarray(gray), reconstructed)
    else:
        left, right = st.columns(2)
        left.image(original_subbands, caption="原始小波子頻帶", width="stretch")
        right.image(decoded_subbands, caption="解碼後小波子頻帶", width="stretch")
        st.caption("兩張圖使用相同的帶符號對數色階。中灰為零，亮於中灰為正值，暗於中灰為負值。")


def show_analysis(state):
    if state is None:
        st.info("等待編碼結果。")
        return
    gray, stream, target, smoothing, result = state
    st.metric("目標位元預算", f"{int(gray.size * target):,} bits")
    st.metric("已編碼位元", f"{stream.bits:,} bits")
    st.caption(f"已編碼 {stream.bits / gray.size:.3f} bpp · {stream.levels} 層 Haar")
    if result is None:
        return
    settings, reconstructed, decoded_bits, (score, mse), _, _ = result
    st.metric("實際解碼位元率", f"{decoded_bits / gray.size:.3f} bpp")
    st.caption(f"已讀取 {decoded_bits:,} bits，平滑半徑 {smoothing:g} px。")
    st.metric("PSNR", f"{score:.2f} dB" if isfinite(score) else "∞ dB")
    st.metric("MSE", f"{mse:.4g}")
    variance = float(np.var(gray, dtype=np.float64))
    if variance > 0:
        st.metric("SNR", f"{10 * log10(variance / mse):.2f} dB" if mse else "∞ dB",
                  help="10 log₁₀（灰階原圖的變異數 ÷ MSE）")
    else:
        st.caption("原圖亮度為常數，SNR 不顯示。")
    record_button("SPIHT", settings[1:], decoded_bits, gray.size, (score, mse), "實際讀取的前綴位元")
    stack_button(reconstructed, "SPIHT 重建", "stack_spiht")
    st.download_button("下載重建 PNG", encode_image(reconstructed), "spiht-reconstructed.png", "image/png",
                       width="stretch", on_click="ignore")
