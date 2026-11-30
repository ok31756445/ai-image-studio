"""Streamlit workflow for scrambling and restoring pixels."""

from io import BytesIO

import numpy as np
from PIL import Image
import streamlit as st

from ..core import psnr
from ..permutation import MAX_ROUNDS, permute_pixels
from .quality import render_quality

RESULT_KEY = "scramble.result"
RESTORED_KEY = "scramble.restored"


def render(image: Image.Image) -> None:
    st.subheader("像素打散／還原")
    st.caption("打散只改變像素位置。若要稍後還原，請保留打散 PNG、k 和輪數。")
    left, right = st.columns(2)
    k = int(left.number_input("矩陣參數 k", min_value=0, max_value=1024, value=1, key="scramble.k"))
    rounds = int(right.number_input("打散輪數 r", min_value=1, max_value=MAX_ROUNDS, value=8, key="scramble.rounds"))
    settings = (k, rounds)
    scrambled = st.session_state.get(RESULT_KEY)
    if scrambled is not None and scrambled[0] != settings:
        scrambled = None
    restored = st.session_state.get(RESTORED_KEY)
    if restored is not None and restored[0] != settings:
        restored = None

    start, reverse = st.columns(2)
    forward_clicked = start.button("打散來源影像", type="primary", width="stretch", key="scramble.forward")
    inverse_label = "還原本次打散結果" if scrambled is not None else "還原已上傳的打散圖"
    inverse_clicked = reverse.button(inverse_label, width="stretch", key="scramble.inverse")
    if forward_clicked or inverse_clicked:
        try:
            with st.spinner("正在調整像素位置…"):
                if inverse_clicked and scrambled is not None:
                    source = scrambled[1]
                else:
                    has_alpha = "A" in image.getbands() or "transparency" in image.info
                    source = np.asarray(image.convert("RGBA" if has_alpha else "RGB"))
                output = permute_pixels(source, k, rounds, inverse=inverse_clicked)
                metrics = None
                if not inverse_clicked or scrambled is not None:
                    metrics = psnr(image, output)
            if inverse_clicked:
                restored = (settings, output, metrics)
                st.session_state[RESTORED_KEY] = restored
            else:
                st.session_state[RESULT_KEY] = (settings, output, metrics)
                st.session_state.pop(RESTORED_KEY, None)
                st.rerun()
        except ValueError as error:
            st.error(str(error))

    if scrambled is not None:
        _, pixels, metrics = scrambled
        render_quality("打散", metrics, "比較原圖與打散圖同一位置的 RGB 像素")
        st.caption("打散會移動像素，因此即使保留像素值，PSNR 仍可能下降、MSE 仍可能上升。")
        _render_image(pixels, "打散完成", f"scrambled-k{k}-r{rounds}.png", "下載打散 PNG")
    if restored is not None:
        _, result, metrics = restored
        if metrics is None:
            st.info("還原 PSNR 與 MSE 無法計算，因為這次上傳的是打散圖，沒有打散前的原圖可供比較。")
        else:
            render_quality("還原", metrics, "比較打散前的原圖與還原圖的 RGB 像素")
        _render_image(result, "還原結果", f"restored-k{k}-r{rounds}.png", "下載還原 PNG")


def _render_image(pixels: np.ndarray, caption: str, filename: str, label: str) -> None:
    image = Image.fromarray(pixels)
    st.image(image, caption=caption, width="stretch")
    output = BytesIO()
    image.save(output, format="PNG")
    st.download_button(label, output.getvalue(), filename, "image/png", on_click="ignore")
