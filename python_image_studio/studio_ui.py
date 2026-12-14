"""Shared shell and inspection panels for the Streamlit workspaces."""

from html import escape
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st
from PIL import Image

from .core import histogram
from .tools.file_source import Source

NAV_ICONS = {
    "影像工作台": "tune", "壓縮實驗室": "compress", "像素打散／還原": "shuffle",
    "影像串列": "movie", "比較與紀錄": "difference", "8×8 DCT／IDCT": "grid_view",
}
CHANNEL_COLORS = {"R": "#ff7584", "G": "#58d9ad", "B": "#729eff",
                  "Y": "#f6cf76", "U": "#83baff", "V": "#e592dd", "亮度": "#d6deeb"}


@st.cache_data
def sample_source():
    path = Path(__file__).with_name("alpine-lake.jpg")
    with Image.open(path) as image:
        image.load()
        return Source(image, path.name, path.stat().st_size, ("sample", path.name))


def heading(icon, text):
    st.markdown(f"#### :material/{icon}:　{text}")


def navigation(names, clear_results):
    st.html(Path(__file__).with_name("studio.css"))
    with st.container(key="studio_header", horizontal=True, vertical_alignment="center", gap="small"):
        st.markdown("# :material/camera: AI 光影研究室", width="content")
        active = st.segmented_control(
            "工作區", names, default=names[0], required=True,
            format_func=lambda name: f":material/{NAV_ICONS[name]}: {name}",
            key="studio_nav", label_visibility="collapsed", wrap=True,
        )
        st.button("清除處理結果", icon=":material/restart_alt:", on_click=clear_results,
                  key="studio_clear", help="清除影像處理和壓縮結果")
        picker = st.popover("開啟檔案", icon=":material/folder_open:", type="primary", key="studio_open")
    return active, picker


def metadata_panel(metadata, details):
    with st.container(key="studio_metadata"):
        heading("info", "影像資訊")
        rows = "".join(
            f"<dt>{key}</dt><dd>{escape(metadata[key])}</dd>"
            for key in ("解析度", "像素", "格式", "檔案大小", "色彩維度")
        )
        st.html(f'<dl class="studio-facts">{rows}</dl>')
        if details:
            st.caption(details)


def distribution(image, channel):
    heading("bar_chart", "色彩直方圖")
    channels = ["R", "G", "B"] if channel == "Original" else [channel]
    if channel == "Original" and st.toggle("亮度分布", key="studio_luma"):
        channels = ["亮度"]
    data = {"強度": np.arange(256)}
    for name in channels:
        data[name] = (np.bincount(image[:, :, "RGB".index(name)].ravel(), minlength=256)
                      if name in ("R", "G", "B") else histogram(image, channel))
    frame = pd.DataFrame(data).melt("強度", var_name="通道", value_name="像素數量")
    st.vega_lite_chart(frame, {
        "height": 150,
        "mark": {"type": "area", "line": {"strokeWidth": 1.15}, "fillOpacity": .29},
        "encoding": {
            "x": {"field": "強度", "type": "quantitative", "scale": {"domain": [0, 255]},
                  "axis": {"title": None, "values": [0, 64, 128, 192, 255], "grid": False}},
            "y": {"field": "像素數量", "type": "quantitative", "stack": None,
                  "axis": {"title": None, "tickCount": 4, "format": "~s"}},
            "color": {"field": "通道", "type": "nominal",
                      "scale": {"domain": channels, "range": [CHANNEL_COLORS[c] for c in channels]},
                      "legend": None},
            "tooltip": [{"field": name} for name in ("通道", "強度", "像素數量")],
        },
        "config": {"axis": {"gridColor": "#333945", "labelColor": "#b4bfce", "labelFontSize": 11}},
    }, width="stretch")
    st.caption(f"像素強度 0–255　／　{image.shape[0]*image.shape[1]:,} 像素")
