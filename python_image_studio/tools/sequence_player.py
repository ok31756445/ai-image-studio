"""Browser playback for an uploaded image sequence."""

from base64 import b64encode
import json

from PIL import Image
import streamlit as st

from ..core import encode_image
from .file_source import Source

MAX_PLAYBACK_FRAMES = 120
PLAYBACK_SIZE = (640, 480)

PLAYER = """
<style>
  * { box-sizing:border-box }
  body { margin:0; color:#dee2ef; font:14px system-ui,sans-serif }
  img { display:block; width:100%; height:clamp(185px,44vw,420px); object-fit:contain;
    background:#090e17; border:1px solid #2c303a; border-radius:10px }
  section { display:flex; align-items:center; flex-wrap:wrap; gap:8px; margin-top:12px }
  label { display:inline-flex; align-items:center; gap:6px }
  button, input[type=number] { min-height:44px; background:#202734; color:inherit;
    border:1px solid #3c475a; border-radius:8px; padding:0 12px }
  button:focus-visible, input:focus-visible { outline:2px solid #64e1cc; outline-offset:2px }
  button:disabled { opacity:.5 }
  button[id=play] { background:#64e1cc; color:#14110c; font-weight:700; border-color:#64e1cc }
  input[type=number] { width:68px }
  input[type=range] { width:100%; accent-color:#64e1cc; min-height:32px }
  output { margin-left:auto; font-variant-numeric:tabular-nums }
</style>
<img id="frame" alt="影像序列播放畫面">
<section aria-label="播放控制">
  <button type="button" id="back">上一格</button>
  <button type="button" id="play">播放</button>
  <button type="button" id="next">下一格</button>
  <label>每秒影格 <input id="fps" type="number" min="1" max="30" value="__FPS__"></label>
  <label><input id="loop" type="checkbox"> 循環</label>
  <output id="position" aria-live="off"></output>
</section>
<input id="timeline" aria-label="跳到播放影格" type="range" min="0" value="0">
<script>
const frames = __FRAMES__;
const start = __START__;
const get = id => document.getElementById(id);
let index = 0;
let timer = null;
const last = frames.length - 1;
get("timeline").max = last;
const show = () => {
  get("frame").src = "data:image/jpeg;base64," + frames[index];
  get("position").textContent = "第 " + (start + index) + " / " + (start + last) + " 格";
  get("timeline").value = index;
  get("back").disabled = index === 0;
  get("next").disabled = index === last;
};
const pause = () => {
  clearInterval(timer);
  timer = null;
  get("play").textContent = "播放";
};
const play = () => {
  if (index === last) { index = 0; show(); }
  get("play").textContent = "暫停";
  const fps = Math.min(30, Math.max(1, Number(get("fps").value) || 25));
  timer = setInterval(() => {
    if (index < last) { index++; show(); }
    else if (get("loop").checked) { index = 0; show(); }
    else pause();
  }, 1000 / fps);
};
get("play").disabled = last === 0;
get("play").onclick = () => timer === null ? play() : pause();
get("back").onclick = () => { pause(); index--; show(); };
get("next").onclick = () => { pause(); index++; show(); };
get("timeline").oninput = event => { pause(); index = Number(event.target.value); show(); };
get("fps").onchange = () => { if (timer !== null) { pause(); play(); } };
show();
</script>
"""


def _encode_clip(sequence, first, length):
    return [player_frame(sequence.read(number)) for number in range(first, first + length)]


def player_frame(image):
    preview = image.convert("RGB")
    preview.thumbnail(PLAYBACK_SIZE, Image.Resampling.LANCZOS)
    return b64encode(encode_image(preview, image_format="JPEG", quality=72)).decode("ascii")


def show_player(frames, start=1, fps=25):
    # Only server-generated JPEG base64 strings and integers enter the template.
    html = PLAYER.replace("__FRAMES__", json.dumps(frames)).replace("__START__", str(start)).replace("__FPS__", str(fps))
    st.iframe(html, alt="可播放、逐格切換的影像預覽")


def render(source: Source | None):
    with st.container(border=True, key="preview_stage_sequence"):
        st.subheader("VPLY 影像串列")
        if source is None or source.sequence is None:
            st.info("從「開啟檔案 → 開啟影像序列」載入多張圖片，或載入原始 .y／.yuv 檔。")
            return
        sequence = source.sequence
        st.caption(f"總共 {sequence.count:,} 格。目前選取的第 {sequence.current} 格用於影像工作台、壓縮與打散。")
        with st.form("sequence_player_range"):
            first_col, length_col = st.columns(2)
            first = first_col.number_input("起始影格", 1, sequence.count, value=1)
            length = length_col.number_input("預覽格數上限", 1, min(MAX_PLAYBACK_FRAMES, sequence.count),
                                             value=min(MAX_PLAYBACK_FRAMES, sequence.count))
            submitted = st.form_submit_button("載入播放片段", type="primary", width="stretch")
        if submitted:
            st.session_state.pop("sequence_clip", None)
            try:
                with st.spinner("正在準備播放片段…"):
                    frames = _encode_clip(sequence, first, min(length, sequence.count - first + 1))
                    st.session_state.sequence_clip = (sequence.key, first, frames)
            except (ValueError, OSError, Image.DecompressionBombError) as error:
                st.error(f"無法載入播放片段：{error}")
        clip = st.session_state.get("sequence_clip")
        if clip is None or clip[0] != sequence.key:
            st.image(source.image, caption=f"目前影格 {sequence.current}", width="stretch")
            return
        _, start, frames = clip
        show_player(frames, start)
        st.caption("播放控制只影響這個預覽。要處理某一格，請在「開啟檔案」中選擇該格。")
