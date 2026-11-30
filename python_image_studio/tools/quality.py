"""Shared quality metrics display for the transform tools."""

from math import isinf

import streamlit as st


def render_quality(label: str, metrics: tuple[float, float], reference: str) -> None:
    score, mse = metrics
    value = "∞ dB" if isinf(score) else f"{score:.2f} dB"
    psnr_column, mse_column = st.columns(2)
    psnr_column.metric(f"{label} PSNR", value, help=reference)
    mse_column.metric(f"{label} MSE", f"{mse:.4g}" if mse else "0.00", help="均方誤差，越小越接近參考影像。")
    st.caption(f"{reference}。MSE 為 0、PSNR 為 ∞ dB 時，代表比較的像素完全相同。")
