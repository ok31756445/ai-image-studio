"""Streamlit workflow for 8×8 DCT and IDCT."""

from io import BytesIO

from PIL import Image
import streamlit as st

from ..dct import DCTResult, forward_dct, inverse_dct

RESULT_KEY = "frequency.result"
RECONSTRUCTION_KEY = "frequency.reconstructed"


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
    if st.button("用 DCT 係數執行 IDCT", key="frequency.inverse"):
        with st.spinner("正在重建灰階影像…"):
            st.session_state[RECONSTRUCTION_KEY] = inverse_dct(result)

    gray, spectrum = st.columns(2)
    gray.image(result.grayscale, caption="灰階來源", width="stretch")
    spectrum.image(result.preview, caption="DCT 頻譜 · 對數幅值預覽", width="stretch")
    reconstructed = st.session_state.get(RECONSTRUCTION_KEY)
    if reconstructed is not None:
        st.image(reconstructed, caption="IDCT 重建 · 原始尺寸", width="stretch")
        output = BytesIO()
        Image.fromarray(reconstructed).save(output, format="PNG")
        st.download_button(
            "下載重建灰階 PNG", output.getvalue(), "idct-grayscale.png", "image/png", on_click="ignore"
        )
