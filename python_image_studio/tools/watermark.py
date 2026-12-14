"""Browser-rendered text watermark with an original-size PNG export."""

from base64 import b64encode
from pathlib import Path

import streamlit as st

from ..core import encode_image

MAX_PIXELS = 4_000_000
ASSETS = Path(__file__).with_name("watermark_canvas")
watermark = st.components.v2.component(
    "studio_watermark",
    html=(ASSETS / "editor.html").read_text(encoding="utf-8"),
    css=(ASSETS / "editor.css").read_text(encoding="utf-8"),
    js=(ASSETS / "editor.js").read_text(encoding="utf-8"),
)


@st.cache_data(max_entries=4)
def _source_png(source_token, _image):
    # Cache by source identity, including the frame number for sequences.
    return b64encode(encode_image(_image.convert("RGBA"))).decode("ascii")


def render(source):
    image = source.image
    if image.width * image.height > MAX_PIXELS:
        st.warning("浮水印可處理最多 400 萬像素。請從「開啟檔案」選擇較小的影像。")
        return
    watermark(
        key=f"studio_watermark_{st.session_state.get('editor_revision', 0)}",
        data={"image": _source_png(source.token, image),
              "filename": Path(source.name).stem + "-watermark.png"},
    )
