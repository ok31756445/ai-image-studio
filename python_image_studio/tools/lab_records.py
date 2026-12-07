"""Session-local comparison stack and manually collected rate/distortion points."""

from math import isfinite

import numpy as np
import pandas as pd
from PIL import Image
import streamlit as st

from ..compression import difference_heatmap
from ..core import encode_image, psnr

MAX_STACK = 6
MAX_STACK_PIXELS = 2_000_000


def stack_button(image, name, key):
    if st.button("加入影像堆疊", key=key, width="stretch"):
        stack = st.session_state.get("comparison_stack", [])
        if image.width * image.height > MAX_STACK_PIXELS:
            st.warning("堆疊單張上限為 200 萬像素。")
        elif len(stack) >= MAX_STACK:
            st.warning("堆疊已有 6 張影像，請先移除一張。")
        else:
            st.session_state.comparison_stack = [*stack, (name, image.copy())]
            st.success(f"已加入：{name}")


def record_button(mode, params, bits, pixels, measures, basis):
    if not st.button("記錄 R(D) 點", key="record_lab_rd", width="stretch"):
        return
    token = st.session_state.get("source_token")
    points = st.session_state.get("rd_points", {})
    group = points.get(token, [])
    score, mse = measures
    point = (mode, str(params), bits, bits / pixels, score, mse, basis)
    if point in group:
        st.caption("這組結果已記錄。")
        return
    if sum(map(len, points.values())) >= 80:
        st.warning("已記錄 80 筆，請在「比較與紀錄」清除不需要的點。")
        return
    st.session_state.rd_points = {**points, token: [*group, point]}
    st.success("已記錄到「比較與紀錄」。")


def _signed_difference(left, right):
    a = np.asarray(left.convert("L"), dtype=np.int16)
    b = np.asarray(right.convert("L"), dtype=np.int16)
    signed = a - b
    return Image.fromarray(np.clip(signed + 128, 0, 255).astype(np.uint8)), psnr(a, b)


def _render_stack(source):
    st.subheader("影像堆疊與相減")
    if source is not None:
        stack_button(source.image, source.name, "stack_current")
    stack = st.session_state.get("comparison_stack", [])
    if not stack:
        st.info("加入目前來源，或從壓縮實驗室加入重建結果。")
        return
    labels = [f"{i + 1}. {entry[0]} · {entry[1].width}×{entry[1].height}" for i, entry in enumerate(stack)]
    items = list(range(len(stack)))
    selected = st.selectbox("堆疊影像", items, format_func=labels.__getitem__)
    if st.button("從堆疊移除選取影像"):
        st.session_state.comparison_stack = [item for i, item in enumerate(stack) if i != selected]
        st.rerun()
    if len(stack) < 2:
        st.image(stack[selected][1], caption=labels[selected], width="stretch")
        st.caption("再加入一張同尺寸影像即可相減。")
        return
    first, second = st.columns(2)
    a = first.selectbox("影像 A", items, format_func=labels.__getitem__, index=0)
    b = second.selectbox("影像 B", items, format_func=labels.__getitem__, index=1)
    left, right = stack[a][1], stack[b][1]
    first.image(left, caption="A", width="stretch")
    second.image(right, caption="B", width="stretch")
    if left.size != right.size:
        st.warning("請選擇相同寬高的兩張影像。")
        return
    view = st.radio("差異顯示", ["有號灰階差 A − B", "灰階絕對差熱圖"], horizontal=True)
    delta, (score, mse) = _signed_difference(left, right)
    if view == "灰階絕對差熱圖":
        delta = difference_heatmap(left.convert("L"), right.convert("L"))
    else:
        st.caption("灰階 128 代表相同，較亮代表 A 較亮，較暗代表 B 較亮。")
    st.image(delta, width="stretch")
    first_metric, second_metric = st.columns(2)
    first_metric.metric("PSNR", f"{score:.2f} dB" if isfinite(score) else "∞ dB")
    second_metric.metric("MSE", f"{mse:.4g}")
    st.download_button("下載差異圖 PNG", encode_image(delta), "image-difference.png", "image/png", on_click="ignore")


def _render_rd():
    st.subheader("碼率與失真 R(D)")
    token = st.session_state.get("source_token")
    points = st.session_state.get("rd_points", {})
    data = points.get(token, [])
    if not data:
        st.info("在壓縮實驗室執行有位元數的模式，再按「記錄 R(D) 點」。此處僅顯示目前來源的紀錄。")
        return
    columns = ["模式", "參數", "位元數", "bpp", "PSNR", "MSE", "位元數基準"]
    table = pd.DataFrame(data, columns=columns).sort_values(["模式", "bpp"])
    metric = st.radio("縱軸", ["PSNR", "MSE"], horizontal=True, key="rd_axis")
    chart = table.loc[np.isfinite(table[metric]), ["模式", "bpp", metric]]
    if not chart.empty:
        st.scatter_chart(chart, x="bpp", y=metric, color="模式", height=300)
    display = table.copy()
    display["PSNR"] = display["PSNR"].map(lambda score: f"{score:.2f}" if isfinite(score) else "∞")
    st.dataframe(display, hide_index=True, width="stretch")
    st.caption("檔案位元數包含容器；教學位元流只計實際編碼或讀取的位元。兩種基準在表中分開標示。")
    st.download_button("下載紀錄 CSV", table.to_csv(index=False).encode("utf-8-sig"), "rate-distortion.csv",
                       "text/csv", on_click="ignore")
    if st.button("清除目前來源的 R(D) 點"):
        st.session_state.rd_points = {key: value for key, value in points.items() if key != token}
        st.rerun()


def render(source):
    stack, rd = st.tabs(["影像堆疊", "R(D) 紀錄"])
    with stack:
        _render_stack(source)
    with rd:
        _render_rd()
