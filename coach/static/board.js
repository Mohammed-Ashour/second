// Minimal interactive chess board: click-click or drag, promotion picker, arrows, last move and check marks.
// Legality comes from the server (a list of UCI moves), so there is no client-side move generator.

const FILES = "abcdefgh";
const PIECE_IMG = (p) => `/static/pieces/${p === p.toUpperCase() ? "w" : "b"}${p.toUpperCase()}.svg`;

export function parseFen(fen) {
  const [placement, turn] = fen.split(" ");
  const map = {};
  let rank = 7, file = 0;
  for (const ch of placement) {
    if (ch === "/") { rank--; file = 0; }
    else if (/\d/.test(ch)) file += +ch;
    else { map[FILES[file] + (rank + 1)] = ch; file++; }
  }
  return { map, turn };
}

function squareOrder(orientation) {
  const out = [];
  for (let r = 0; r < 8; r++) for (let f = 0; f < 8; f++) {
    const rank = orientation === "w" ? 8 - r : r + 1;
    const file = orientation === "w" ? f : 7 - f;
    out.push(FILES[file] + rank);
  }
  return out;
}

function sqXY(sq, orientation) {
  const f = FILES.indexOf(sq[0]), r = +sq[1] - 1;
  return orientation === "w" ? [f + 0.5, 7 - r + 0.5] : [7 - f + 0.5, r + 0.5];
}

function arrowsSvg(arrows, orientation, circles = []) {
  if ((!arrows || !arrows.length) && !circles.length) return "";
  const parts = (arrows || []).map((a) => {
    const [x1, y1] = sqXY(a.uci.slice(0, 2), orientation);
    const [x2, y2] = sqXY(a.uci.slice(2, 4), orientation);
    const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1;
    const ex = x2 - (dx / len) * 0.32, ey = y2 - (dy / len) * 0.32;
    const color = a.color || DRAW.g;
    // Marker ids are per colour, so boards sharing a page can't pick up each other's colours.
    const id = `ah-${color.replace(/[^a-z0-9]/gi, "")}`;
    return `<marker id="${id}" markerWidth="3" markerHeight="3" refX="1.4" refY="1.5" orient="auto" markerUnits="strokeWidth">
              <path d="M0,0 L3,1.5 L0,3 z" fill="${color}"/></marker>
            <line x1="${x1}" y1="${y1}" x2="${ex}" y2="${ey}" stroke="${color}" stroke-width="${a.width || 0.16}"
              stroke-linecap="round" opacity="${a.opacity || 0.85}" marker-end="url(#${id})"/>`;
  });
  for (const c of circles) {
    const [x, y] = sqXY(c.sq, orientation);
    parts.push(`<circle cx="${x}" cy="${y}" r="0.44" fill="none" stroke="${c.color}" stroke-width="0.07" opacity="0.85"/>`);
  }
  return `<svg class="arrows" viewBox="0 0 8 8">${parts.join("")}</svg>`;
}

// Material: what each side has captured, and who is ahead (pawn = 1, knight and bishop = 3, rook = 5, queen = 9).
const VALUE = { p: 1, n: 3, b: 3, r: 5, q: 9 };
const FULL_SET = { p: 8, n: 2, b: 2, r: 2, q: 1 };
export function material(map) {
  const have = { w: { p: 0, n: 0, b: 0, r: 0, q: 0 }, b: { p: 0, n: 0, b: 0, r: 0, q: 0 } };
  for (const ch of Object.values(map)) {
    const t = ch.toLowerCase();
    if (t !== "k") have[ch === t ? "b" : "w"][t]++;
  }
  const missing = (c) => {
    const out = {};
    let promoted = 0;
    for (const t of ["n", "b", "r", "q"]) {
      out[t] = Math.max(0, FULL_SET[t] - have[c][t]);
      promoted += Math.max(0, have[c][t] - FULL_SET[t]);
    }
    out.p = Math.max(0, FULL_SET.p - have[c].p - promoted); // a promoted pawn wasn't captured
    return out;
  };
  const points = (c) => Object.entries(have[c]).reduce((s, [t, n]) => s + VALUE[t] * n, 0);
  // took.w: the black pieces White has captured.
  return { took: { w: missing("b"), b: missing("w") }, diff: points("w") - points("b") };
}

function materialStrip(m, color) {
  const enemy = color === "w" ? "b" : "w";
  const groups = ["p", "n", "b", "r", "q"].filter((t) => m.took[color][t]).map((t) =>
    `<span class="mat-group">${`<img src="/static/pieces/${enemy}${t.toUpperCase()}.svg" alt="">`.repeat(m.took[color][t])}</span>`).join("");
  const lead = color === "w" ? m.diff : -m.diff;
  const name = color === "w" ? "White" : "Black";
  const title = `${name} has captured ${["p", "n", "b", "r", "q"].map((t) => m.took[color][t] ? `${m.took[color][t]} ${{ p: "pawn", n: "knight", b: "bishop", r: "rook", q: "queen" }[t]}${m.took[color][t] > 1 ? "s" : ""}` : "").filter(Boolean).join(", ") || "nothing"}${lead > 0 ? `, and is ${lead} up` : ""}`;
  return `<div class="mat-strip" title="${title}">${groups}${lead > 0 ? `<span class="mat-lead">+${lead}</span>` : ""}</div>`;
}

// Right-click drawing colours, as on Lichess: plain green, shift red, alt/ctrl blue, shift+alt yellow.
export const DRAW = { g: "var(--arrow-green)", r: "var(--arrow-red)", b: "var(--arrow-blue)", y: "var(--arrow-gold)" };
function drawColor(e) {
  if (e.shiftKey && (e.altKey || e.ctrlKey || e.metaKey)) return DRAW.y;
  if (e.shiftKey) return DRAW.r;
  if (e.altKey || e.ctrlKey || e.metaKey) return DRAW.b;
  return DRAW.g;
}

// Static board as an HTML string (for lists and cards).
export function miniBoard(fen, orientation = "w", arrows = [], last = null) {
  const { map } = parseFen(fen);
  const cells = squareOrder(orientation).map((sq) => {
    const dark = (FILES.indexOf(sq[0]) + +sq[1]) % 2 === 1; // a1 (0 + 1) is dark, h1 light
    const hl = last && (last.slice(0, 2) === sq || last.slice(2, 4) === sq) ? " last" : "";
    const p = map[sq];
    return `<div class="sq ${dark ? "dark" : "light"}${hl}">${p ? `<img src="${PIECE_IMG(p)}" alt="">` : ""}</div>`;
  });
  return `<div class="board mini">${cells.join("")}${arrowsSvg(arrows, orientation)}</div>`;
}

export class Board {
  constructor(el, { orientation = "w", onMove = null, onSquare = null, coords = true, material = true } = {}) {
    this.el = el;
    this.showMaterial = material; // captured pieces and the material lead, above and below the board
    this.orientation = orientation;
    this.onMove = onMove;
    this.onSquare = onSquare; // trainer mode: report clicked squares instead of moving pieces
    this.coords = coords;
    this.marks = {}; // {square: "good" | "bad" | "hint"}
    this.fen = "8/8/8/8/8/8/8/8 w - - 0 1";
    this.legal = [];
    this.movable = null;
    this.last = null;
    this.arrows = [];
    this.selected = null;
    this.drag = null;
    this.drawn = []; // right-click arrows [{uci, color}]
    this.circles = []; // right-click circles [{sq, color}]
    this.rdrag = null;
    el.classList.add("board-wrap");
    el.addEventListener("pointerdown", (e) => this._down(e));
    // Window listeners remove themselves once the board has left the page.
    this._onMove = (e) => (this.el.isConnected ? this._move(e) : this.destroy());
    this._onUp = (e) => (this.el.isConnected ? this._up(e) : this.destroy());
    window.addEventListener("pointermove", this._onMove);
    window.addEventListener("pointerup", this._onUp);
    el.addEventListener("contextmenu", (e) => e.preventDefault());
    this.render();
  }

  set({ fen, legal, movable, last, arrows, marks } = {}) {
    if (marks !== undefined) this.marks = marks || {};
    if (fen !== undefined && fen.split(" ")[0] !== this.fen.split(" ")[0]) this.clearDrawings(false);
    if (fen !== undefined) this.fen = fen;
    if (legal !== undefined) this.legal = legal || [];
    if (movable !== undefined) this.movable = movable;
    if (last !== undefined) this.last = last;
    if (arrows !== undefined) this.arrows = arrows || [];
    this.selected = null;
    this.render();
  }

  destroy() {
    window.removeEventListener("pointermove", this._onMove);
    window.removeEventListener("pointerup", this._onUp);
  }

  setOrientation(o) { this.orientation = o; this.render(); }
  flip() { this.setOrientation(this.orientation === "w" ? "b" : "w"); }
  setArrows(a) { this.arrows = a || []; this.render(); }
  clearDrawings(render = true) {
    const had = this.drawn.length || this.circles.length;
    this.drawn = [];
    this.circles = [];
    if (had && render) this.render();
  }

  _targets(from) {
    return this.legal.filter((u) => u.startsWith(from)).map((u) => u.slice(2, 4));
  }

  render() {
    const { map, turn } = parseFen(this.fen);
    this.map = map;
    this.turn = turn;
    const inCheck = this.checkSquare || null;
    const targets = this.selected ? new Set(this._targets(this.selected)) : new Set();
    const order = squareOrder(this.orientation);
    const cells = order.map((sq, i) => {
      const dark = (FILES.indexOf(sq[0]) + +sq[1]) % 2 === 1; // a1 (0 + 1) is dark, h1 light
      const cls = ["sq", dark ? "dark" : "light"];
      if (this.last && (this.last.slice(0, 2) === sq || this.last.slice(2, 4) === sq)) cls.push("last");
      if (this.selected === sq) cls.push("sel");
      if (targets.has(sq)) cls.push(map[sq] ? "target occ" : "target");
      if (inCheck === sq) cls.push("check");
      if (this.marks[sq]) cls.push(`mark-${this.marks[sq]}`);
      const p = map[sq];
      const fileLabel = this.coords && i >= 56 ? `<span class="coord f">${sq[0]}</span>` : "";
      const rankLabel = this.coords && i % 8 === 0 ? `<span class="coord r">${sq[1]}</span>` : "";
      const hidden = this.drag && this.drag.from === sq && this.drag.moved ? " style=\"opacity:.25\"" : "";
      return `<div class="${cls.join(" ")}" data-sq="${sq}">${fileLabel}${rankLabel}${p ? `<img src="${PIECE_IMG(p)}" alt="" draggable="false"${hidden}>` : ""}</div>`;
    });
    let top = "", bottom = "";
    if (this.showMaterial) {
      const m = material(map);
      const away = this.orientation === "w" ? "b" : "w";
      top = materialStrip(m, away);
      bottom = materialStrip(m, this.orientation);
    }
    this.el.innerHTML = `${top}<div class="board">${cells.join("")}${this._overlay()}</div>${bottom}`;
    this.boardEl = this.el.querySelector(".board");
  }

  _overlay() {
    const arrows = [...this.arrows, ...this.drawn.map((d) => ({ ...d, opacity: 0.8 }))];
    const r = this.rdrag;
    if (r && r.to && r.to !== r.from) arrows.push({ uci: r.from + r.to, color: r.color, opacity: 0.55 });
    return arrowsSvg(arrows, this.orientation, this.circles);
  }

  _refreshOverlay() {
    if (!this.boardEl) return;
    const old = this.boardEl.querySelector("svg.arrows");
    if (old) old.remove();
    this.boardEl.insertAdjacentHTML("beforeend", this._overlay());
  }

  _rightDown(e) {
    const sq = this._sqAt(e);
    if (!sq) return;
    this.rdrag = { from: sq, to: sq, color: drawColor(e) };
    e.preventDefault();
  }

  _rightUp(e) {
    const r = this.rdrag;
    this.rdrag = null;
    const to = this._sqAt(e) || r.to;
    if (to === r.from) {
      const i = this.circles.findIndex((c) => c.sq === to);
      if (i >= 0 && this.circles[i].color === r.color) this.circles.splice(i, 1);
      else if (i >= 0) this.circles[i].color = r.color;
      else this.circles.push({ sq: to, color: r.color });
    } else {
      const uci = r.from + to;
      const i = this.drawn.findIndex((d) => d.uci === uci);
      if (i >= 0 && this.drawn[i].color === r.color) this.drawn.splice(i, 1);
      else if (i >= 0) this.drawn[i].color = r.color;
      else this.drawn.push({ uci, color: r.color });
    }
    this._refreshOverlay();
  }

  setCheck(on) {
    if (!on) { this.checkSquare = null; this.render(); return; }
    const { map, turn } = parseFen(this.fen);
    const k = turn === "w" ? "K" : "k";
    this.checkSquare = Object.keys(map).find((s) => map[s] === k) || null;
    this.render();
  }

  _sqAt(e) {
    const r = this.boardEl.getBoundingClientRect();
    const x = Math.floor(((e.clientX - r.left) / r.width) * 8);
    const y = Math.floor(((e.clientY - r.top) / r.height) * 8);
    if (x < 0 || x > 7 || y < 0 || y > 7) return null;
    return squareOrder(this.orientation)[y * 8 + x];
  }

  _canMoveFrom(sq) {
    const p = this.map[sq];
    if (!p || !this.movable) return false;
    const color = p === p.toUpperCase() ? "w" : "b";
    return color === this.movable && color === this.turn && this._targets(sq).length > 0;
  }

  _down(e) {
    if (!this.boardEl) return;
    if (e.button === 2) { this._rightDown(e); return; }
    if (e.button !== 0) return;
    const sq = this._sqAt(e);
    if (!sq) return;
    if (this.onSquare) { e.preventDefault(); this.onSquare(sq); return; }
    this.clearDrawings();
    if (this.selected && this._targets(this.selected).includes(sq)) {
      this._try(this.selected, sq);
      return;
    }
    if (this._canMoveFrom(sq)) {
      this.selected = sq;
      this.drag = { from: sq, x: e.clientX, y: e.clientY, moved: false, ghost: null };
      this.render();
      e.preventDefault();
    } else if (this.selected) {
      this.selected = null;
      this.render();
    }
  }

  _move(e) {
    if (this.rdrag) {
      const to = this._sqAt(e);
      if (to && to !== this.rdrag.to) { this.rdrag.to = to; this._refreshOverlay(); }
      return;
    }
    if (!this.drag) return;
    const d = this.drag;
    if (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 4) return;
    if (!d.moved) {
      d.moved = true;
      const size = this.boardEl.getBoundingClientRect().width / 8;
      d.ghost = document.createElement("img");
      d.ghost.src = PIECE_IMG(this.map[d.from]);
      d.ghost.className = "drag-ghost";
      d.ghost.style.width = d.ghost.style.height = `${size}px`;
      document.body.appendChild(d.ghost);
      d.size = size;
      this.render();
    }
    d.ghost.style.left = `${e.clientX - d.size / 2}px`;
    d.ghost.style.top = `${e.clientY - d.size / 2}px`;
  }

  _up(e) {
    if (this.rdrag && e.button === 2) { this._rightUp(e); return; }
    if (!this.drag) return;
    const d = this.drag;
    this.drag = null;
    if (d.ghost) d.ghost.remove();
    if (!d.moved) { this.render(); return; }
    const to = this._sqAt(e);
    if (to && to !== d.from && this._targets(d.from).includes(to)) this._try(d.from, to);
    else { this.selected = to === d.from ? d.from : null; this.render(); }
  }

  _try(from, to) {
    const cands = this.legal.filter((u) => u.slice(0, 4) === from + to);
    this.selected = null;
    if (!cands.length) { this.render(); return; }
    if (cands.length === 1) { this._commit(cands[0]); return; }
    this._promote(from, to, cands);
  }

  _commit(uci) {
    // Optimistic local update so the piece lands immediately.
    const p = this.map[uci.slice(0, 2)];
    const parts = this.fen.split(" ");
    const map = { ...this.map };
    delete map[uci.slice(0, 2)];
    let piece = p;
    if (uci.length === 5) piece = p === p.toUpperCase() ? uci[4].toUpperCase() : uci[4];
    // castling rook + en passant
    if (p.toLowerCase() === "k" && Math.abs(FILES.indexOf(uci[0]) - FILES.indexOf(uci[2])) === 2) {
      const r = uci[1];
      const [rf, rt] = uci[2] === "g" ? ["h", "f"] : ["a", "d"];
      map[rt + r] = map[rf + r];
      delete map[rf + r];
    }
    if (p.toLowerCase() === "p" && uci[0] !== uci[2] && !map[uci.slice(2, 4)]) delete map[uci[2] + uci[1]];
    map[uci.slice(2, 4)] = piece;
    parts[0] = mapToPlacement(map);
    parts[1] = this.turn === "w" ? "b" : "w";
    this.fen = parts.join(" ");
    this.last = uci;
    this.legal = [];
    this.checkSquare = null;
    this.render();
    if (this.onMove) this.onMove(uci);
  }

  _promote(from, to, cands) {
    const white = this.map[from] === this.map[from].toUpperCase();
    const div = document.createElement("div");
    div.className = "promo";
    div.innerHTML = ["q", "r", "b", "n"].filter((p) => cands.some((c) => c[4] === p)).map((p) =>
      `<button data-p="${p}"><img src="${PIECE_IMG(white ? p.toUpperCase() : p)}" alt="${p}"></button>`).join("");
    div.addEventListener("pointerdown", (e) => {
      e.stopPropagation();
      const b = e.target.closest("button");
      div.remove();
      if (b) this._commit(from + to + b.dataset.p);
      else this.render();
    });
    this.el.appendChild(div);
  }
}

function mapToPlacement(map) {
  const rows = [];
  for (let r = 8; r >= 1; r--) {
    let row = "", empty = 0;
    for (const f of FILES) {
      const p = map[f + r];
      if (p) { if (empty) row += empty; empty = 0; row += p; } else empty++;
    }
    if (empty) row += empty;
    rows.push(row);
  }
  return rows.join("/");
}
