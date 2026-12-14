export default function ({ parentElement, data }) {
  const get = id => parentElement.querySelector("#" + id);
  const canvas = parentElement.querySelector("canvas");
  const text = get("text");
  const size = get("size");
  const opacity = get("opacity");
  const download = get("download");
  const status = get("status");
  const events = new AbortController();
  const image = new Image();
  let pendingFrame = 0;

  function paint(target) {
    const ctx = target.getContext("2d");
    const { width, height } = target;
    ctx.clearRect(0, 0, width, height);
    ctx.drawImage(image, 0, 0, width, height);
    const value = text.value.trim();
    if (!value) return;

    const edge = Math.min(width, height);
    const margin = edge * .05;
    const family = 'sans-serif';
    const sizePx = edge * Number(size.value) / 100;
    ctx.save();
    ctx.font = `600 ${sizePx}px ${family}`;
    const measure = ctx.measureText(value);
    const fit = Math.min(1, (width - margin * 2) / Math.max(1, measure.width));
    ctx.font = `600 ${sizePx * fit}px ${family}`;
    ctx.globalAlpha = Number(opacity.value) / 100;
    ctx.fillStyle = get("color").value;
    const position = get("position").value;
    const center = position === "center";
    const right = position.endsWith("right");
    const top = position.startsWith("top");
    ctx.textAlign = center ? "center" : right ? "right" : "left";
    ctx.textBaseline = center ? "middle" : top ? "top" : "bottom";
    const x = center ? width / 2 : right ? width - margin : margin;
    const y = center ? height / 2 : top ? margin : height - margin;
    ctx.fillText(value, x, y);
    ctx.restore();
  }

  function preview() {
    cancelAnimationFrame(pendingFrame);
    pendingFrame = requestAnimationFrame(() => {
      get("size-value").value = size.value + "%";
      get("opacity-value").value = opacity.value + "%";
      const loaded = image.naturalWidth > 0;
      download.disabled = !loaded || !text.value.trim();
      if (!loaded) return;
      paint(canvas);
      const dimensions = `${image.naturalWidth} × ${image.naturalHeight} px`;
      status.textContent = text.value.trim() ? dimensions : dimensions + " · 輸入文字後即可下載";
    });
  }

  for (const id of ["text", "size", "opacity", "position", "color"]) {
    get(id).addEventListener("input", preview, { signal: events.signal });
  }
  download.addEventListener("click", () => {
    const output = document.createElement("canvas");
    output.width = image.naturalWidth;
    output.height = image.naturalHeight;
    paint(output);
    output.toBlob(blob => {
      if (events.signal.aborted) return;
      if (!blob) {
        status.textContent = "無法產生 PNG，請重新嘗試。";
        return;
      }
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = data.filename;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }, "image/png");
  }, { signal: events.signal });
  image.onload = () => {
    const scale = Math.min(1, 1100 / image.naturalWidth, 720 / image.naturalHeight);
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    preview();
  };
  image.onerror = () => { status.textContent = "無法載入影像，請從「開啟檔案」重新選取。"; };
  image.src = "data:image/png;base64," + data.image;
  preview();
  return () => {
    events.abort();
    cancelAnimationFrame(pendingFrame);
    image.onload = image.onerror = null;
  };
}
