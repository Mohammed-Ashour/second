// Your own picture for a bot you design: read the file (PNG, JPEG, WebP, or a GIF's first frame; never SVG), crop it
// in a circle like the avatars (drag to move, wheel/pinch/slider to zoom, arrow keys and +/-), and render the crop to
// a 256x256 WebP (PNG where the browser can't write WebP). Redrawing on a canvas drops EXIF and other metadata, and
// the server only ever sees that small square (see coach/bot_pictures.py).

export const MAX_FILE = 5 * 1024 * 1024;
export const OUT = 256;
const ZMAX = 8;
export const KINDS = "a PNG, JPEG, WebP or GIF";

function sniff(b) {
  const at = (i, ...xs) => xs.every((x, j) => b[i + j] === x);
  if (at(0, 0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a)) return "png";
  if (at(0, 0xff, 0xd8, 0xff)) return "jpeg";
  if (at(0, 0x47, 0x49, 0x46, 0x38)) return "gif";
  if (at(0, 0x52, 0x49, 0x46, 0x46) && at(8, 0x57, 0x45, 0x42, 0x50)) return "webp";
  return null;
}

// A File or Blob -> an ImageBitmap (EXIF orientation applied, a GIF's first frame), or an Error that says why not.
export async function readPicture(file) {
  if (!file) throw new Error(`Choose ${KINDS}.`);
  const svg = file.type === "image/svg+xml" || /\.svgz?$/i.test(file.name || "");
  if (svg) throw new Error(`SVG pictures can't be used. Choose ${KINDS}.`);
  if (file.size > MAX_FILE) throw new Error(`That picture is too big (${(file.size / 1048576).toFixed(1)} MB; 5 MB at most).`);
  const kind = sniff(new Uint8Array(await file.slice(0, 16).arrayBuffer()));
  if (!kind) throw new Error(`That isn't a picture Second can use. Choose ${KINDS} (5 MB at most).`);
  try {
    return await createImageBitmap(file);
  } catch {
    throw new Error("That picture couldn't be read. Try another one.");
  }
}

// The cropper inside `root` (markup below). onChange() runs after every move or zoom.
export function cropper(root, onChange) {
  root.innerHTML = `<div class="bd-stage" tabindex="0" role="group" aria-roledescription="picture cropper"
      aria-label="Picture crop. Drag or use the arrow keys to move it; scroll, pinch or press + and − to zoom; 0 resets."
      aria-describedby="bd-crop-help"><canvas width="${OUT}" height="${OUT}"></canvas></div>
    <div class="bd-crop-side">
      <div class="bd-crop-prev" aria-hidden="true">
        <span class="bd-crop-pv"><span class="bot-av upload" style="--size:44px"><canvas data-size="44"></canvas></span><small>card</small></span>
        <span class="bd-crop-pv"><span class="bot-av upload" style="--size:40px"><canvas data-size="40"></canvas></span><small>chat</small></span>
      </div>
      <label class="bd-zoom"><span>Zoom</span><input type="range" min="1" max="${ZMAX}" step="0.01" value="1"></label>
      <div class="row bd-crop-btns"><button type="button" data-act="reset">Reset</button><button type="button" data-act="other">Choose another…</button></div>
      <p class="small" id="bd-crop-help">Drag to move it, scroll or pinch to zoom. Keys: arrows move, + and − zoom, 0 resets.</p>
    </div>`;
  const stage = root.querySelector(".bd-stage");
  const canvas = stage.querySelector("canvas");
  const slider = root.querySelector('input[type="range"]');
  const previews = [...root.querySelectorAll(".bd-crop-prev canvas")];
  // z: 1 when the picture just covers the circle; (u, v): the picture's point in the middle of the circle, in pixels.
  const c = { bmp: null, w: 1, h: 1, z: 1, u: 0, v: 0 };
  const side = () => Math.min(c.w, c.h) / c.z; // how much of the picture the circle spans, in its pixels
  const frame = () => stage.clientWidth || OUT;

  function clamp() {
    c.z = Math.min(ZMAX, Math.max(1, c.z));
    const half = side() / 2;
    c.u = Math.min(c.w - half, Math.max(half, c.u));
    c.v = Math.min(c.h - half, Math.max(half, c.v));
  }

  function paint(cv, n) {
    if (cv.width !== n) { cv.width = n; cv.height = n; }
    const ctx = cv.getContext("2d");
    ctx.clearRect(0, 0, n, n);
    if (!c.bmp) return;
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    const s = side();
    ctx.drawImage(c.bmp, c.u - s / 2, c.v - s / 2, s, s, 0, 0, n, n);
  }

  function draw() {
    clamp();
    const dpr = Math.min(3, window.devicePixelRatio || 1);
    paint(canvas, Math.round(frame() * dpr));
    for (const pv of previews) paint(pv, Math.round(+pv.dataset.size * dpr));
    slider.value = String(c.z);
  }

  const changed = () => { draw(); onChange(); };

  // Zoom to z, keeping the picture's point under (px, py) (frame pixels; the middle by default) where it is.
  function zoomTo(z, px = frame() / 2, py = frame() / 2) {
    const f = frame(), s = side();
    const ix = c.u - s / 2 + (px / f) * s, iy = c.v - s / 2 + (py / f) * s;
    c.z = Math.min(ZMAX, Math.max(1, z));
    const s2 = side();
    c.u = ix + s2 / 2 - (px / f) * s2;
    c.v = iy + s2 / 2 - (py / f) * s2;
    changed();
  }

  function pan(dx, dy) { // frame pixels
    const k = side() / frame();
    c.u -= dx * k;
    c.v -= dy * k;
    changed();
  }

  const pointers = new Map();
  let pinch = null;
  const local = (e) => { const r = stage.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  stage.addEventListener("pointerdown", (e) => {
    if (!c.bmp) return;
    stage.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, local(e));
    stage.classList.add("dragging");
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch = { d: Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, z: c.z };
    }
  });
  stage.addEventListener("pointermove", (e) => {
    const was = pointers.get(e.pointerId);
    if (!was) return;
    const now = local(e);
    pointers.set(e.pointerId, now);
    if (pointers.size === 1) pan(now[0] - was[0], now[1] - was[1]);
    else if (pinch && pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      zoomTo(pinch.z * (Math.hypot(a[0] - b[0], a[1] - b[1]) / pinch.d), (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
    }
  });
  const up = (e) => {
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = null;
    if (!pointers.size) stage.classList.remove("dragging");
  };
  stage.addEventListener("pointerup", up);
  stage.addEventListener("pointercancel", up);
  stage.addEventListener("wheel", (e) => {
    if (!c.bmp) return;
    e.preventDefault();
    const [px, py] = local(e);
    zoomTo(c.z * Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.0015)), px, py);
  }, { passive: false });
  stage.addEventListener("keydown", (e) => {
    if (!c.bmp || e.altKey || e.ctrlKey || e.metaKey) return;
    const step = frame() * (e.shiftKey ? 0.15 : 0.04);
    const keys = {
      ArrowLeft: () => pan(step, 0), ArrowRight: () => pan(-step, 0), ArrowUp: () => pan(0, step), ArrowDown: () => pan(0, -step),
      "+": () => zoomTo(c.z * 1.1), "=": () => zoomTo(c.z * 1.1), "-": () => zoomTo(c.z / 1.1), _: () => zoomTo(c.z / 1.1),
      "0": () => reset(),
    };
    if (keys[e.key]) { e.preventDefault(); keys[e.key](); }
  });
  slider.addEventListener("input", () => zoomTo(+slider.value));

  function reset() {
    c.z = 1;
    c.u = c.w / 2;
    c.v = c.h / 2;
    changed();
  }

  // The crop as a 256x256 WebP (quality 0.9), or a PNG where the browser can't write WebP.
  function blob() {
    const out = document.createElement("canvas");
    paint(out, OUT);
    const encode = (type, q) => new Promise((res) => out.toBlob(res, type, q));
    return encode("image/webp", 0.9).then((b) => (b && b.type === "image/webp" ? b : encode("image/png")));
  }

  return {
    stage,
    load(bmp) {
      c.bmp?.close?.();
      Object.assign(c, { bmp, w: bmp.width, h: bmp.height });
      reset();
    },
    redraw: draw,
    reset,
    blob,
    get loaded() { return !!c.bmp; },
    clear() { c.bmp?.close?.(); c.bmp = null; },
  };
}
