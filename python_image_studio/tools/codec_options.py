"""Controls and dispatch for the additional VcDemo-inspired modes."""

import streamlit as st

from ..lab_spatial import fractal, jpeg2000, pcm, subsample, vector_quantize
from ..lab_wavelet import embedded_wavelet, subband

SS = "SS 影像次取樣"
PCM = "PCM 灰階量化"
VQ = "VQ 向量量化"
FRAC = "FRAC 碎形編碼"
SBC = "SBC 小波子頻帶"
EZW = "EZW 小波零樹"
SPIHT = "SPIHT 階層集合分割"
JP2 = "JPG2 · JPEG 2000"
ADDITIONAL_MODES = (SS, PCM, VQ, FRAC, SBC, EZW, SPIHT, JP2)


def parameters(mode):
    if mode == SS:
        st.caption("對灰階影像降採樣，再放大到原尺寸比較。")
        return (st.select_slider("取樣倍率", [2, 3, 4, 8], value=2),
                st.checkbox("先做區域平均再取樣", value=True))
    if mode == PCM:
        st.caption("直接量化每個灰階像素。8 位元可精確保留原灰階。")
        return (st.slider("每像素位元數", 1, 8, 4),)
    if mode == VQ:
        st.caption("用來源影像訓練 4×4 區塊碼本，以最近的碼本向量重建。")
        return (st.select_slider("碼本大小", [4, 8, 16, 32, 64], value=16),)
    if mode == FRAC:
        st.caption("比對縮小後的影像區塊，再從均勻畫布反覆套用區塊映射。上限約 26 萬像素。")
        return (st.select_slider("區塊邊長", [4, 8, 16], value=8),
                st.slider("解碼迭代次數", 1, 20, 10))
    if mode == SBC:
        st.caption("用三層 Haar 分解出低頻與細節子頻帶，調整細節係數的量化步長。")
        return (st.slider("細節量化步長", 1, 128, 16),)
    if mode in (EZW, SPIHT):
        st.caption("由粗到細解碼三層 Haar 係數。上限約 26 萬像素，位元預算以來源像素數換算。")
        return (st.slider("位元預算（bit／像素）", 0.25, 8.0, 1.0, 0.25),)
    st.caption("1:1 使用可逆編碼；更高的目標壓縮比使用有損模式。")
    return (st.select_slider("目標壓縮比", [1, 2, 4, 8, 16, 32, 64], value=8,
                             format_func=lambda ratio: f"{ratio}:1"),)


def reconstruct(image, mode, params):
    if mode == JP2:
        source, restored, payload = jpeg2000(image, *params)
        return source, restored, payload, {}
    if mode in (EZW, SPIHT):
        method = "EZW" if mode == EZW else "SPIHT"
        source, restored, details = embedded_wavelet(image, method, *params)
    else:
        codec = {SS: subsample, PCM: pcm, VQ: vector_quantize, FRAC: fractal, SBC: subband}[mode]
        source, restored, details = codec(image, *params)
    return source, restored, None, details
