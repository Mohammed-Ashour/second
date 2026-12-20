// Tiny dependency-free SVG charts.

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

// series: [{label, color, points: [{x: label, y: number|null}]}]; all series share x labels.
export function lineChart(series, { height = 180, width = 640, yMin = null, yMax = null, fmt = (v) => v.toFixed(0), xLabelEvery = null, connect = false } = {}) {
  const xs = series[0]?.points.map((p) => p.x) || [];
  if (xs.length < 2) return `<div class="empty small">Not enough data yet.</div>`;
  const W = width, H = height, L = 40, R = 10, T = 10, B = 24;
  const ys = series.flatMap((s) => s.points.map((p) => p.y)).filter((v) => v != null);
  if (!ys.length && (yMin == null || yMax == null)) return `<div class="empty small">Not enough data yet.</div>`;
  let lo = yMin ?? Math.min(...ys), hi = yMax ?? Math.max(...ys);
  if (lo === hi) { lo -= 1; hi += 1; }
  const x = (i) => L + (i / (xs.length - 1)) * (W - L - R);
  const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const grid = [0, 0.25, 0.5, 0.75, 1].map((f) => {
    const v = lo + f * (hi - lo);
    return `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" class="grid"/><text x="${L - 6}" y="${y(v) + 4}" class="axis" text-anchor="end">${esc(fmt(v))}</text>`;
  }).join("");
  const every = xLabelEvery || Math.max(1, Math.ceil(xs.length / 8));
  const xl = xs.map((lab, i) => ((i % every === 0 && xs.length - 1 - i >= every / 2) || i === xs.length - 1)
    ? `<text x="${x(i)}" y="${H - 6}" class="axis" text-anchor="middle">${esc(lab)}</text>` : "").join("");
  const lines = series.map((s) => {
    let d = "", pen = false;
    s.points.forEach((p, i) => {
      if (p.y == null) { if (!connect) pen = false; return; }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(p.y).toFixed(1)}`;
      pen = true;
    });
    const dots = s.points.map((p, i) => p.y == null ? "" :
      `<circle cx="${x(i)}" cy="${y(p.y)}" r="2.5" style="fill:${s.color}"><title>${esc(p.x)}: ${esc(fmt(p.y))}${p.n != null ? ` (${p.n} games)` : ""}</title></circle>`).join("");
    return `<path d="${d}" style="fill:none;stroke:${s.color};stroke-width:2"/>${dots}`;
  }).join("");
  const legend = series.length > 1 ? `<div class="legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.label)}</span>`).join("")}</div>` : "";
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${grid}${xl}${lines}</svg>${legend}`;
}

// rows: [{label, parts: [{value, color, label}]}] horizontal stacked bars
export function stackedBars(rows, { fmt = (v) => v } = {}) {
  const max = Math.max(1, ...rows.map((r) => r.parts.reduce((a, p) => a + p.value, 0)));
  return `<div class="hbars">${rows.map((r) => {
    const total = r.parts.reduce((a, p) => a + p.value, 0);
    return `<div class="hbar"><span class="hl">${esc(r.label)}</span><span class="track">${r.parts.map((p) =>
      `<i style="width:${(p.value / max) * 100}%;background:${p.color}" title="${esc(p.label)}: ${esc(fmt(p.value))}"></i>`).join("")}</span><span class="hv">${esc(fmt(total))}</span></div>`;
  }).join("")}</div>`;
}

// Win/draw/loss bar
export function wdl(w, d, l) {
  const t = (w || 0) + (d || 0) + (l || 0) || 1;
  const pc = (v) => ((v || 0) / t) * 100;
  return `<span class="wdl" title="${w || 0}W / ${d || 0}D / ${l || 0}L"><i class="w" style="width:${pc(w)}%"></i><i class="d" style="width:${pc(d)}%"></i><i class="l" style="width:${pc(l)}%"></i></span>`;
}

// Evaluation graph for a game: values = white win prob per ply (0..1 or null). Clickable.
export function evalGraph(values, current, marks = []) {
  const W = 640, H = 110, n = values.length;
  if (n < 2) return "";
  const x = (i) => (i / (n - 1)) * W;
  const y = (v) => (1 - v) * H;
  let d = `M0,${H}`;
  values.forEach((v, i) => { d += `L${x(i).toFixed(1)},${y(v ?? 0.5).toFixed(1)}`; });
  d += `L${W},${H}Z`;
  const m = marks.map((k) => `<circle cx="${x(k.i)}" cy="${y(values[k.i] ?? 0.5)}" r="3.5" style="fill:${k.color}"/>`).join("");
  return `<svg class="evalgraph" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" data-n="${n}">
    <rect width="${W}" height="${H}" class="bg"/>
    <path d="${d}" class="area"/>
    <line x1="0" x2="${W}" y1="${H / 2}" y2="${H / 2}" class="mid"/>
    ${current != null ? `<line x1="${x(current)}" x2="${x(current)}" y1="0" y2="${H}" class="cur"/>` : ""}
    ${m}</svg>`;
}
