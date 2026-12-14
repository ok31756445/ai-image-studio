"""Streamlit workspace for retouching and extracting foregrounds."""

from base64 import b64encode
from pathlib import Path

import streamlit as st

from ..core import encode_image
from ..media import _opencv
from ..retouch import MAX_PIXELS, process

ASSETS = Path(__file__).with_name("retouch_canvas")
canvas = st.components.v2.component(
    "retouch_canvas",
    html=(ASSETS / "canvas.html").read_text(encoding="utf-8"),
    css=(ASSETS / "canvas.css").read_text(encoding="utf-8"),
    js=(ASSETS / "canvas.js").read_text(encoding="utf-8"),
)


@st.cache_data(max_entries=8)
def _preview(source_token, _image):
    # Source tokens include the content and, for sequences, the frame number.
    image = _image.convert("RGBA")
    image.thumbnail((960, 720))
    return b64encode(encode_image(image)).decode("ascii")


def render(source):
    image = source.image
    if min(image.size) < 8 or image.width * image.height > MAX_PIXELS:
        st.warning("修補與去背支援最多 400 萬像素，寬與高至少各 8 px。請從「開啟檔案」選擇符合尺寸的影像。")
        return
    editor, output = st.columns([3, 2], gap="medium")
    with editor, st.container(border=True):
        st.subheader("選取區域")
        result = canvas(
            key=f"retouch_canvas_{st.session_state.get('retouch_revision', 0)}",
            data={"image": _preview(source.token, image), "width": image.width, "height": image.height},
            on_apply_change=lambda: None,
        )
        if result.apply is not None:
            st.session_state.pop("retouch_result", None)
            try:
                with st.spinner("正在處理影像…"):
                    cv = _opencv()
                    try:
                        processed, mask = process(image, result.apply)
                    except cv.error as error:
                        raise ValueError("無法分割或修補此範圍，請調整選取範圍再試。") from error
                st.session_state.retouch_result = processed, mask, result.apply["mode"]
            except ValueError as error:
                st.error(str(error))

    with output, st.container(border=True, key="retouch_output"):
        st.subheader("處理結果")
        saved = st.session_state.get("retouch_result")
        if saved is None:
            st.info("在左側塗抹或框選後，按「執行修補」或「分割並去背」預覽。")
            return
        processed, mask, mode = saved
        show_mask = st.toggle("檢視遮罩", key="retouch_show_mask")
        st.image(mask if show_mask else processed, width="stretch")
        if mode == "cut":
            st.caption("遮罩中的白色為前景。去背 PNG 保留透明背景。")
        else:
            st.caption("遮罩中的白色為修補區域。")
        st.download_button(
            "下載透明 PNG" if mode == "cut" else "下載修補 PNG",
            encode_image(processed), "cutout.png" if mode == "cut" else "repaired.png",
            "image/png", type="primary", on_click="ignore", width="stretch",
        )
        st.download_button("下載遮罩 PNG", encode_image(mask), "mask.png",
                           "image/png", on_click="ignore", width="stretch")
