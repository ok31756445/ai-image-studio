export default function ({ parentElement, data, setTriggerValue }) {
  const find = selector => parentElement.querySelector(selector);
  const canvas = find("canvas");
  const image = find("img");
  const mode = find("#mode");
  const size = find("#size");
  const undo = find("#undo");
  const clear = find("#clear");
  const apply = find("#apply");
  const pencil = canvas.getContext("2d");
  const events = new AbortController();
  const on = (node, type, callback) => node.addEventListener(type, callback, { signal: events.signal });
  const draft = canvas.retouchDraft ??= { strokes: [], box: null, cursor: [.5, .5] };
  const clamp = x => Math.min(1, Math.max(0, x));
  const xy = ([x, y]) => [x * canvas.width, y * canvas.height];
  let pointer = null;

  function addPoint(point) {
    const points = draft.stroke.points;
    if (points.length < 400) points.push(point);
    else points[399] = point;
  }

  function drawStroke({ points, size }) {
    const [x, y] = xy(points[0]);
    const diameter = Math.max(1, size * canvas.width / data.width);
    pencil.lineWidth = diameter;
    pencil.lineCap = pencil.lineJoin = "round";
    pencil.strokeStyle = pencil.fillStyle = "#64e1cc";
    pencil.beginPath();
    pencil.arc(x, y, diameter / 2, 0, 2 * Math.PI);
    pencil.fill();
    pencil.beginPath();
    pencil.moveTo(x, y);
    points.slice(1).forEach(point => pencil.lineTo(...xy(point)));
    pencil.stroke();
  }

  function draw() {
    pencil.clearRect(0, 0, canvas.width, canvas.height);
    const repair = mode.value === "repair";
    if (repair) {
      pencil.globalAlpha = .54;
      draft.strokes.forEach(drawStroke);
      if (draft.stroke) drawStroke(draft.stroke);
      pencil.globalAlpha = 1;
    } else {
      const bounds = draft.anchor ? [draft.anchor, draft.cursor] : draft.box;
      if (bounds) {
        const [[x, y], [xx, yy]] = bounds.map(xy);
        pencil.fillStyle = "#64e1cc26";
        pencil.strokeStyle = "#64e1cc";
        pencil.lineWidth = Math.max(2, canvas.width / 360);
        pencil.fillRect(x, y, xx - x, yy - y);
        pencil.strokeRect(x, y, xx - x, yy - y);
      }
    }
    if (parentElement.activeElement === canvas || document.activeElement === canvas) {
      const [x, y] = xy(draft.cursor);
      pencil.strokeStyle = "#fff";
      pencil.lineWidth = 2;
      pencil.strokeRect(x - 5, y - 5, 10, 10);
    }
    const selection = repair ? draft.strokes.length : draft.box;
    undo.disabled = clear.disabled = !(selection || draft.anchor || draft.stroke);
    apply.disabled = !selection || !!draft.anchor || !!draft.stroke;
    apply.textContent = repair ? "執行修補" : "分割並去背";
    find("#brush").hidden = !repair;
    find("#hint").textContent = repair
      ? "塗抹要修補的細小區域，青色為遮罩。"
      : "拖曳或點選兩個角來框住主體。請讓部分背景留在框外。";
  }

  function startStroke(point) {
    if (draft.strokes.length < 60) draft.stroke = { points: [point], size: Number(size.value) };
  }

  function finishStroke() {
    if (draft.stroke) draft.strokes.push(draft.stroke);
    draft.stroke = null;
  }

  function locate(event) {
    const rect = canvas.getBoundingClientRect();
    return [clamp((event.clientX - rect.left) / rect.width),
            clamp((event.clientY - rect.top) / rect.height)];
  }

  on(canvas, "pointerdown", event => {
    if (!event.isPrimary || event.button !== 0) return;
    canvas.focus({ preventScroll: true });
    canvas.setPointerCapture(event.pointerId);
    draft.cursor = locate(event);
    pointer = { id: event.pointerId, start: draft.cursor, hadAnchor: !!draft.anchor };
    if (mode.value === "repair") startStroke(draft.cursor);
    else draft.anchor ??= draft.cursor;
    draw();
  });
  on(canvas, "pointermove", event => {
    if (pointer?.id !== event.pointerId) return;
    draft.cursor = locate(event);
    if (draft.stroke) addPoint(draft.cursor);
    draw();
  });
  on(canvas, "pointerup", event => {
    if (pointer?.id !== event.pointerId) return;
    draft.cursor = locate(event);
    if (draft.stroke) {
      addPoint(draft.cursor);
      finishStroke();
    } else if (mode.value === "cut") {
      const dragged = Math.hypot(...draft.cursor.map((x, i) => x - pointer.start[i])) > .008;
      if (dragged || pointer.hadAnchor) {
        draft.box = [draft.anchor, draft.cursor];
        draft.anchor = null;
      }
    }
    pointer = null;
    draw();
  });
  on(canvas, "pointercancel", () => {
    pointer = draft.stroke = draft.anchor = null;
    draw();
  });
  const directions = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  on(canvas, "keydown", event => {
    if (Object.hasOwn(directions, event.key)) {
      event.preventDefault();
      const step = event.shiftKey ? .05 : .01;
      draft.cursor = draft.cursor.map((x, i) => clamp(x + step * directions[event.key][i]));
      if (draft.stroke) addPoint(draft.cursor);
    } else if (event.code === "Space") {
      event.preventDefault();
      if (event.repeat) return;
      if (mode.value === "repair") {
        if (draft.stroke) finishStroke();
        else startStroke(draft.cursor);
      } else if (draft.anchor) {
        draft.box = [draft.anchor, draft.cursor];
        draft.anchor = null;
      } else draft.anchor = draft.cursor;
    } else if (event.key === "Escape") {
      draft.anchor = draft.stroke = null;
    }
    draw();
  });
  on(canvas, "focus", draw);
  on(canvas, "blur", draw);
  on(mode, "change", () => {
    draft.anchor = draft.stroke = null;
    draw();
  });
  on(undo, "click", () => {
    if (draft.anchor || draft.stroke) draft.anchor = draft.stroke = null;
    else if (mode.value === "repair") draft.strokes.pop();
    else draft.box = null;
    draw();
  });
  on(clear, "click", () => {
    if (mode.value === "repair") draft.strokes = [];
    else draft.box = null;
    draft.anchor = draft.stroke = null;
    draw();
  });
  on(apply, "click", () => {
    setTriggerValue("apply", mode.value === "repair"
      ? { mode: "repair", strokes: draft.strokes }
      : { mode: "cut", box: draft.box });
  });
  function sizeCanvas() {
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;
    draw();
  }
  on(image, "load", sizeCanvas);
  const source = "data:image/png;base64," + data.image;
  if (image.getAttribute("src") !== source) image.src = source;
  if (image.complete && image.naturalWidth) sizeCanvas();
  else draw();
  return () => events.abort();
}
