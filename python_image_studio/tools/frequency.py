"""Streamlit workflow for 8×8 DCT and IDCT."""

from io import BytesIO

import numpy as np
from PIL import Image
import streamlit as st

from ..core import psnr
from ..dct import MAX_QUANTIZATION_STEP, DCTResult, forward_dct, inverse_dct, quantize_dct
from .quality import render_quality

RESULT_KEY = "frequency.result"
RECONSTRUCTION_KEY = "frequency.idct_result"


def render(image: Image.Image) -> None:
    st.subheader("8 × 8 DCT／IDCT")
    st.caption("來源轉灰階後逐區塊轉換。寬高不足 8 的倍數時延伸邊緣，重建後裁回原尺寸。")
    if st.button("轉灰階並執行 DCT", key="frequency.forward", type="primary"):
        try:
            with st.spinner("正在計算 8 × 8 DCT…"):
                st.session_state[RESULT_KEY] = forward_dct(image)
            st.session_state.pop(RECONSTRUCTION_KEY, None)
        except ValueError as error:
            st.error(str(error))

    result: DCTResult | None = st.session_state.get(RESULT_KEY)
    if result is None:
        st.info("執行 DCT 後可檢視頻譜，並用原始係數進行重建。")
        return

    rows, columns = result.coefficients.shape[:2]
    st.success(f"DCT 完成 · {rows * columns:,} 個 8 × 8 區塊")
    quantization = st.checkbox("啟用有損量化", key="frequency.quantize")
    step = None
    if quantization:
        step = st.slider(
            "量化步長 Q", min_value=1, max_value=MAX_QUANTIZATION_STEP, value=32,
            key="frequency.quantization_step",
            help="步長越大，係數取整越粗。建議用細節多的圖比較 Q = 16、64 和 128。",
        )
        st.caption("每個係數除以 Q、四捨五入，再乘回 Q 供 IDCT 使用。下載的 PNG 是重建圖。")
    else:
        st.caption("完整係數模式會直接重建，可作為誤差比較基準。")

    if st.button("用 DCT 係數執行 IDCT", key="frequency.inverse"):
        with st.spinner("正在重建灰階影像…"):
            working = quantize_dct(result, step) if step is not None else result
            reconstructed = inverse_dct(working)
            metrics = psnr(result.grayscale, reconstructed)
            zero_ratio = None
            if step is not None:
                zero_ratio = 1 - np.count_nonzero(working.coefficients) / working.coefficients.size
            st.session_state[RECONSTRUCTION_KEY] = (step, reconstructed, metrics, zero_ratio)

    reconstruction = st.session_state.get(RECONSTRUCTION_KEY)
    if reconstruction is not None and reconstruction[0] == step:
        _, reconstructed, metrics, zero_ratio = reconstruction
        mode = f"量化步長 Q = {step}" if step is not None else "完整係數"
        render_quality("IDCT 重建", metrics, "以轉換前的灰階原圖與重建圖比較")
        if zero_ratio is not None:
            st.caption(f"量化後為零的係數占 {zero_ratio:.1%}，此比例反映係數的稀疏程度。")
        source, output_view = st.columns(2)
        source.image(result.grayscale, caption="灰階原圖", width="stretch")
        output_view.image(reconstructed, caption=f"IDCT 重建 · {mode}", width="stretch")
        output = BytesIO()
        Image.fromarray(reconstructed).save(output, format="PNG")
        filename = f"idct-q{step}.png" if step is not None else "idct-grayscale.png"
        st.download_button(
            "下載重建灰階 PNG", output.getvalue(), filename, "image/png", on_click="ignore"
        )
    else:
        st.image(result.grayscale, caption="灰階原圖", width="stretch")
        st.caption("以目前設定執行 IDCT 後，會顯示重建圖、PSNR 與 MSE。")

    if st.checkbox("顯示量化前的 DCT 頻譜", key="frequency.show_spectrum"):
        st.image(result.preview, caption="原始 DCT 頻譜 · 對數幅值預覽", width="stretch")
