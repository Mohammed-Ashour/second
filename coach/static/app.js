import { Board, miniBoard, DRAW, material, parseFen } from "./board.js";
import { updateWorkspace } from "./workspace.js";
import { evalGraph, lineChart, stackedBars, wdl } from "./charts.js";
import * as Bots from "./bots.js";
import { planMode } from "./openingplans.js";

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const $view = document.getElementById("view");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const pct = (v, d = 0) => (v == null ? "–" : `${(v * 100).toFixed(d)}%`);
const fx = (v, d = 1) => (v == null ? "–" : Number(v).toFixed(d));
const ago = (t) => {
  if (!t) return "never";
  const s = Date.now() / 1000 - t;
  if (s < 90) return "just now";
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 129600) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
};
const date = (t) => new Date(t * 1000).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
const FIG = { K: "wK", Q: "wQ", R: "wR", B: "wB", N: "wN" };
const figImg = (p) => `<img class="fig" src="/static/pieces/${FIG[p]}.svg" alt="${p}">`;
// Figurine algebraic notation, as in chess books: Nf3 -> [knight]f3.
const san = (s) => (s == null || s === "" ? "" : `<span class="san">${esc(s).replace(/^([KQRBN])/, (_, p) => figImg(p)).replace(/=([QRBN])/, (_, p) => `=${figImg(p)}`)}</span>`);
const times = (n) => (n === 1 ? "once" : n === 2 ? "twice" : `${n} times`);
const { g: BEST, b: YOURS, r: BAD } = DRAW;
const SITE = { lichess: "Lichess", chesscom: "Chess.com", chessup: "ChessUp", pgn: "PGN", local: "Played here" };
const TC = { otb: "over the board", local: "played here" };
const tcName = (t) => TC[t] || t || "";
// The Speed column: "Lichess, blitz"; games played here (any opponent) are "Played here", plus a time control if set.
const speedText = (g) => (g.platform === "local" ? `Played here${g.time_control && g.time_control !== "-" ? `, ${g.time_control}` : ""}`
  : [SITE[g.platform] || g.platform, tcName(g.time_class)].filter(Boolean).join(", "));
const CLASS_SYM = { inaccuracy: "?!", mistake: "?", blunder: "??" };

async function api(path, opts = {}) {
  const init = { headers: { "Content-Type": "application/json" }, ...opts };
  if (opts.body && typeof opts.body !== "string" && !(opts.body instanceof Blob)) init.body = JSON.stringify(opts.body);
  let r;
  try { r = await fetch(path, init); } catch { throw new Error("Can't reach Second. Is it running? Reload the page in a moment."); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    if (data.detail) {
      const first = data.detail.errors && Object.values(data.detail.errors)[0];
      const err = new Error(typeof data.detail === "string" ? data.detail : first || JSON.stringify(data.detail));
      if (data.detail.errors) err.fields = data.detail.errors;
      throw err;
    }
    if (r.status >= 502 && r.status <= 504) throw new Error("Second isn't responding right now (it may be restarting). Reload the page in a moment.");
    throw new Error(`${r.status} ${r.statusText}`.trim());
  }
  return data;
}
const post = (path, body = {}) => api(path, { method: "POST", body });

function toast(msg, ms = 3500, action = null) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  if (action) {
    // An undo (or similar) button inside the toast; it stays a little longer so there's time to reach it.
    const b = document.createElement("button");
    b.type = "button";
    b.className = "ghost toast-act";
    b.textContent = action.label;
    b.onclick = () => { t.hidden = true; clearTimeout(toast.h); action.run(); };
    t.append(" ", b);
  }
  t.hidden = false;
  clearTimeout(toast.h);
  toast.h = setTimeout(() => (t.hidden = true), ms);
}

// A destructive step asks inline, next to the button, instead of a browser dialog: "Delete this? [Delete] [Keep it]".
// Resolves true for yes; Keep it or Escape puts the button back. After a yes the button's item is usually about to go,
// so focus moves to the heading of its section (or the page heading) instead of falling to the page body.
let askSeq = 0;
function askInline(btn, question, yes = "Delete") {
  return new Promise((resolve) => {
    const box = document.createElement("span");
    const qid = `ask-q-${++askSeq}`;
    box.className = "ask-inline";
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", "Confirm");
    box.innerHTML = `<span class="small" id="${qid}">${esc(question)}</span> <button type="button" class="danger" aria-describedby="${qid}">${esc(yes)}</button> <button type="button" class="ghost" aria-describedby="${qid}">Keep it</button>`;
    const [ok, keep] = box.querySelectorAll("button");
    const heading = () => {
      const scope = btn.closest("section, dialog, .panel") || document.getElementById("view");
      return scope?.querySelector("h1, h2, h3") || document.querySelector("#view h1, #view h2");
    };
    const focusHeading = (h) => {
      if (!h || !h.isConnected) return;
      if (!h.hasAttribute("tabindex")) h.tabIndex = -1;
      h.focus({ preventScroll: true });
    };
    const done = (v) => {
      box.remove();
      btn.hidden = false;
      if (!v) btn.focus();
      else {
        focusHeading(heading());
        // The caller may re-render the section: if focus fell to the body, take it back to the page heading.
        setTimeout(() => { if (document.activeElement === document.body) focusHeading(document.querySelector("#view h1, #view h2")); }, 800);
      }
      resolve(v);
    };
    ok.onclick = (e) => { e.stopPropagation(); done(true); };
    keep.onclick = (e) => { e.stopPropagation(); done(false); };
    box.onkeydown = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(false); } };
    btn.hidden = true;
    btn.after(box);
    keep.focus();
  });
}

// ------------------------------------------------------------------ themes
// Colours live in style.css (:root[data-theme=...]); index.html applies the saved one before the first paint.
const THEMES = [
  { id: "study", name: "Study", note: "Warm ink on dark paper, a walnut board. The default.", sw: ["#1a1714", "#efe6d8", "#e0a458", "#d6c39d", "#8a6e4b"] },
  { id: "study-light", name: "Study Light", note: "The same study by daylight: cream paper and dark ink.", sw: ["#f6f1e7", "#2a231c", "#8d5114", "#ead9b6", "#b38f63"] },
  { id: "mocha", name: "Mocha", note: "Cool and dark, with a lavender-grey board.", sw: ["#1e1e2e", "#cdd6f4", "#b4befe", "#adb4d0", "#6d7499"] },
  { id: "frappe", name: "Frappé", note: "A softer dark: less contrast between page and text.", sw: ["#303446", "#c6d0f5", "#babbf1", "#a9b0cd", "#6a7192"] },
  { id: "everforest", name: "Everforest", note: "Warm greens and sand, with less blue light. Good late at night.", sw: ["#2d353b", "#d3c6aa", "#a7c080", "#c4b998", "#7d8f6d"] },
  { id: "latte", name: "Latte", note: "Light, for daytime and bright rooms.", sw: ["#eff1f5", "#4c4f69", "#5a6fe0", "#dde1ee", "#9aa2c4"] },
  { id: "auto", name: "Auto", note: "Study Light when your system is light, Study when it's dark.", sw: ["#f6f1e7", "#2a231c", "#1a1714", "#efe6d8", "#e0a458"] },
];
const lightQuery = matchMedia("(prefers-color-scheme: light)");
function applyTheme(pref = localStorage.getItem("theme") || "study") {
  const t = pref === "auto" ? (lightQuery.matches ? "study-light" : "study") : pref;
  document.documentElement.dataset.theme = t;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", getComputedStyle(document.documentElement).getPropertyValue("--rail").trim());
}
lightQuery.addEventListener("change", () => { if ((localStorage.getItem("theme") || "study") === "auto") applyTheme(); });
applyTheme();

// ------------------------------------------------------------------ filters
const filters = JSON.parse(localStorage.getItem("filters") || "{}");
const qs = (extra = {}) => new URLSearchParams(Object.entries({ ...filters, ...extra }).filter(([, v]) => v !== "" && v != null)).toString();
document.querySelectorAll("#filters select").forEach((s) => {
  s.value = filters[s.dataset.f] || "";
  s.addEventListener("change", () => {
    filters[s.dataset.f] = s.value;
    localStorage.setItem("filters", JSON.stringify(filters));
    route();
  });
});

// ------------------------------------------------------------------ status
let lastStatus = null;
const CHECK = `<svg aria-hidden="true" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5 10 17 19 7"/></svg>`;
// The rail footer: the last 7 days of practice (from /api/drills/stats .week) as a strip, one cell per day.
function railWeek(week) {
  const el = document.getElementById("rail-week");
  if (!el || !Array.isArray(week) || week.length !== 7) return;
  const done = week.filter((d) => d.n > 0).length;
  const cells = week.map((d, i) => {
    const day = new Date(`${d.day}T12:00:00`);
    const name = day.toLocaleDateString(undefined, { weekday: "long" });
    const label = `${name}: ${d.n ? `${d.n} exercise${d.n === 1 ? "" : "s"}` : "no practice"}`;
    return `<li class="${d.n ? "done" : ""}${i === 6 ? " today" : ""}" title="${esc(label)}"><i></i><span aria-hidden="true">${esc(name.slice(0, 1))}</span><span class="sr-only">${esc(label)}</span></li>`;
  }).join("");
  el.innerHTML = `<div class="rail-week-head"><span>Last 7 days</span><b>${done} of 7</b></div><ul class="rail-days" aria-label="Practice, last 7 days">${cells}</ul>`;
  el.hidden = false;
}
async function pollStatus() {
  try {
    const s = await api("/api/status");
    const d = await api("/api/drills/stats");
    lastStatus = s;
    const total = s.games || 0;
    const done = s.analysed || 0;
    let html = total && done >= total
      ? `<div class="ok">${CHECK}<span>All <b>${total}</b> games analysed</span></div>`
      : `<div><b>${done}</b> of <b>${total}</b> games analysed</div><div class="prog"><i style="width:${total ? (done / total) * 100 : 0}%"></i></div>`;
    if (s.pending) html += `<div>${s.pending} queued</div>`;
    if (s.sync_running || s.sync_message) html += `<div>${esc(s.sync_message)}</div>`;
    if (!s.stockfish) html += `<div class="err">Stockfish not found: analysis paused. See Settings.</div>`;
    if (s.failed) html += `<div class="err">${s.failed} failed <a href="#" id="retry-failed">retry</a></div>`;
    if (s.last_error) html += `<div class="err small" title="${esc(s.last_error)}">${esc(s.last_error.slice(0, 120))}</div>`;
    const status = document.getElementById("status");
    if (status.innerHTML !== html) status.innerHTML = html;
    const rf = document.getElementById("retry-failed");
    if (rf) rf.onclick = async (e) => { e.preventDefault(); await post("/api/reanalyse-failed"); };
    railWeek(d.week);
    const left = Math.max(0, (d.goal || 10) - (d.done_today || 0));
    for (const badge of [document.getElementById("due-badge"), document.getElementById("due-badge-m")]) {
      if (!badge) continue;
      badge.hidden = !(left && d.due);
      badge.textContent = left;
      badge.title = `${left} exercises left in today's session`;
    }
  } catch { /* server restarting */ }
}
setInterval(pollStatus, 4000);
pollStatus();

// ------------------------------------------------------------------ router
const routes = {};
let cleanup = null;

// ------------------------------------------------------------------ teacher
// Pages with a board register a provider: () => ({ context, label, showMove }). See teacher.js.
let teacherProvider = null;
function setTeacher(fn, { save = true } = {}) {
  teacherProvider = fn;
  document.getElementById("teacher-btn").hidden = !fn;
  document.getElementById("save-btn").hidden = !fn || !save;
}
async function openTeacher(opts = {}) {
  const m = await import("./teacher.js");
  m.openTeacher({ api, esc, san, toast, saveDialog, getProvider: () => teacherProvider }, opts);
}
document.getElementById("teacher-btn").onclick = () => openTeacher();
document.getElementById("save-btn").onclick = () => {
  const p = teacherProvider && teacherProvider();
  if (!p) return;
  const c = p.context;
  saveDialog({ title: textOf(p.label), fen: c.fen, start_fen: c.start_fen || null, moves: c.moves || [], side: c.user_color, note: "", kind: "position", source: c.title || "" });
};

// Plain text from a label that may hold piece figurines (their alt text is the piece letter).
function textOf(html) {
  const d = document.createElement("div");
  d.innerHTML = html || "";
  d.querySelectorAll("img[alt]").forEach((i) => i.replaceWith(i.alt));
  return d.textContent.trim();
}

// ------------------------------------------------------------------ saving positions
// item: { title, fen, start_fen, moves, side, note, kind: position | explanation, source, href }
function saveDialog(item) {
  const d = document.createElement("dialog");
  d.className = "save-dlg";
  const side = item.side || item.fen.split(" ")[1];
  d.innerHTML = `<form method="dialog">
    <h3>★ Save this ${item.kind === "explanation" ? "explanation" : "position"}</h3>
    <div class="save-row">${miniBoard(item.fen, side)}<div class="save-fields">
      <label class="small">Title<input name="t" maxlength="200" value="${esc(item.title || "")}"></label>
      <label class="small">Note<textarea name="n" rows="6" placeholder="What do you want to remember about it?">${esc(item.note || "")}</textarea></label>
      ${item.source ? `<span class="small">From: ${esc(item.source)}</span>` : ""}
      <label class="small check"><input type="checkbox" name="d"> Also add it to my puzzles (find the best move here)</label>
    </div></div>
    <div class="row"><button class="primary" value="save">Save</button><button class="ghost" value="cancel">Cancel</button></div></form>`;
  document.body.appendChild(d);
  d.addEventListener("close", async () => {
    const f = d.querySelector("form").elements;
    if (d.returnValue === "save") {
      try {
        const r = await post("/api/saved", {
          title: f.namedItem("t").value, fen: item.fen, start_fen: item.start_fen || null, moves: item.moves || [], side,
          note: f.namedItem("n").value, kind: item.kind || "position", href: item.href ?? location.hash,
        });
        if (f.namedItem("d").checked) await post(`/api/saved/${r.id}/drill`);
        toast(f.namedItem("d").checked ? "Saved, and added to your puzzles." : "Saved. Find it under Study, Saved.");
      } catch (e) { toast(e.message); }
    }
    d.remove();
  });
  d.showModal();
  d.querySelector("textarea").focus();
}
// "Ask the teacher" label for a ply: 1.e4 / 1…e5, counting from the start FEN.
function plyLabel(startFen, ply, sanText) {
  const f = (startFen || START).split(" ");
  const abs = (Math.max(1, +f[5] || 1) - 1) * 2 + (f[1] === "b" ? 1 : 0) + ply;
  return `${Math.floor(abs / 2) + 1}${abs % 2 === 0 ? "." : "…"}${san(sanText)}`;
}

// Pages that share a nav item, and the tabs between them.
const TABSETS = {
  insights: [["dashboard", "#/insights", "Overview"], ["mistakes", "#/mistakes", "Repeated mistakes"]],
  repertoire: [["repertoire", "#/repertoire", "My repertoire"], ["branches", "#/branches", "Move tree"], ["openings", "#/openings", "Explorer"]],
};
const NAV_OF = { bot: "play", review: "games", game: "games", line: "repertoire", lesson: "repertoire", openings: "repertoire", dashboard: "insights", mistakes: "insights", insights: "insights" };
const REDIRECT = { today: "#/home" };

function route() {
  if (cleanup) { cleanup(); cleanup = null; }
  setTeacher(null);
  const [path, query] = location.hash.slice(1).split("?");
  const parts = (path || "/").split("/").filter(Boolean);
  const name = parts[0] || "home";
  if (REDIRECT[name]) { location.replace(REDIRECT[name]); return; }
  const params = Object.fromEntries(new URLSearchParams(query || ""));
  const page = name === "insights" ? "dashboard" : routes[name] ? name : "home";
  const navName = name === "branches" ? "repertoire" : NAV_OF[name] || page;
  const tabs = document.getElementById("tabs");
  const set = TABSETS[navName];
  tabs.hidden = !set || ["line", "lesson"].includes(name);
  if (set) tabs.innerHTML = set.map(([k, href, label]) => `<a href="${href}" class="${k === page ? "on" : ""}">${label}</a>`).join("");
  document.querySelectorAll(".side a[data-route]").forEach((a) => {
    a.classList.toggle("on", a.dataset.route === navName);
    if (a.dataset.route === navName) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  document.getElementById("filters").style.display = ["dashboard", "openings", "mistakes", "games"].includes(page) ? "" : "none";
  document.body.dataset.page = page;
  updateWorkspace(navName);
  routes[page](parts.slice(1), params);
}
window.addEventListener("hashchange", route);

function needAccounts() {
  return `<h1>Start by adding the accounts you play on.</h1>
    <p class="sub">Second is your personal chess second. It imports your Lichess and Chess.com games, studies every move, and brings back the positions you keep getting wrong until you don't.</p>
    <a href="#/settings"><button class="primary">Add an account</button></a>`;
}

function kindNote(l) {
  return l.pattern_misses > 0
    ? `<span class="tag" title="Pawn finds the best move without calculating">pattern miss</span>`
    : `<span class="tag" title="Pawn misses it too">calculation miss</span>`;
}

function playedList(l) {
  return l.played.map((p) => `${san(p.san)}${p.count > 1 ? ` (${p.count} times)` : ""}`).join(", ");
}

function leakCards(leaks) {
  if (!leaks.length) return `<div class="empty">Nothing repeats yet with these filters. Mistakes show up here once analysis finds the same position going wrong more than once.</div>`;
  return `<div class="leaks">${leaks.map((l) => {
    const arrows = l.best ? [{ uci: l.best, color: BEST }] : [];
    return `<div class="leak">
      ${miniBoard(l.fen, l.side, arrows)}
      <div class="meta"><div class="head">Move ${l.move_no} as ${l.side === "w" ? "White" : "Black"} ${kindNote(l)}</div>
        You played ${playedList(l)}. Better was ${san(l.best_san || "?")}.<br>
        <span class="small">${l.reached > 1 ? `Reached ${times(l.reached)}, wrong ${times(l.missed)}.` : "Reached once."} Cost ${pct(l.avg_loss)} win chance${l.missed > 1 ? " on average" : ""}.</span></div>
      <div class="row">
        ${l.drill ? `<a href="#/drills?id=${l.drill.id}"><button>Practise</button></a>` : ""}
        <a href="#/play?fen=${encodeURIComponent(l.fen)}&color=${l.side}"><button>Play from here</button></a>
        <a href="#/game/${encodeURIComponent(l.game_ids[0])}"><button>Open game</button></a>
      </div></div>`;
  }).join("")}</div>`;
}

function hero(l) {
  if (!l) return "";
  const repeat = l.played[0] && l.played[0].count > 1;
  const title = repeat ? `You keep playing ${san(l.played[0].san)} here.` : l.missed > 1 ? `You've gone wrong here ${l.missed} times.` : "Your most expensive recent mistake.";
  const why = l.pattern_misses > 0
    ? "Pawn finds it at a glance without calculating, so this is a pattern worth learning by sight."
    : "Pawn misses it too, so it takes calculation: check the forcing moves before you commit.";
  return `<section class="hero">
    ${miniBoard(l.fen, l.side, l.best ? [{ uci: l.best, color: BEST }] : [])}
    <div>
      <h1>${title}</h1>
      <p>Move ${l.move_no} as ${l.side === "w" ? "White" : "Black"}. ${l.reached > 1 ? `You reached this position ${times(l.reached)} and went wrong ${l.missed === l.reached ? "every time" : times(l.missed)}, giving up ${pct(l.avg_loss)} win chance on average.` : `It cost you ${pct(l.avg_loss)} win chance.`} The better move is ${san(l.best_san || "?")}.</p>
      <p>${why}</p>
      <div class="row">
        ${l.drill ? `<a href="#/drills?id=${l.drill.id}"><button class="primary">Practise this position</button></a>` : ""}
        <a href="#/play?fen=${encodeURIComponent(l.fen)}&color=${l.side}"><button>Play it out against Pawn</button></a>
        <a href="#/game/${encodeURIComponent(l.game_ids[0])}"><button class="ghost">Open the game</button></a>
      </div>
    </div>
  </section>`;
}

// ------------------------------------------------------------------ dashboard
routes.dashboard = async () => {
  $view.innerHTML = `<div class="empty">Loading…</div>`;
  const [d, hb] = await Promise.all([api(`/api/dashboard?${qs()}`), api(`/api/habits?${qs()}`)]);
  const k = d.kpi;
  if (!k.games) { $view.innerHTML = needAccounts(); return; }
  const months = d.monthly.slice(-24);
  const kinds = d.kinds || {};
  const kt = (kinds.pattern || 0) + (kinds.calculation || 0);
  $view.innerHTML = `
    ${hero(d.leaks[0]) || `<h1>Patterns in your games</h1><p class="sub">No repeated mistakes yet. They appear here as analysis finishes.</p>`}
    <div class="record" role="table" aria-label="Your record">
      <div><span>Games</span><b>${k.games}</b></div>
      <div><span>Won</span><b>${k.wins}</b></div>
      <div><span>Drawn</span><b>${k.draws}</b></div>
      <div><span>Lost</span><b>${k.losses}</b></div>
      <div><span>Score</span><b>${pct(k.score)}</b></div>
      <div><span>Accuracy</span><b>${fx(k.accuracy)}</b></div>
      <div><span>Mistakes a game</span><b>${fx(k.mistakes_per_game, 2)}</b></div>
      <div><span>Blunders a game</span><b>${fx(k.blunders_per_game, 2)}</b></div>
    </div>
    <div class="grid cols-2">
      <div class="card"><h2>Accuracy &amp; score by month</h2>${lineChart([
        { label: "Accuracy", color: "var(--best)", points: months.map((m) => ({ x: m.month, y: m.accuracy, n: m.games })) },
        { label: "Score %", color: "var(--accent)", points: months.map((m) => ({ x: m.month, y: m.score * 100, n: m.games })) },
      ], { yMin: 0, yMax: 100 })}</div>
      <div class="card"><h2>Rating by month</h2>${lineChart([
        { label: "Rating", color: "var(--ink)", points: months.map((m) => ({ x: m.month, y: m.rating, n: m.games })) },
      ])}</div>
      <div class="card"><h2>Where your errors happen, per 100 moves</h2>${d.phases.length ? stackedBars(d.phases.map((p) => ({
        label: p.phase,
        parts: [
          { value: (p.inaccuracies / p.moves) * 100, color: "var(--inacc)", label: "inaccuracies" },
          { value: (p.mistakes / p.moves) * 100, color: "var(--mist)", label: "mistakes" },
          { value: (p.blunders / p.moves) * 100, color: "var(--blun)", label: "blunders" },
        ],
      })), { fmt: (v) => v.toFixed(1) }) : `<div class="empty small">Waiting for analysis.</div>`}
        <div class="legend"><span><i style="background:var(--inacc)"></i>inaccuracy</span><span><i style="background:var(--mist)"></i>mistake</span><span><i style="background:var(--blun)"></i>blunder</span></div></div>
      <div class="card"><h2>Missed patterns or missed calculation?</h2>
        ${kt ? `<div class="split"><i style="width:${(kinds.pattern / kt) * 100}%;background:var(--best)">${pct(kinds.pattern / kt)}</i><i style="width:${(kinds.calculation / kt) * 100}%;background:var(--blue)">${pct(kinds.calculation / kt)}</i></div>
        <p class="explain"><b>${kinds.pattern} pattern misses.</b> Pawn finds the right move in one glance, without calculating. Practise these as puzzles until you see them on sight.<br>
        <b>${kinds.calculation} calculation misses.</b> Pawn misses them too. These need concrete calculation, so slow down and check the forcing moves.</p>`
        : `<div class="empty small">Waiting for analysis.</div>`}</div>
    </div>
    <div class="card" style="margin-top:40px"><h2>What kind of errors you make</h2>
      ${hb.motifs.length ? `<div class="grid cols-2 habits-grid"><div>${habitBars(hb.motifs, 8)}</div>
        <div><p class="explain">Every mistake and blunder is labelled by what went wrong: something you <b>allowed</b> (your opponent had a tactic after your move) or something you <b>missed</b> (you had a tactic). Without a short tactic, it's a deeper tactic, a won game let slip, a weakened king, endgame technique, an opening inaccuracy or, if none fit, a strategic error. In a game review, <b>Why?</b> asks the teacher about any one move.</p>
        ${hb.timeouts ? `<p class="explain"><b>${hb.timeouts} of your ${hb.losses} losses were on time.</b> That's a habit too: play your known openings quickly and keep time for the critical moments.</p>` : ""}
        <a href="#/home"><button>Practise today's session</button></a></div></div>` : `<div class="empty small">Waiting for analysis.</div>`}
    </div>
    <div class="card" style="margin-top:40px"><h2>Other positions that keep costing you</h2>${leakCards(d.leaks.slice(1))}
      <p><a href="#/mistakes">See all repeated mistakes</a></p></div>
    <div class="grid cols-2" style="margin-top:40px">
      <div class="card"><h2>Most played openings</h2>${openingTable(d.openings)}</div>
      <div class="card"><h2>Recent games</h2>${gameTable(d.recent, true)}</div>
    </div>`;
  bindGameRows();
};

function openingTable(rows) {
  if (!rows.length) return `<div class="empty">No games.</div>`;
  return `<table><tr><th>Opening</th><th class="r">Games</th><th>Results</th><th class="r">Score</th><th class="r">Acc.</th></tr>
    ${rows.map((o) => `<tr class="click" data-href="#/games?opening=${encodeURIComponent(o.opening)}&color=${o.user_color}">
      <td><img class="fig" src="/static/pieces/${o.user_color}K.svg" alt="${o.user_color === "w" ? "White" : "Black"}" title="As ${o.user_color === "w" ? "White" : "Black"}"> ${esc(o.opening)}</td>
      <td class="r">${o.games}</td><td>${wdl(o.wins, o.draws, o.losses)}</td><td class="r">${pct(o.score)}</td><td class="r">${fx(o.accuracy)}</td></tr>`).join("")}</table>`;
}

function resultTag(g) {
  if (g.user_score == null) return `<span class="tag">${esc(g.result || "*")}</span>`;
  const t = g.user_score === 1 ? "win" : g.user_score === 0 ? "loss" : "draw";
  return `<span class="tag ${t}">${t[0].toUpperCase()}${t.slice(1)}</span>`;
}

function gameTable(rows, compact = false) {
  if (!rows.length) return `<div class="empty">No games.</div>`;
  return `<table class="game-list"><tr><th>Date</th><th>Opponent</th><th>Result</th>${compact ? "" : "<th>Opening</th><th>Speed</th>"}<th class="r">Acc.</th><th class="r" title="Mistakes (?) and blunders (??)">Errors</th></tr>
    ${rows.map((g) => {
      const [on, oe] = g.user_color === "w" ? [g.black, g.black_elo] : [g.white, g.white_elo];
      const opp = oe ? `${on} (${oe})` : on || "?";
      // Mistakes and blunders with their symbols, so the count never rests on colour alone.
      const errs = g.analysed === 1 ? `<span class="c-mistake" title="Mistakes">${g.n_mistake}?</span> <span class="c-blunder" title="Blunders">${g.n_blunder}??</span>` : g.analysed === -1 ? "failed" : "…";
      const href = `#/${g.analysed === 1 && (g.n_mistake || g.n_blunder) ? "review" : "game"}/${encodeURIComponent(g.id)}`;
      return `<tr class="click" data-href="${href}"><td class="small">${date(g.played_at)}</td>
        <td><img class="fig" src="/static/pieces/${g.user_color === "w" ? "bK" : "wK"}.svg" alt="${g.user_color === "w" ? "Black" : "White"}" title="Opponent had ${g.user_color === "w" ? "Black" : "White"}"> <a href="${href}">${esc(opp)}</a></td><td>${resultTag(g)}</td>
        ${compact ? "" : `<td>${g.opening || g.eco ? esc(g.opening || g.eco) : `<span class="small">—</span>`}</td><td class="small">${esc(speedText(g))}</td>`}
        <td class="r">${fx(g.accuracy)}</td><td class="r">${errs}</td></tr>`;
    }).join("")}</table>`;
}

function bindGameRows() {
  $view.querySelectorAll("tr[data-href]").forEach((tr) => tr.addEventListener("click", (e) => {
    if (!e.target.closest("a")) location.hash = tr.dataset.href;
  }));
}

// ------------------------------------------------------------------ openings explorer
routes.openings = async (_, params) => {
  const color = filters.color || params.color || "w";
  let path = [];
  try { path = JSON.parse(sessionStorage.getItem("tree-path-" + color) || "[]"); } catch { path = []; }
  $view.innerHTML = `
    <h1>Opening explorer</h1><p class="sub">Every position you reached in your own games, the moves you chose there, how they scored, and what the engines prefer.</p>
    <div class="row" style="margin-bottom:12px">
      <span class="small">Playing as</span>
      <button data-c="w" aria-pressed="${color === "w"}">White</button><button data-c="b" aria-pressed="${color === "b"}">Black</button>
      ${filters.color ? `<span class="small">(set by the color filter above)</span>` : ""}
    </div>
    <div class="boardpage"><div><div id="tboard"></div>
      <div class="row" style="margin-top:10px"><button id="t-back">Back one move</button><button id="t-reset">Starting position</button><button id="t-play">Play from here</button></div></div>
      <div><div class="path" id="tpath"></div><div class="card" id="tpos"></div><div class="card" id="tmoves" style="margin-top:12px"></div></div>
    </div>
    <div class="card" style="margin-top:20px"><h2>Opening report</h2><div id="oreport"><div class="empty">Loading…</div></div></div>`;
  $view.querySelectorAll("[data-c]").forEach((b) => b.onclick = () => { location.hash = `#/openings?color=${b.dataset.c}`; });
  const board = new Board(document.getElementById("tboard"), {
    orientation: color,
    onMove: (uci) => { path.push({ uci, san: uci }); load(); },
  });
  async function load() {
    sessionStorage.setItem("tree-path-" + color, JSON.stringify(path));
    // Build FEN by asking the server to replay the path.
    const st = await post("/api/play", { moves: path.map((p) => p.uci) }).catch(() => null);
    if (!st) { path = []; return load(); }
    path.forEach((p, i) => (p.san = st.san[i]));
    setTeacher(() => ({
      context: { fen: st.fen, moves: path.map((p) => p.uci), kind: "explorer", title: "Opening explorer: a position from the player's own games", user_color: color },
      label: path.length ? `After ${plyLabel(null, path.length - 1, path[path.length - 1].san)}` : "Starting position",
      showMove: (uci) => board.setArrows([{ uci, color: YOURS }]),
    }));
    const t = await api(`/api/tree?${qs({ fen: st.fen, color })}`);
    const best = t.position?.sf_best;
    const mine = t.moves.filter((m) => m.by_user)[0];
    const arrows = [];
    if (best) arrows.push({ uci: best, color: BEST });
    if (mine && mine.uci !== best) arrows.push({ uci: mine.uci, color: YOURS });
    board.set({ fen: st.fen, legal: st.legal, movable: st.turn, last: path.length ? path[path.length - 1].uci : null, arrows });
    board.setCheck(st.check);
    document.getElementById("tpath").innerHTML = path.length
      ? path.map((p, i) => `${i % 2 === 0 ? `${i / 2 + 1}.` : ""}<a href="#" data-i="${i}">${san(p.san)}</a>`).join(" ")
      : "Starting position";
    document.getElementById("tpath").querySelectorAll("a").forEach((a) => a.onclick = (e) => { e.preventDefault(); path = path.slice(0, +a.dataset.i + 1); load(); });
    const p = t.position;
    const yourTurn = st.turn === color;
    document.getElementById("tpos").innerHTML = `
      <div class="row" style="justify-content:space-between"><b>${t.reached ? `You reached this ${t.reached}×` : "Not reached in your games"}</b>
        <span class="small">${yourTurn ? "your move" : "opponent's move"}</span></div>
      ${p && p.wp_white != null ? `<div class="evalbar"><i style="width:${p.wp_white * 100}%"></i></div>
        <div class="small">Stockfish at depth ${p.sf_depth} says ${p.sf_mate != null ? `mate in ${Math.abs(p.sf_mate)}` : fx((p.sf_cp || 0) / 100, 2)} and plays ${san(p.sf_best_san)} (green arrow).
        ${p.pawn_top.length ? `Pawn's first instincts: ${p.pawn_top.map((c) => `${san(c.san)} ${pct(c.prob)}`).join(", ")}.` : ""}
        ${mine && mine.uci !== best ? `Blue arrow: your usual move.` : ""}</div>`
        : `<div class="small">Not evaluated yet. <a href="#" id="t-eval">Evaluate now</a></div>`}`;
    const te = document.getElementById("t-eval");
    if (te) te.onclick = async (e) => { e.preventDefault(); te.textContent = "evaluating…"; try { await post("/api/eval", { fen: st.fen }); load(); } catch (err) { toast(err.message); } };
    document.getElementById("tmoves").innerHTML = t.moves.length ? `<table>
      <tr><th>Move</th><th class="r">Games</th><th>Results</th><th class="r">Score</th>${yourTurn ? `<th class="r">Errors</th>` : ""}<th></th></tr>
      ${t.moves.map((m) => `<tr class="click" data-uci="${m.uci}"><td>${san(m.san)}</td><td class="r">${m.games}</td>
        <td>${wdl(m.wins, m.draws, m.losses)}</td><td class="r">${pct(m.score)}</td>
        ${yourTurn ? `<td class="r">${m.errors ? `<span class="c-mistake">${m.errors}</span>` : m.analysed ? "0" : "…"}</td>` : ""}
        <td>${m.is_best ? `<span class="tag win">best</span>` : ""}</td></tr>`).join("")}</table>`
      : `<div class="empty small">No games continue from here.</div>`;
    document.getElementById("tmoves").querySelectorAll("tr[data-uci]").forEach((tr) => tr.onclick = () => { path.push({ uci: tr.dataset.uci, san: "" }); load(); });
    document.getElementById("t-play").onclick = () => { location.hash = `#/play?fen=${encodeURIComponent(st.fen)}&color=${color}`; };
  }
  document.getElementById("t-back").onclick = () => { path.pop(); load(); };
  document.getElementById("t-reset").onclick = () => { path = []; load(); };
  load();
  const rep = await api(`/api/openings?${qs({ color })}`);
  document.getElementById("oreport").innerHTML = rep.length ? `${tagBar(sortTags(rep.flatMap((o) => o.tags)))}<table>
    <tr><th>Opening</th><th class="r">Games</th><th>Results</th><th class="r">Score</th><th class="r">Acc.</th><th class="r">Early errors</th><th class="r">Avg move</th><th class="r">Last played</th></tr>
    ${rep.map((o) => `<tr class="click" ${tagData(o.tags)} data-href="#/games?opening=${encodeURIComponent(o.opening)}&color=${o.user_color}">
      <td>${esc(o.opening)} <span class="small">${esc(o.eco || "")}</span> ${tagChips(o.tags)}</td><td class="r">${o.games}</td><td>${wdl(o.wins, o.draws, o.losses)}</td>
      <td class="r">${pct(o.score)}</td><td class="r">${fx(o.accuracy)}</td>
      <td class="r">${o.early_errors ? `<span class="c-mistake">${o.early_errors}</span>` : "0"}</td><td class="r">${o.avg_error_move ?? "–"}</td>
      <td class="r small">${date(o.last_played)}</td></tr>`).join("")}</table>` : `<div class="empty">No games.</div>`;
  bindGameRows();
  useTagFilter(document.getElementById("oreport"), "open-tags-" + color);
};

// ------------------------------------------------------------------ repeated mistakes
routes.mistakes = async (_, params) => {
  const minMissed = params.min || "2";
  const scope = params.scope || "opening";
  $view.innerHTML = `<h1>Repeated mistakes</h1>
    <p class="sub">Positions you keep reaching and keep getting wrong. A mistake is losing at least 10% win chance (Lichess's scale).</p>
    <div class="row" style="margin-bottom:14px">
      <label class="small">Went wrong at least <select id="m-min">${[1, 2, 3, 5].map((n) => `<option ${+minMissed === n ? "selected" : ""}>${n}</option>`).join("")}</select> times</label>
      <label class="small">Scope <select id="m-scope"><option value="opening" ${scope === "opening" ? "selected" : ""}>Openings (first 15 moves)</option><option value="all" ${scope === "all" ? "selected" : ""}>Whole game</option></select></label>
    </div><div id="mlist"><div class="empty">Loading…</div></div>`;
  const go = () => { location.hash = `#/mistakes?min=${document.getElementById("m-min").value}&scope=${document.getElementById("m-scope").value}`; };
  document.getElementById("m-min").onchange = go;
  document.getElementById("m-scope").onchange = go;
  const rows = await api(`/api/mistakes?${qs({ min_missed: minMissed, max_ply: scope === "opening" ? 30 : 0 })}`);
  document.getElementById("mlist").innerHTML = leakCards(rows);
};

// ------------------------------------------------------------------ drills
// A session is a fixed list of drill ids worked through in order (Today, game reviews, one motif...).
// Missed positions come back once at the end of the session.
const getSession = () => JSON.parse(sessionStorage.getItem("session") || "null");
const setSession = (s) => (s ? sessionStorage.setItem("session", JSON.stringify(s)) : sessionStorage.removeItem("session"));
// Where a puzzle came from: "From your game against X, Jan 5, move 12". Linked to the game once answered.
function drillSource(drill, linked) {
  if (drill.source === "saved") return "From your saved positions.";
  if (drill.source === "line" && !drill.game) return `From your saved line${drill.line_name ? ` “${esc(drill.line_name)}”` : ""}.`;
  const g = drill.game;
  const full = Number.parseInt((drill.fen || "").split(" ")[5], 10); // right for games from a set-up position too
  const move = `move ${Number.isInteger(full) ? full : Math.floor(drill.ply / 2) + 1}`;
  if (!g) return `From one of your games, ${move}.`;
  const opp = (g.user_color === "b" ? g.white : g.black) || "?";
  const opening = openingName(g.opening) ? `. ${esc(openingName(g.opening))}` : "";
  const text = `From your game against ${esc(opp)}, ${date(g.played_at)}, ${move}`;
  return linked && g.id ? `<a href="#/game/${encodeURIComponent(g.id)}?ply=${drill.ply}">${text}</a>${opening}.` : `${text}${opening}.`;
}

// The puzzle's history in plain words, instead of spaced-repetition boxes.
const NEXT_DAYS = [1, 3, 7, 16, 35, 90, 90]; // server BOX_DAYS, one step on
function drillFacts(drill) {
  const out = [];
  if (!drill.reps) out.push("New");
  else out.push(`Seen ${times(drill.reps)}${drill.box ? `, right the last ${drill.box === 1 ? "time" : `${drill.box} times`}` : ", missed last time"}`);
  if (drill.times_seen > 1) out.push(`You went wrong here in ${drill.times_seen} games`);
  if (drill.kind === "pattern") out.push("A move you can learn to see at a glance");
  else if (drill.kind === "calculation") out.push("Needs calculation");
  const d = NEXT_DAYS[Math.min(drill.box || 0, 6)];
  out.push(`Get it right and it's back in ${d === 1 ? "a day" : `${d} days`}`);
  return `${out.join(". ")}.`;
}

function startSession(title, ids) {
  if (!ids.length) { toast("Nothing to practise there right now."); return; }
  setSession({ title, ids, i: 0, first: 0, answered: 0, requeued: [] });
  location.hash = `#/drills?session=1&t=${Date.now()}`;
}

routes.drills = async (_, params) => {
  const scope = params.scope || "all";
  const kind = params.kind || "";
  const motif = params.motif || "";
  let session = params.session ? getSession() : null;
  const st = await api("/api/drills/stats");
  const filters = [
    scope === "opening" && "Openings",
    { pattern: "Pattern", calculation: "Calculation", line: "My saved lines" }[kind],
    st.motifs?.find(item => item.motif === motif)?.label,
  ].filter(Boolean);
  $view.innerHTML = `<div class="drill-head"><h1>${session ? esc(session.title) : "Puzzles"}</h1>
    ${session ? "" : `<button id="d-toggle" aria-controls="d-options" aria-expanded="false">Filters & stats${filters.length ? ` · ${esc(filters.join(" / "))}` : ""}</button>`}</div>
    ${session ? `<div class="sessbar"><div class="prog"><i id="s-prog"></i></div><span id="s-count" class="small"></span><a href="#/home" class="small">End session</a></div>` : `<div id="d-options" hidden>
    <p class="small" id="d-archive">${st.backlog === "all"
      ? `Every mistake you've ever made is in the queue. <a href="#" data-backlog="recent">Only keep recent and repeated ones</a>`
      : `Mistakes from your last ${st.recent_games} games, ones you've made more than once, ones you're already learning, and your lines and saved positions.${st.archived ? ` ${st.archived} older one-off mistakes are archived. <a href="#" data-backlog="all">Include them</a>` : ""}`}</p>
    <div class="kpis">
      <div class="kpi"><b>${st.due || 0}</b><span>due now</span></div>
      <div class="kpi"><b>${st.total || 0}</b><span>total positions</span></div>
      <div class="kpi"><b>${st.learned || 0}</b><span>learned</span></div>
      <div class="kpi"><b>${st.pattern || 0} / ${st.calculation || 0}</b><span>pattern / calculation</span></div>
    </div>
    <div class="row" style="margin-bottom:14px">
      <label class="small">Scope <select id="d-scope"><option value="all">All</option><option value="opening">Openings only</option></select></label>
      <label class="small">Kind <select id="d-kind"><option value="">All</option><option value="pattern">Pattern</option><option value="calculation">Calculation</option><option value="line">My saved lines</option></select></label>
      <label class="small">Error type <select id="d-motif"><option value="">All</option>${(st.motifs || []).map((m) => `<option value="${m.motif}">${esc(m.label)} (${m.due} due)</option>`).join("")}</select></label>
    </div></div>`}
    <div class="boardpage"><div id="dboard"></div><div id="dside" class="card"></div></div>`;
  if (!session) {
    const options = document.getElementById("d-options");
    const toggle = document.getElementById("d-toggle");
    toggle.onclick = () => {
      options.hidden = !options.hidden;
      toggle.setAttribute("aria-expanded", String(!options.hidden));
    };
    document.getElementById("d-scope").value = scope;
    document.getElementById("d-kind").value = kind;
    document.getElementById("d-motif").value = motif;
    const re = () => { location.hash = `#/drills?scope=${document.getElementById("d-scope").value}&kind=${document.getElementById("d-kind").value}&motif=${document.getElementById("d-motif").value}`; };
    ["d-scope", "d-kind", "d-motif"].forEach((id) => (document.getElementById(id).onchange = re));
  }
  $view.querySelectorAll("[data-backlog]").forEach((a) => (a.onclick = async (e) => {
    e.preventDefault();
    await post("/api/settings", { drill_backlog: a.dataset.backlog });
    routes.drills(_, params);
    pollStatus();
  }));
  const side = document.getElementById("dside");
  window.scrollTo(0, 0);
  let drill = null;
  const board = new Board(document.getElementById("dboard"), { onMove: (uci) => answer(uci, false) });

  function progress() {
    if (!session) return;
    const total = session.ids.length + session.requeued.length;
    document.getElementById("s-prog").style.width = `${(session.i / Math.max(1, total)) * 100}%`;
    document.getElementById("s-count").textContent = `${Math.min(session.i + 1, total)} of ${total}`;
  }

  async function finishSession() {
    const s = session;
    setSession(null);
    const t = await api("/api/today");
    setTeacher(null);
    const attempted = s.first + s.requeued.length;
    const missed = s.review;
    $view.innerHTML = `<section class="home-top"><div class="home-lead">
      <p class="dateline">${esc(s.title)}</p><h1>Session complete</h1>
      <p class="lede">${attempted ? `${s.first} of ${attempted} right first time.` : "No positions attempted."}
      ${s.ids.length > attempted ? `${s.ids.length - attempted} skipped.` : ""}
      ${s.requeued.length ? `${s.recovered || 0} of ${s.requeued.length} solved on the second try.` : ""}</p>
      ${missed ? `<h2>${esc(missed.label)}</h2><p>${esc(missed.advice)}</p>` : ""}
      <p class="small">${plural(t.streak.today, "exercise")} today${t.streak.days > 1 ? ` · ${t.streak.days} days in a row` : ""}</p>
      <div class="row"><a href="#/home">Back to Home</a>${missed ? `<a href="#/analysis?fen=${encodeURIComponent(missed.fen)}">Explore this position</a>` : ""}</div></div>
      ${missed ? `<figure class="lesson-board">${miniBoard(missed.fen, missed.fen.split(" ")[1], [{ uci: missed.target, color: BEST }])}<figcaption>One to remember · ${san(missed.move)}</figcaption></figure>` : ""}</section>`;
    window.scrollTo(0, 0);
    pollStatus();
  }

  let wanted = params.id ? +params.id : 0;
  async function next() {
    let q = `scope=${scope}&kind=${kind}&motif=${motif}`;
    if (session) {
      const all = [...session.ids, ...session.requeued];
      if (session.i >= all.length) return finishSession();
      q = `id=${all[session.i]}`;
      progress();
    } else if (wanted) q += `&id=${wanted}`;
    const r = await api(`/api/drills/next?${q}`);
    wanted = 0;
    drill = r.drill;
    if (!drill && session) { session.i++; setSession(session); return next(); }
    if (!drill) {
      board.set({ fen: START, legal: [], movable: null, arrows: [] });
      side.innerHTML = `<h2 class="t-subsection">Nothing due</h2><p class="small">${st.total
        ? (st.next_due ? `Next review: ${new Date(st.next_due * 1000).toLocaleString()}.` : "All caught up.")
        : "Puzzles are made from your mistakes once your games are analysed."}</p>`;
      return;
    }
    const turn = drill.fen.split(" ")[1];
    setTeacher(null); // no hints while you're solving: the teacher appears once you've answered
    board.setOrientation(turn);
    board.set({ fen: drill.fen, legal: drill.legal, movable: turn, last: null, arrows: [] });
    board.setCheck(false);
    const isLine = drill.source === "line" && !drill.game;
    side.innerHTML = `<h2 class="t-subsection">${turn === "w" ? "White" : "Black"} to move: ${isLine ? "play your line's move" : "find the best move"}</h2>
      <p class="small" id="d-src">${drillSource(drill, false)}</p>
      <p class="small d-facts">${drillFacts(drill)}</p>
      <div id="dfb"></div>
      <div class="row" id="d-actions"><button id="d-give">Show answer</button><button id="d-skip" class="ghost">Skip</button><button id="d-susp" class="ghost">Don't show again</button></div>`;
    document.getElementById("d-give").onclick = () => answer("", true);
    document.getElementById("d-skip").onclick = advance;
    document.getElementById("d-susp").onclick = async () => {
      const id = drill.id;
      await post(`/api/drills/${id}/suspend`);
      advance();
      toast("Puzzle removed. It won't come back.", 7000, { label: "Undo", run: async () => {
        try { await post(`/api/drills/${id}/unsuspend`); } catch (e) { toast(e.message); return; }
        if (!side.isConnected) { toast("Puzzle restored."); return; }
        if (session) { session.i = Math.max(0, session.i - 1); setSession(session); } else wanted = id;
        next();
      } });
    };
  }

  function advance() {
    if (session) { session.i++; setSession(session); }
    window.scrollTo(0, 0);
    next();
  }

  async function answer(uci, giveUp) {
    if (!drill) return;
    const fb = document.getElementById("dfb");
    fb.innerHTML = `<div class="small">Checking…</div>`;
    try {
      const r = await post(`/api/drills/${drill.id}/answer`, { uci, give_up: giveUp });
      const target = r.line_move && drill.source === "line" ? r.line_move : r.best;
      const arrows = [{ uci: target, color: BEST }];
      if (drill.played) arrows.push({ uci: drill.played, color: BAD, opacity: 0.6 });
      board.set({ fen: drill.fen, legal: [], movable: null, arrows, last: uci || null });
      if (session) {
        session.answered++;
        if (r.correct && session.i < session.ids.length) session.first++;
        if (r.correct && session.i >= session.ids.length) session.recovered = (session.recovered || 0) + 1;
        if (!r.correct && (!session.review || session.i >= session.ids.length)) {
          session.review = {
            fen: drill.fen, target, move: drill.source === "line" && r.line_move_san ? r.line_move_san : r.best_san,
            label: drill.motif_label || drill.line_name || "A position to revisit",
            advice: drill.motif_advice || "Replay this position and check what your opponent can do next.",
          };
        }
        if (!r.correct && !session.requeued.includes(drill.id) && session.i < session.ids.length) session.requeued.push(drill.id);
        setSession(session);
      }
      const motifNote = drill.motif_label ? `<div class="habit-note"><b>${esc(drill.motif_label)}.</b> ${esc(drill.motif_advice || "")}</div>` : "";
      const lineNote = r.line_move_san && r.line_move !== r.best ? `<div class="small">Your saved line plays ${san(r.line_move_san)}${r.line_move === uci ? "" : "; Stockfish's first choice is " + san(r.best_san)}.</div>` : "";
      fb.innerHTML = `<div class="feedback ${r.correct ? "ok" : "no"}">
        ${r.correct ? `<b>Correct.</b>${uci !== r.best && uci !== r.line_move ? ` Stockfish's first choice is ${san(r.best_san)}, but yours is just as good.` : ""}`
          : `<b>${giveUp ? "The answer is" : "Not quite. The move is"}</b> ${san(drill.source === "line" && r.line_move_san ? r.line_move_san : r.best_san)}${r.loss != null && !giveUp ? ` (your move gives up ${pct(r.loss)} win chance)` : ""}`}
        ${drill.played_san ? `<div class="small">In the game you played ${san(drill.played_san)}. Engine line: ${r.line.map(san).join(" ")}</div>` : r.line.length ? `<div class="small">Engine line: ${r.line.map(san).join(" ")}</div>` : ""}
        ${lineNote}
        ${!r.correct ? motifNote : ""}
        <div class="small">${r.correct
          ? `Comes back on ${new Date(r.next_due * 1000).toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" })}.`
          : session ? "It comes back once more at the end of this session." : "It comes back in about 10 minutes, then at growing intervals once you get it right."}</div></div>
        <div class="row"><button class="primary" id="d-next">${session && session.i + 1 >= session.ids.length + session.requeued.length ? "Finish" : "Next"}</button>
        <a href="#/play?fen=${encodeURIComponent(drill.fen)}&color=${drill.fen.split(" ")[1]}"><button>Play it out vs Pawn</button></a>
        <a href="#/analysis?fen=${encodeURIComponent(drill.fen)}"><button class="ghost">Analyse</button></a></div>`;
      document.getElementById("d-actions").style.display = "none";
      document.getElementById("d-src").innerHTML = drillSource(drill, true); // the game link, now it can't spoil the answer
      const d = drill;
      const want = d.source === "line" && r.line_move_san ? r.line_move_san : r.best_san;
      setTeacher(() => ({
        context: {
          fen: d.fen,
          played: d.played || null,
          kind: "drill",
          title: d.source === "line" && !d.game ? "A drill from the player's saved opening line" : "A drill: a position from one of the player's games where they went wrong",
          user_color: d.fen.split(" ")[1],
          note: `The drill's answer is ${want}. The player ${giveUp ? "gave up" : r.correct ? "got it right" : "got it wrong"}.${d.played ? " The move under \"played\" is what they played in the actual game." : ""}${d.motif_label ? ` The app's label for the original mistake: ${d.motif_label}.` : ""}`,
        },
        label: `Puzzle: ${d.fen.split(" ")[1] === "w" ? "White" : "Black"} to move`,
        showMove: (m) => board.setArrows([{ uci: m, color: YOURS }]),
      }));
      document.getElementById("d-next").onclick = advance;
      document.getElementById("d-next").focus({ preventScroll: true });
      pollStatus();
    } catch (e) {
      fb.innerHTML = `<div class="feedback no">${esc(e.message)}</div>`;
      board.set({ fen: drill.fen, legal: drill.legal, movable: drill.fen.split(" ")[1], last: null });
    }
  }

  next();
};

function revealCurrentMove(list) {
  const move = list.querySelector(".cur");
  if (!move) {
    list.scrollTop = 0;
    return;
  }
  const top = list.getBoundingClientRect().top + list.clientTop;
  const bottom = top + list.clientHeight;
  const bounds = move.getBoundingClientRect();
  if (bounds.top < top) list.scrollTop += bounds.top - top;
  else if (bounds.bottom > bottom) list.scrollTop += bounds.bottom - bottom;
}

// ------------------------------------------------------------------ play
// One screen, two states. Setup: the opponent strip (bots, your bots, Create a bot, the engines) and a sentence with
// the rest ("against Kowalski · you play White · blunder check off") plus New game. In a game the strip folds away
// (the opponent in the sentence opens it again) and the side panel holds the opponent, its latest line, your reply box,
// the moves with what was said next to them, and one toolbar: Hint, Take back, Flip, Resign.
const PLAY_ICONS = {
  hint: "M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.9.7 1.6 1.6 1.6 2.7V17h4v-.5c0-1.1.7-2 1.6-2.7A6 6 0 0 0 12 3Z",
  undo: "M9 14 4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11",
  flip: "M7 20V4M3 8l4-4 4 4M17 4v16M13 16l4 4 4-4",
  resign: "M5 21V4m0 0h12l-2.5 4.5L17 13H5",
};
const playIcon = (name) => `<svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="${PLAY_ICONS[name]}"/></svg>`;
const PAWN_LEVELS = { beginner: "Beginner", casual: "Casual", club: "Club", strong: "Strong", max: "Max" };
// The two engines, as opponents next to the bots. "Pawn" alone reads as the chess piece, so the UI says "Pawn engine".
const ENGINES = {
  pawn: { name: "Pawn engine", title: "Second's own engine", record: "pawn",
    about: "A 1-million-parameter model that plays by instinct, without searching. At Max it also looks two moves ahead." },
  sf: { name: "Stockfish", title: "The classic engine, at your depth", record: "stockfish",
    about: "Depth is how far ahead it looks: 1–4 sees only short tactics, 8–12 is strong, 16 and up is far beyond any human." },
};

routes.play = async (_, params) => {
  const saved = JSON.parse(localStorage.getItem("play") || "null");
  const fresh = params.fen ? { start_fen: params.fen, moves: [], color: params.color || "w", level: params.level || saved?.level || "club", over: false } : null;
  // No game yet: start on the bots (the first one until you pick another), not on an engine.
  let g = fresh || saved || { start_fen: null, moves: [], color: "w", level: `bot:${localStorage.getItem("play-bot") || ""}`, over: false };
  g.chat ||= [];
  g.gid ||= Date.now();
  const colorPref = fresh ? fresh.color : localStorage.getItem("play-color") || g.color || "w";
  $view.innerHTML = `<header class="play-head">
      <h1>Play</h1>
      <p class="play-setup" id="p-setup">
        <span class="ps-part">against <button type="button" class="ps-opt" id="p-opp" aria-expanded="false" aria-controls="p-strip"><span id="p-opp-name">…</span><svg class="ps-chev" viewBox="0 0 10 10" aria-hidden="true"><path d="M1.5 3.5 5 7l3.5-3.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></button><span id="p-level-l" hidden> at <select class="ps-opt" id="p-level" aria-label="Pawn engine's level">
          ${Object.entries(PAWN_LEVELS).map(([k, v]) => `<option value="${k}">${v}${k === "strong" ? " (pure instinct)" : k === "max" ? " (looks ahead)" : ""}</option>`).join("")}</select></span><span id="p-depth-l" hidden> at depth <select class="ps-opt" id="p-depth" aria-label="Stockfish depth" title="How many moves ahead Stockfish searches (half-moves)">
          ${[1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 18, 20].map((d) => `<option value="${d}">${d}</option>`).join("")}</select></span></span>
        <span class="ps-sep" aria-hidden="true">·</span>
        <span class="ps-part">you play <select class="ps-opt" id="p-color" aria-label="Your colour"><option value="w">White</option><option value="b">Black</option><option value="r">a random colour</option></select></span>
        <span class="ps-sep" aria-hidden="true">·</span>
        <span class="ps-part" title="Stop and check before your move is played">blunder check <select class="ps-opt" id="p-check" aria-label="Blunder check">
          <option value="off">off</option><option value="ask">on every move</option><option value="warn">before a blunder</option></select></span>
      </p>
      <div class="play-start">
        <details class="play-fen" id="p-fen-d"><summary>From a position…</summary>
          <label class="play-fen-pop"><span class="small">Start from this position (FEN). Empty starts from the beginning.</span><input id="p-fen" placeholder="rnbqkbnr/pppppppp/8/… w KQkq - 0 1" autocomplete="off" spellcheck="false"></label></details>
        <button class="primary" id="p-new">New game</button>
      </div>
    </header>
    <div class="play-strip" id="p-strip" role="group" aria-label="Choose your opponent" hidden><div class="ps-list" id="p-bots-grid">${'<span class="bot-card skel" aria-hidden="true"></span>'.repeat(5)}</div></div>
    <div class="boardpage play-page">
      <div class="play-board">
        <div class="player" id="p-top"></div>
        <div id="pboard"></div>
        <div class="player" id="p-bottom"></div>
        <div class="evalrow pending" id="p-evalrow" title="Winning chances according to Stockfish (or the Pawn engine when Stockfish isn't installed)">
          <div class="evalbar" role="meter" aria-label="White's winning chances" aria-valuemin="0" aria-valuemax="100" id="p-evalbar"><i id="p-eval"></i></div>
          <span class="eval-v" id="p-eval-v"></span>
        </div>
      </div>
      <section class="play-panel" id="p-panel" aria-label="This game">
        <header class="pp-head" id="p-head"></header>
        <div class="pp-say" id="p-say" hidden>
          <p class="bot-balloon" id="bc-balloon" aria-live="polite"></p>
          <div class="bot-typing small" id="bc-typing" hidden></div>
        </div>
        <form class="bot-input" id="bc-form" hidden><input id="bc-in" maxlength="500" autocomplete="off"><button id="bc-send">Send</button></form>
        <div class="pp-status"><span id="p-status" role="status"></span></div>
        <div id="p-confirm"></div>
        <div id="p-hints" class="small"></div>
        <div class="pp-moves" id="p-moves-wrap" tabindex="-1">
          <table class="play-moves"><caption class="sr-only">Moves, and what was said at the board</caption>
            <thead><tr><th scope="col" class="n"><span class="sr-only">Move number</span></th><th scope="col">White</th><th scope="col">Black</th><th scope="col" class="said-h">Said</th></tr></thead>
            <tbody id="p-moves"></tbody></table>
        </div>
        <div class="pp-tools" id="p-tools" role="toolbar" aria-label="Game controls">
          <button type="button" id="p-hint">${playIcon("hint")}<span>Hint</span></button>
          <button type="button" id="p-undo">${playIcon("undo")}<span>Take back</span></button>
          <button type="button" id="p-flip" title="Flip the board (F)">${playIcon("flip")}<span>Flip</span></button>
          <button type="button" id="p-resign">${playIcon("resign")}<span>Resign</span></button>
          <div class="pp-resign-ask" id="p-resign-ask" role="group" aria-label="Resign this game?" hidden>
            <span>Resign this game?</span><button type="button" class="danger" id="p-resign-yes">Yes, resign</button><button type="button" class="ghost" id="p-resign-no">Keep playing</button>
          </div>
        </div>
      </section>
    </div>`;
  const levelSel = document.getElementById("p-level");
  const depthSel = document.getElementById("p-depth");
  const colorSel = document.getElementById("p-color");
  const strip = document.getElementById("p-strip");
  const panel = document.getElementById("p-panel");
  // g.level is a Pawn level ("club"), "sf:<depth>" for Stockfish or "bot:<id>" for a bot.
  const isSf = (lv) => String(lv).startsWith("sf:");
  const isBot = (lv) => String(lv).startsWith("bot:");
  let botList = [], botChat = null, engineRecords = {}; // from /api/bots, once it answers
  let opp = isSf(g.level) ? "sf" : isBot(g.level) ? "bot" : "pawn";
  let botId = isBot(g.level) && g.level.length > 4 ? g.level.slice(4) : localStorage.getItem("play-bot") || "";
  const botOf = (lv) => (isBot(lv) ? botList.find((b) => b.id === lv.slice(4)) || null : null);
  const botName = (lv) => botOf(lv)?.name || "The bot";
  const engineOf = (lv) => (isSf(lv) ? "sf" : isBot(lv) ? null : "pawn");
  const shortName = (lv) => (isBot(lv) ? botName(lv) : ENGINES[engineOf(lv)].name);
  const opponentName = (lv) => (isSf(lv) ? `Stockfish at depth ${lv.slice(3)}`
    : isBot(lv) ? `${botName(lv)}, a bot${botOf(lv) ? ` rated about ${botOf(lv).rating}` : ""}` : `Pawn, Second's own engine (level ${lv})`);
  const chosenLevel = () => (opp === "sf" ? `sf:${depthSel.value}` : opp === "bot" ? `bot:${botId || botList[0]?.id || ""}` : levelSel.value);
  levelSel.value = isSf(g.level) || isBot(g.level) ? localStorage.getItem("play-pawn-level") || "club" : g.level;
  if (!levelSel.value) levelSel.value = "club";
  depthSel.value = isSf(g.level) ? g.level.slice(3) : localStorage.getItem("play-sf-depth") || "4";
  if (!depthSel.value) depthSel.value = "4";
  colorSel.value = ["w", "b", "r"].includes(colorPref) ? colorPref : "w";
  colorSel.onchange = () => localStorage.setItem("play-color", colorSel.value);
  const checkSel = document.getElementById("p-check");
  checkSel.value = localStorage.getItem("bcheck") || "off";
  checkSel.onchange = () => localStorage.setItem("bcheck", checkSel.value);
  let state = null;
  let busy = false;
  // The board draws its own material rows unless told not to; here the player strips carry them.
  const board = new Board(document.getElementById("pboard"), { orientation: g.color, material: false, onMove: (uci) => userMove(uci) });
  // Before the server answers: the position as it was last time (or the start), never an empty board.
  board.set({ fen: g.fen || g.start_fen || START, legal: [], movable: null, last: g.moves[g.moves.length - 1] || null, arrows: [] });
  const save = () => localStorage.setItem("play", JSON.stringify(g));
  let view = null; // { ply, fen } while looking at an earlier move; null = the live game
  const inGame = () => g.moves.length > 0 && !g.over;
  setTeacher(() => {
    if (!state) return null;
    const n = view ? view.ply : state.san.length;
    const startBlack = (g.start_fen || START).split(" ")[1] === "b";
    const startNo = +((g.start_fen || START).split(" ")[5] || 1);
    const ply = n - 1 + (startBlack ? 1 : 0); // index of the last move counted from White's move
    const last = n ? `After ${startNo + Math.floor(ply / 2)}${ply % 2 ? "..." : "."}${san(state.san[n - 1])}` : "Starting position";
    return {
      context: {
        fen: view ? view.fen : state.fen,
        start_fen: g.start_fen || null,
        moves: state.moves.slice(0, n),
        kind: "play",
        title: `A practice game against ${opponentName(g.level)}, playing ${g.color === "w" ? "White" : "Black"}`,
        user_color: g.color,
      },
      label: last,
      showMove: (uci) => board.setArrows([{ uci, color: YOURS }]),
    };
  });

  // ---- the setup sentence and the opponent strip
  function setStrip(open) {
    strip.hidden = !open;
    document.getElementById("p-opp").setAttribute("aria-expanded", String(open));
  }
  function renderSetup() {
    document.getElementById("p-opp-name").textContent = opp === "bot" ? (botList.find((b) => b.id === botId)?.name || (botList.length ? "a bot" : "…")) : ENGINES[opp].name;
    document.getElementById("p-level-l").hidden = opp !== "pawn";
    document.getElementById("p-depth-l").hidden = opp !== "sf";
  }
  // Bring the chosen card into the middle of the strip (sideways only: the page itself doesn't move).
  function revealChosen() {
    const list = strip.querySelector(".bot-grid"), card = strip.querySelector('.bot-card[aria-pressed="true"]');
    if (!list || !card || strip.hidden) return;
    const cardBox = card.getBoundingClientRect(), listBox = list.getBoundingClientRect();
    list.scrollLeft += cardBox.left - listBox.left - (listBox.width - cardBox.width) / 2;
  }
  document.getElementById("p-opp").onclick = () => {
    setStrip(strip.hidden);
    revealChosen();
  };

  function engineCards() {
    return Object.entries(ENGINES).map(([key, e]) => Bots.engineCard({ key, ...e,
      rating: key === "sf" ? `depth ${depthSel.value}` : PAWN_LEVELS[levelSel.value] || "", record: engineRecords[e.record] || null }, opp === key, esc)).join("");
  }
  function renderPicker() {
    const grid = document.getElementById("p-bots-grid");
    if (!grid || botChat === null) return;
    grid.innerHTML = Bots.picker(botList, opp === "bot" ? botId : null, esc, engineCards());
  }
  strip.addEventListener("click", (e) => {
    const more = e.target.closest(".bot-more");
    if (more) {
      const bot = botList.find((b) => b.id === more.dataset.more);
      if (bot) Bots.cardMenu(more, bot, { api, esc, toast, onDeleted: botDeleted });
      return;
    }
    const card = e.target.closest(".bot-card");
    if (!card || card.classList.contains("skel")) return;
    if (card.dataset.opp) opp = card.dataset.opp;
    else {
      opp = "bot";
      botId = card.dataset.bot;
      localStorage.setItem("play-bot", botId);
    }
    changeLevel();
    if (inGame()) setStrip(false); // mid-game: a new opponent applies from its next move
  });
  Bots.dropBrokenPortraits(strip);
  Bots.dropBrokenPortraits(panel);
  Bots.dropBrokenPortraits(document.getElementById("p-top"));
  Bots.dropBrokenPortraits(document.getElementById("p-bottom"));
  // Your record against a bot, fetched again after a game against it is saved. Engines come with /api/bots.
  async function refreshRecord(level) {
    try {
      if (isBot(level)) {
        const r = await api(`/api/bots/${encodeURIComponent(level.slice(4))}/record`);
        const bot = botList.find((b) => b.id === r.bot);
        if (bot) bot.record = r.record;
      } else engineRecords = (await api("/api/bots")).engines || engineRecords;
      renderPicker();
      renderPanel();
    } catch { /* the record shows up next time */ }
  }
  function botDeleted(id) {
    botList = botList.filter((b) => b.id !== id);
    if (botId === id) {
      botId = botList[0]?.id || "";
      localStorage.setItem("play-bot", botId);
      if (opp === "bot") changeLevel();
    }
    renderPicker();
  }

  // ---- the player strips: who sits on each side, what they've captured, whose move it is
  function playerHTML(color, fen) {
    const m = material(parseFen(fen).map, g.start_fen ? parseFen(g.start_fen).map : null); // a set-up start isn't a full set
    const enemy = color === "w" ? "b" : "w";
    const names = { p: "pawn", n: "knight", b: "bishop", r: "rook", q: "queen" };
    const took = ["p", "n", "b", "r", "q"].filter((t) => m.took[color][t]);
    const caps = took.map((t) => `<span class="mat-group">${`<img src="/static/pieces/${enemy}${t.toUpperCase()}.svg" alt="">`.repeat(m.took[color][t])}</span>`).join("");
    const lead = color === "w" ? m.diff : -m.diff;
    const side = color === "w" ? "White" : "Black";
    const capText = took.map((t) => `${m.took[color][t]} ${names[t]}${m.took[color][t] > 1 ? "s" : ""}`).join(", ");
    const mine = color === g.color;
    const bot = mine ? null : botOf(g.level);
    const av = mine ? `<span class="pl-side ${color}" aria-hidden="true"></span>`
      : bot ? Bots.avatar(bot, esc, 28) : Bots.engineAvatar(engineOf(g.level), 28);
    const name = mine ? "You" : shortName(g.level);
    const rating = !mine && bot ? `<span class="pl-rating" title="Approximate rating">${bot.rating}</span>` : "";
    const live = state && !state.over && !g.over && !view;
    const chip = live && state.turn === color ? (mine ? `<span class="turn-chip">Your move</span>` : `<span class="pl-thinking">thinking…</span>`) : "";
    return `${av}<b class="pl-name">${esc(name)}</b>${rating}<span class="pl-color">${side}</span>
      <span class="pl-caps" title="${side} has captured ${capText || "nothing"}${lead > 0 ? `, and is ${lead} up` : ""}">${caps}${lead > 0 ? `<span class="mat-lead">+${lead}</span>` : ""}</span>${chip}`;
  }
  function renderPlayers(fen) {
    const top = board.orientation === "w" ? "b" : "w";
    document.getElementById("p-top").innerHTML = playerHTML(top, fen);
    document.getElementById("p-bottom").innerHTML = playerHTML(board.orientation, fen);
  }
  function renderEval(s) {
    const w = s.sf_wp_white ?? s.pawn_wp_white;
    const row = document.getElementById("p-evalrow");
    if (w == null) return;
    row.classList.remove("pending");
    const p = Math.round(w * 100);
    document.getElementById("p-eval").style.width = `${p}%`;
    const bar = document.getElementById("p-evalbar");
    bar.setAttribute("aria-valuenow", String(p));
    const text = Math.abs(p - 50) <= 2 ? "About even" : p > 50 ? `White ${p}%` : `Black ${100 - p}%`;
    bar.setAttribute("aria-valuetext", `${text} (White's winning chances ${p}%)`);
    document.getElementById("p-eval-v").textContent = text;
  }

  // ---- the moves, with what was said logged next to the move it was said on
  function renderMoves() {
    const ml = document.getElementById("p-moves");
    const startBlack = (g.start_fen || START).split(" ")[1] === "b";
    const startNo = +((g.start_fen || START).split(" ")[5] || 1);
    const sanList = state ? state.san : [];
    const sans = startBlack ? ["…", ...sanList] : sanList;
    const off = startBlack ? 1 : 0; // sans[i] is the move after ply i - off + 1
    const rows = Math.max(Math.ceil(sans.length / 2), g.chat.length ? 1 : 0);
    // A line said after ply p sits on the row of move p (p = 0, before any move, on the first row).
    const said = Array.from({ length: rows }, () => []);
    const bot = botOf(g.level);
    for (const m of g.chat) {
      const p = Number.isInteger(m.ply) ? m.ply : 0;
      const r = p ? Math.floor((p - 1 + off) / 2) : 0;
      said[Math.min(Math.max(r, 0), rows - 1)]?.push(m);
    }
    const cell = (i) => (i >= sans.length ? `<td></td>` : sans[i] === "…" ? `<td class="mv-dots">…</td>`
      : `<td><button type="button" class="mv" data-ply="${i - off + 1}">${san(sans[i])}</button></td>`);
    const line = (m) => `<div class="said ${m.who === "you" ? "you" : "bot"}"><span class="said-who">${m.who === "you" ? "You" : esc(bot?.name || "Bot")}</span><span class="bot-msg ${m.who === "you" ? "you" : "bot"}">${esc(m.text)}</span></div>`;
    let html = "";
    for (let r = 0; r < rows; r++) {
      html += `<tr><th scope="row" class="n">${startNo + r}</th>${cell(2 * r)}${cell(2 * r + 1)}<td class="said-c">${said[r].map(line).join("")}</td></tr>`;
    }
    ml.innerHTML = html || `<tr class="empty-row"><td colspan="4">${g.moves.length ? "" : opp === "bot" || isBot(g.level)
      ? "Press New game to start. What you and the bot say shows up here, next to the move it was said on." : "Press New game to start. Your moves show up here."}</td></tr>`;
    panel.classList.toggle("has-said", g.chat.length > 0);
    markPly(view ? view.ply : state ? state.moves.length : 0);
    const wrap = document.getElementById("p-moves-wrap");
    if (view) revealCurrentMove(wrap);
    else wrap.scrollTop = wrap.scrollHeight;
  }

  function markPly(ply) {
    document.querySelectorAll("#p-moves .mv[data-ply]").forEach((el) => {
      const cur = +el.dataset.ply === ply;
      el.classList.toggle("cur", cur);
      if (cur) el.setAttribute("aria-current", "step"); else el.removeAttribute("aria-current");
    });
  }

  function renderTools() {
    const live = !!state && !state.over && !g.over;
    document.getElementById("p-hint").disabled = !live;
    document.getElementById("p-resign").disabled = !live || !g.moves.length;
    document.getElementById("p-undo").disabled = !g.moves.length || (g.over && !!g.savedId);
    if (!live) askResign(false);
  }

  function render(s) {
    state = s;
    view = null;
    g.moves = s.moves;
    g.fen = s.fen;
    save();
    board.set({ fen: s.fen, legal: s.over || busy ? [] : s.legal, movable: s.over ? null : g.color, last: s.moves[s.moves.length - 1] || null, arrows: [] });
    board.setCheck(s.check);
    renderEval(s);
    renderPlayers(s.fen);
    renderMoves();
    let status = s.over ? `Game over: ${s.result} (${s.reason})` : s.turn === g.color ? "Your move" : `${shortName(g.level)} is thinking…`;
    if (g.over && !s.over) status = `Game over: ${g.overText || "resigned"}`;
    document.getElementById("p-status").textContent = status;
    if (g.over && g.savedId) addReviewLink();
    renderTools();
    if (s.over && !g.over) finish(s.result);
  }
  function addReviewLink() {
    const st = document.getElementById("p-status");
    if (!st.querySelector("a")) st.insertAdjacentHTML("beforeend", `. <a href="#/game/${encodeURIComponent(g.savedId)}">Review this game</a>`);
  }

  // Look at an earlier position (read-only). The last move returns to the game.
  let viewSeq = 0;
  async function goPly(ply) {
    if (!state || busy) return;
    ply = Math.max(0, Math.min(ply, state.moves.length));
    const seq = ++viewSeq;
    if (ply === state.moves.length) {
      render(state);
      return;
    }
    let s;
    try {
      s = await post("/api/play", { start_fen: g.start_fen, moves: state.moves.slice(0, ply), level: g.level, engine_move: false, evaluate: true });
    } catch (e) { return toast(e.message); }
    if (seq !== viewSeq) return;
    view = { ply, fen: s.fen };
    board.set({ fen: s.fen, legal: [], movable: null, last: ply ? state.moves[ply - 1] : null, arrows: [] });
    board.setCheck(s.check);
    renderEval(s);
    renderPlayers(s.fen);
    markPly(ply);
    revealCurrentMove(document.getElementById("p-moves-wrap"));
    document.getElementById("p-status").innerHTML = `Looking at an earlier move. <a href="#" id="p-live">Back to the game</a> <span class="small">(← → to step)</span>`;
    document.getElementById("p-live").onclick = (e) => { e.preventDefault(); goPly(state.moves.length); };
  }
  document.getElementById("p-moves").onclick = (e) => {
    const m = e.target.closest(".mv[data-ply]");
    if (m) goPly(+m.dataset.ply);
  };
  const flip = () => {
    board.flip();
    renderPlayers(view ? view.fen : state?.fen || g.fen || g.start_fen || START);
  };
  const key = (e) => {
    if (!state || e.target.closest("input, textarea, select, dialog") || document.querySelector("dialog[open]")) return; // not behind a dialog
    if (e.key === "Escape" && !document.getElementById("p-resign-ask").hidden) { askResign(false); e.preventDefault(); return; }
    const cur = view ? view.ply : state.moves.length;
    if (e.key === "ArrowLeft") goPly(cur - 1);
    else if (e.key === "ArrowRight") goPly(cur + 1);
    else if (e.key === "Home") goPly(0);
    else if (e.key === "End") goPly(state.moves.length);
    else if (e.key.toLowerCase() === "f" && !e.ctrlKey && !e.metaKey && !e.altKey) flip();
    else return;
    e.preventDefault();
  };
  window.addEventListener("keydown", key);
  cleanup = () => { window.removeEventListener("keydown", key); board.destroy(); };

  async function finish(result, text) {
    g.over = true;
    g.overText = text;
    g.result = result;
    save();
    renderTools();
    renderPlayers(state.fen);
    const game = g;
    try {
      const r = await post("/api/play/save", { start_fen: g.start_fen, moves: g.moves, color: g.color, level: g.level, result });
      if (r.saved && g === game) {
        g.savedId = r.id;
        save();
        addReviewLink();
        renderTools();
      }
    } catch (e) { toast(e.message); }
    // After the save, so the bot's last word and your record both count this game.
    if (isBot(game.level) && g === game) botSay(Bots.endEvent(result, game.color, text === "you resigned"), null, result);
    refreshRecord(game.level);
  }

  let syncSeq = 0;
  async function sync(engine) {
    if (!board.el.isConnected) return false;
    const seq = ++syncSeq;
    const game = g;
    busy = engine;
    if (engine && state) {
      document.getElementById("p-status").textContent = `${shortName(g.level)} is thinking…`;
    }
    const s = await post("/api/play", { start_fen: g.start_fen, moves: g.moves, level: g.level, engine_move: engine, evaluate: true });
    if (seq !== syncSeq || game !== g || !board.el.isConnected) return false;
    busy = false;
    render(s);
    return true;
  }

  // Blunder check: pause before the move is played. Resolves true to play it, false to take it back.
  function confirmBox(html, buttons) {
    const box = document.getElementById("p-confirm");
    return new Promise((resolve) => {
      box.innerHTML = `<div class="feedback check">${html}<div class="row" style="margin-top:8px">${buttons.map((b, i) => `<button data-i="${i}" class="${i === 0 ? "primary" : ""}">${b[0]}</button>`).join("")}</div></div>`;
      box.querySelectorAll("button").forEach((btn) => (btn.onclick = () => {
        const [, val] = buttons[+btn.dataset.i];
        if (val === "why") return;
        box.innerHTML = "";
        resolve(val);
      }));
    });
  }

  async function blunderCheck(uci) {
    const mode = checkSel.value;
    if (mode === "ask") {
      return confirmBox(`<b>Before you play it:</b> after this move, what are your opponent's checks, captures and threats? Is the piece you moved safe?`,
        [["Play it", true], ["Take it back", false]]);
    }
    if (mode === "warn") {
      document.getElementById("p-confirm").innerHTML = `<div class="small">Checking your move…</div>`;
      let r;
      try { r = await post("/api/check-move", { fen: state.fen, uci }); } catch { document.getElementById("p-confirm").innerHTML = ""; return true; }
      document.getElementById("p-confirm").innerHTML = "";
      if (r.loss < 0.10) return true;
      const p = confirmBox(`<b>Careful: this move gives up ${pct(r.loss)} of your winning chances.</b> Look again: what does your opponent have after it?
        <div id="p-why" class="small"></div>`, [["Take it back", false], ["Show me why", "why"], ["Play it anyway", true]]);
      document.querySelector('#p-confirm [data-i="1"]').onclick = () => {
        board.setArrows(r.reply ? [{ uci: r.reply.uci, color: BAD }] : []);
        document.getElementById("p-why").innerHTML = r.reply ? `Your opponent answers ${san(r.reply.san)}${r.reply_line.length > 1 ? `, and the line goes ${r.reply_line.slice(1).map(san).join(" ")}` : ""}.` : "";
      };
      return p;
    }
    return true;
  }

  async function userMove(uci) {
    if (g.over) return;
    if (checkSel.value !== "off") {
      const ok = await blunderCheck(uci);
      if (!ok) { render(state); return; }
    }
    g.moves = [...g.moves, uci];
    document.getElementById("p-hints").textContent = "";
    const before = state;
    try {
      if (!await sync(false)) return;
      const mine = state;
      if (!state.over) await sync(true);
      if (isBot(g.level) && !state.over && !g.over) botReact(before, mine, state === mine ? null : state);
    } catch (e) { toast(e.message); g.moves.pop(); sync(false); }
  }

  async function newGame(color) {
    if (color === "r") color = Math.random() < 0.5 ? "w" : "b";
    const fen = document.getElementById("p-fen").value.trim() || null;
    g = { start_fen: fen, moves: [], color, level: chosenLevel(), over: false, chat: [], gid: Date.now(), botMoves: 0, lastAuto: -9 };
    const game = g;
    board.el.inert = true;
    board.setOrientation(color);
    askResign(false);
    document.getElementById("p-hints").textContent = "";
    document.getElementById("p-confirm").innerHTML = "";
    setStrip(false);
    renderPanel();
    try {
      if (!await sync(false)) return;
      if (state.turn !== color && !state.over && !await sync(true)) return;
      if (isBot(g.level)) botSay("greet");
    } catch (e) { toast(e.message); }
    finally { if (g === game) board.el.inert = false; }
  }

  // ---- the side panel: the opponent, its latest line in a balloon, and your reply box (bots only)
  let chatPending = 0;
  function renderPanel() {
    const bot = botOf(g.level);
    const eng = bot ? null : engineOf(g.level);
    const head = document.getElementById("p-head");
    if (!bot && !eng) { // a bot, before /api/bots says which: a quiet placeholder, no layout jump
      head.dataset.who = "";
      head.className = "pp-head";
      head.innerHTML = `${Bots.engineAvatar(null, 64)}<div class="pp-who"><b class="skel-text">Loading…</b><span class="bot-chat-rec" id="bc-record"></span></div>`;
      document.getElementById("p-say").hidden = document.getElementById("bc-form").hidden = true;
      renderMoves();
      return;
    }
    panel.classList.toggle("bot-chat", !!bot);
    panel.style.setProperty("--bot", bot ? bot.color : "var(--accent)");
    panel.setAttribute("aria-label", bot ? `Chat with ${bot.name}` : "This game");
    head.className = bot ? "pp-head bot-chat-head" : "pp-head";
    const rec = bot ? bot.record : engineRecords[ENGINES[eng].record];
    const name = bot ? bot.name : ENGINES[eng].name;
    if (head.dataset.who !== (bot ? `bot:${bot.id}` : eng)) {
      head.dataset.who = bot ? `bot:${bot.id}` : eng;
      head.innerHTML = `${bot ? Bots.avatar(bot, esc, 64) : Bots.engineAvatar(eng, 64)}
        <div class="pp-who"><b>${esc(name)}</b>
          <span class="pp-title">${bot ? `${esc(bot.title)}${bot.title ? " · " : ""}about ${bot.rating}` : esc(ENGINES[eng].title)}</span>
          <span class="pp-about">${esc(bot ? bot.tagline : ENGINES[eng].about)}</span>
          <span class="bot-chat-rec" id="bc-record"></span></div>
        ${bot ? `<span class="bot-offline small" id="bc-offline" hidden>offline lines</span>` : ""}`;
      const input = document.getElementById("bc-in");
      input.placeholder = bot ? `Say something to ${bot.name}…` : "";
      input.setAttribute("aria-label", bot ? `Message to ${bot.name}` : "Message");
    }
    const recEl = document.getElementById("bc-record");
    recEl.textContent = rec ? Bots.recordLine(rec, name) : "";
    recEl.title = rec ? Bots.recordTitle(rec) : "";
    document.getElementById("p-say").hidden = !bot;
    document.getElementById("bc-form").hidden = !bot;
    if (bot) {
      const last = [...g.chat].reverse().find((m) => m.who === "bot");
      const balloon = document.getElementById("bc-balloon");
      balloon.textContent = last ? last.text : inGame() ? "…" : "Start a game and say hello.";
      balloon.classList.toggle("quiet", !last);
      const typing = document.getElementById("bc-typing");
      typing.hidden = !chatPending;
      typing.textContent = `${bot.name} is typing…`;
      document.getElementById("bc-in").disabled = document.getElementById("bc-send").disabled = chatPending > 0;
      const offline = document.getElementById("bc-offline");
      offline.hidden = last ? last.source !== "canned" : !botChat || botChat.llm;
      offline.title = (last?.note || botChat?.reason || "The bot is using its own lines: no chat model is available.");
    }
    renderMoves();
  }
  document.getElementById("bc-form").onsubmit = (e) => {
    e.preventDefault();
    const input = document.getElementById("bc-in");
    const text = input.value.trim();
    if (!text || chatPending) return;
    input.value = "";
    botSay("chat", text);
  };
  const renderChat = renderPanel;

  // Fire-and-forget: the reply renders when it comes, unless a new game started in the meantime.
  async function botSay(event, message = null, result = null) {
    const bot = isBot(g.level) ? g.level.slice(4) : null;
    if (!bot) return;
    const game = g, history = (g.chat || []).slice(-8).map((m) => ({ who: m.who, text: m.text.slice(0, 300) }));
    const ply = g.moves.length; // the move it's said on (0: before the first move)
    if (event === "chat") { g.chat.push({ who: "you", text: message, ply }); save(); }
    chatPending++;
    renderChat();
    let r = null;
    try {
      r = await post("/api/bots/say", { bot, event, message: message || null, fen: state?.fen || null, start_fen: g.start_fen,
        moves: g.moves, user_color: g.color, history, result: result || (g.over ? g.result || null : null) });
    } catch { /* the chat never gets in the way of the game */ }
    chatPending--;
    if (g === game && r?.text) {
      g.chat.push({ who: "bot", text: r.text, source: r.source, note: r.note || null, ply });
      save();
    }
    if (g === game) renderChat();
  }

  // After your move and the bot's reply: at most one automatic line per two bot moves, unless it's urgent.
  function botReact(before, mine, theirs) {
    if (theirs) g.botMoves = (g.botMoves || 0) + 1;
    const events = Bots.moveEvents(before, mine, theirs, g.color);
    const free = (g.botMoves || 0) - (g.lastAuto ?? -9) >= 2;
    const pick = events.find((e) => e.urgent || free);
    if (!pick) return;
    g.lastAuto = g.botMoves || 0;
    save();
    botSay(pick.event);
  }

  api("/api/bots").then((d) => {
    botList = d.bots || [];
    botChat = d.chat || null;
    engineRecords = d.engines || {};
    if (!document.getElementById("p-bots-grid")) return; // left the page
    // #/play?bot=<id>: just saved or imported in the designer. Choose it, like a click on its card.
    const asked = params.bot && botList.some((b) => b.id === params.bot) ? params.bot : null;
    if (asked) {
      botId = asked;
      opp = "bot";
      localStorage.setItem("play-bot", botId);
      setStrip(true);
      history.replaceState(null, "", "#/play");
    }
    if (!botList.some((b) => b.id === botId)) botId = botList[0]?.id || "";
    // A bot chosen before its id was known (no game yet), or one that is gone: settle on a real one.
    if (opp === "bot" && g.level !== `bot:${botId}` && (asked || !inGame() || !botOf(g.level))) changeLevel();
    renderSetup();
    renderPicker();
    renderPanel();
    if (state) render(state);
    revealChosen();
  }).catch(() => {
    botChat = { llm: false, reason: "Couldn't load the bots." };
    const grid = document.getElementById("p-bots-grid");
    if (grid) grid.innerHTML = `<p class="small c-blunder">Couldn't load the bots. ${Bots.picker([], null, esc, engineCards())}</p>`;
  });

  // Changing the opponent or its strength applies from the next engine move.
  function changeLevel() {
    localStorage.setItem("play-pawn-level", levelSel.value);
    localStorage.setItem("play-sf-depth", depthSel.value);
    g.level = chosenLevel();
    save();
    renderSetup();
    renderPicker();
    renderPanel();
    if (state) render(state);
  }
  levelSel.onchange = changeLevel;
  depthSel.onchange = changeLevel;
  document.getElementById("p-new").onclick = () => newGame(colorSel.value);
  document.getElementById("p-flip").onclick = flip;
  document.getElementById("p-undo").onclick = async () => {
    if (g.over && g.savedId) return toast("This game is finished. Start a new one.");
    // Take back to the last position where it's your move.
    const mv = [...g.moves];
    do { mv.pop(); } while (mv.length && (mv.length % 2 === 0) !== ((g.start_fen || START).split(" ")[1] === g.color));
    g.moves = mv;
    g.over = false;
    await sync(false);
  };
  // Resign takes two steps, in place: the toolbar asks "Resign this game?" (no browser dialog).
  function askResign(open) {
    const ask = document.getElementById("p-resign-ask");
    if (!ask || ask.hidden === !open) return;
    ask.hidden = !open;
    document.getElementById("p-tools").classList.toggle("asking", open);
    if (open) document.getElementById("p-resign-no").focus();
  }
  document.getElementById("p-resign").onclick = () => {
    if (g.over || !g.moves.length) return;
    askResign(true);
  };
  document.getElementById("p-resign-no").onclick = () => {
    askResign(false);
    document.getElementById("p-resign").focus();
  };
  document.getElementById("p-resign-yes").onclick = () => {
    askResign(false);
    if (g.over || !g.moves.length) return;
    finish(g.color === "w" ? "0-1" : "1-0", "you resigned");
    render(state);
  };
  document.getElementById("p-hint").onclick = async () => {
    if (!state || state.over) return;
    if (view) render(state);
    const box = document.getElementById("p-hints");
    box.textContent = "Asking Stockfish…";
    try {
      const h = await post("/api/hint", { fen: state.fen });
      const top = h.best[0];
      const arrows = h.best.filter((m) => m.loss < 0.03).map((m, i) => ({ uci: m.uci, color: BEST, opacity: i ? 0.45 : 0.9 }));
      const p = h.pawn[0];
      if (p && !arrows.some((a) => a.uci === p.uci)) arrows.push({ uci: p.uci, color: p.verdict === "good" ? YOURS : BAD, opacity: 0.55 });
      board.setArrows(arrows);
      const alts = h.best.slice(1).filter((m) => m.loss < 0.03);
      box.innerHTML = `Stockfish plays ${san(top.san)} (${esc(top.score)})${alts.length ? `; ${alts.map((m) => san(m.san)).join(" and ")} ${alts.length > 1 ? "are" : "is"} about as good` : ""}.<br>
        The Pawn engine's first instinct is ${san(p.san)} (${pct(p.prob)} likely)${p.verdict === "good" ? ", which is fine here."
          : `, which ${p.verdict === "mistake" ? "is a mistake" : "is dubious"}: it gives up ${pct(p.loss)} win chance (${esc(p.score)}).`}`;
    } catch (e) { box.textContent = e.message; }
  };

  // "From a position…": a small popover under the link; it says when a position is set, and closes on a click outside.
  const fenBox = document.getElementById("p-fen-d");
  function fenLabel() {
    fenBox.querySelector("summary").textContent = document.getElementById("p-fen").value.trim() ? "From your position" : "From a position…";
  }
  document.getElementById("p-fen").oninput = fenLabel;
  document.getElementById("p-fen").onkeydown = (e) => {
    if (e.key === "Enter") { e.preventDefault(); fenBox.open = false; document.getElementById("p-new").focus(); }
    if (e.key === "Escape") { fenBox.open = false; fenBox.querySelector("summary").focus(); }
  };
  fenBox.ontoggle = () => { if (fenBox.open) document.getElementById("p-fen").focus(); };
  const fenOutside = (e) => { if (fenBox.open && !fenBox.contains(e.target)) fenBox.open = false; };
  document.addEventListener("pointerdown", fenOutside, true);
  const keyCleanup = cleanup;
  cleanup = () => { keyCleanup(); document.removeEventListener("pointerdown", fenOutside, true); };

  // First paint, before any answer: the sentence, the panel (no moves yet), the strips on the last known position.
  setStrip(!g.moves.length || g.over);
  renderSetup();
  renderPanel();
  renderPlayers(g.fen || g.start_fen || START);
  renderTools();
  if (fresh) {
    document.getElementById("p-fen").value = fresh.start_fen;
    fenLabel();
    board.setOrientation(g.color);
    await newGame(g.color);
  } else {
    board.setOrientation(g.color);
    if (!await sync(false)) return;
    if (!g.over && !state.over && state.turn !== g.color) await sync(true);
  }
};

// ------------------------------------------------------------------ design your own bot (coach/static/botdesigner.js)
routes.bot = async (parts) => {
  const { designerView } = await import("./botdesigner.js");
  await designerView($view, parts, { api, post, esc, toast, Bots });
};

// ------------------------------------------------------------------ games list
routes.games = async (_, params) => {
  const page = +(params.page || 0);
  const result = params.result || "";
  const opening = params.opening || "";
  const extra = { result, opening, limit: 50, offset: page * 50 };
  if (params.color) extra.color = params.color;
  const d = await api(`/api/games?${qs(extra)}`);
  const link = (o) => `#/games?${new URLSearchParams({ ...params, ...o })}`;
  $view.innerHTML = `<h1>Games</h1><p class="sub">${d.total} games${opening ? ` in the ${esc(opening)}. <a href="#/games">Show all openings</a>` : ""}</p>
    <div class="row" style="margin-bottom:12px">${[["", "All"], ["win", "Wins"], ["draw", "Draws"], ["loss", "Losses"]].map(([r, label]) => `<a href="${link({ result: r, page: 0 })}"><button aria-pressed="${r === result}">${label}</button></a>`).join("")}</div>
    <div class="card">${gameTable(d.games)}</div>
    <div class="row" style="margin-top:12px">${page > 0 ? `<a href="${link({ page: page - 1 })}"><button>Newer games</button></a>` : ""}
      ${(page + 1) * 50 < d.total ? `<a href="${link({ page: page + 1 })}"><button>Older games</button></a>` : ""}</div>`;
  bindGameRows();
};

routes.review = async ([id]) => {
  const game = encodeURIComponent(decodeURIComponent(id));
  const full = `<a href="#/game/${game}">Full game analysis</a>`;
  $view.innerHTML = `<p>Finding key moments…</p>`;
  const target = location.hash;
  let review;
  try { review = await api(`/api/review/${game}`); }
  catch (error) {
    if (location.hash === target) $view.innerHTML = `<p>${esc(error.message)}</p><a href="#/games">Games</a>`;
    return;
  }
  if (location.hash !== target) return;
  const { side, moments } = review;
  if (!moments.length) {
    $view.innerHTML = `<h1>No key moments yet</h1>${full}`;
    return;
  }
  let index = 0;
  const answers = [];
  $view.innerHTML = `<div class="drill-head"><h1>Guided review</h1>${full}</div>
    <div class="boardpage"><div id="review-board"></div><section id="review-panel" class="card" aria-live="polite"></section></div>`;
  const panel = document.getElementById("review-panel");
  const board = new Board(document.getElementById("review-board"), { orientation: side, onMove: reveal });
  cleanup = () => board.destroy();
  function ask() {
    setTeacher(null);
    const moment = moments[index];
    board.set({ fen: moment.fen, legal: moment.legal, movable: side, last: null, arrows: [] });
    panel.innerHTML = `<p class="dateline">Moment ${index + 1} of ${moments.length} · Move ${moment.number}</p>
      <h2>${side === "w" ? "White" : "Black"} to move</h2><p>What was your plan? Check your opponent's strongest reply, then try a move on the board.</p>
      <label for="review-plan">Your idea (optional)</label><textarea id="review-plan" rows="2" maxlength="400" placeholder="I wanted to…"></textarea>
      <button>Compare moves</button>`;
    panel.querySelector("button").onclick = () => reveal("");
    window.scrollTo(0, 0);
  }
  async function reveal(uci) {
    const moment = moments[index];
    const plan = panel.querySelector("textarea").value.trim();
    const best = moment.better[0], played = moment.played[0];
    board.set({ legal: [], movable: null });
    panel.innerHTML = "Checking your move…";
    let verdict = "Moves to compare";
    if (uci === best.uci) verdict = "You found the engine move";
    else if (uci === played.uci) verdict = "You repeated your game move";
    else if (uci) {
      try {
        const check = await post("/api/check-move", { fen: moment.fen, uci });
        verdict = check.loss <= 0.03 ? "Your alternative works" : `Your move gives up ${pct(check.loss)} win chance`;
        if (check.reply) verdict += `. Look at ${check.reply.san}`;
      } catch { verdict = "Couldn't check your alternative"; }
    }
    if (!panel.isConnected) return;
    answers.push({ moment, verdict, plan });
    const line = (key, title) => `<div class="review-line"><span>${title}</span>${moment[key].map((step, offset) =>
      `<button data-path="${key}" data-offset="${offset}">${san(step.san)}</button>`).join("")}</div>`;
    panel.innerHTML = `<h2>${esc(verdict)}</h2>${plan ? `<p>Your plan: ${esc(plan)}</p>` : ""}
      <p>In the game, ${san(played.san)} cost ${pct(moment.loss)} win chance.${moment.played[1] ? ` The opponent could answer ${san(moment.played[1].san)}.` : ""}</p>
      ${line("played", "Game move + best replies")}${line("better", "Better continuation")}
      <div class="row"><button id="review-reset">Compare arrows</button><a id="review-play">Play from here</a></div>
      <div class="habit-note"><b>${esc(moment.label)}.</b> ${esc(moment.advice)}</div>
      <button class="primary" id="review-next">${index + 1 === moments.length ? "See takeaway" : "Next moment"}</button>`;
    function show(button) {
      const step = button && moment[button.dataset.path][+button.dataset.offset];
      const fen = step?.fen || moment.fen;
      board.set({ fen, last: step?.uci || null, arrows: step ? [] : [{ uci: played.uci, color: BAD }, { uci: best.uci, color: BEST }] });
      panel.querySelectorAll("[data-path]").forEach(item => item.setAttribute("aria-pressed", String(item === button)));
      panel.querySelector("#review-play").href = `#/play?fen=${encodeURIComponent(fen)}&color=${side}`;
      setTeacher(() => ({ label: `Review · Move ${moment.number}`, context: {
        kind: "game", fen, user_color: side, played: step ? null : played.uci, note: moment.advice,
      }, showMove: move => board.setArrows([{ uci: move, color: YOURS }]) }));
    }
    panel.querySelectorAll("[data-path]").forEach(button => button.onclick = () => show(button));
    panel.querySelector("#review-reset").onclick = () => show(null);
    show(null);
    panel.querySelector("#review-next").onclick = () => {
      if (++index < moments.length) return ask();
      setTeacher(null);
      const takeaway = answers.reduce((worst, item) => item.moment.loss > worst.moment.loss ? item : worst);
      $view.innerHTML = `<h1>For your next game</h1><p class="lede">${esc(takeaway.moment.advice)}</p>
        ${answers.map(({ moment, verdict, plan }) => `<section class="card"><h2 class="t-subsection">Move ${moment.number} · ${esc(moment.label)}</h2>
          ${plan ? `<p>Your plan: ${esc(plan)}</p>` : ""}<p>${esc(verdict)}. Compare ${san(moment.better[0].san)} with ${san(moment.played[0].san)}.</p></section>`).join("")}
        <div class="row">${full}<a href="#/home">Home</a></div>`;
      window.scrollTo(0, 0);
    };
  }
  ask();
};

// ------------------------------------------------------------------ single game review
routes.game = async ([id], params = {}) => {
  const g = await api(`/api/games/${encodeURIComponent(decodeURIComponent(id))}`);
  const moves = g.moves_detail;
  const at = Number.parseInt(params.ply, 10); // #/game/<id>?ply=N opens on that position (a puzzle's source)
  let cur = Number.isFinite(at) ? Math.max(0, Math.min(at, moves.length)) : moves.length; // number of moves applied
  const startFen = g.start_fen || START;
  $view.innerHTML = `<div class="game-title"><h1>${esc(g.white)} – ${esc(g.black)} <span class="small">${esc(g.result)}</span></h1>
      ${g.analysed === 1 ? `<a href="#/review/${encodeURIComponent(g.id)}">Guided review</a>` : ""}</div>
    <div class="boardpage"><div class="game-stage"><div id="gboard"></div>
      <div class="evalrow" id="g-evalrow" title="Stockfish's evaluation of the position on the board">
        <div class="evalbar" role="meter" aria-label="White's winning chances" aria-valuemin="0" aria-valuemax="100" id="g-evalbar"><i id="g-eval"></i></div>
        <span class="eval-v" id="g-eval-v"></span>
      </div>
      <p class="small game-reply" id="g-reply"></p>
      <div id="ggraph" title="Select a move on the evaluation timeline"></div>
      <div class="move-controls"><button id="g-first" aria-label="First move" title="Start (Home)">«</button>
        <button id="g-prev" aria-label="Previous move" title="Previous (←)">‹</button><output id="g-step"></output>
        <button id="g-next" aria-label="Next move" title="Next (→)">›</button><button id="g-last" aria-label="Last move" title="End (End)">»</button>
        <button id="g-more" aria-label="Game actions" aria-expanded="false" aria-controls="g-actions">⋯</button></div>
      </div>
      <div class="game-panel" data-tab="coach">
      <div class="game-tabs">${["Coach", "Moves", "Engine"].map(name => `<button aria-pressed="${name === "Coach"}" data-section="${name.toLowerCase()}">${name}</button>`).join("")}</div>
      <div id="g-actions" hidden><div class="row"><button id="g-flip">Flip (F)</button><button id="g-play">Play from here</button>
        <button id="g-quiz">Quiz me on my mistakes</button><a href="#/analysis?game=${encodeURIComponent(g.id)}">Analysis board</a>
        <button id="g-re" class="ghost">Re-analyse</button></div>
        <p class="small">${[g.platform === "local" ? speedText(g) : `${tcName(g.time_class)} ${g.time_control || ""}`.trim(), date(g.played_at), g.opening || g.eco].filter(Boolean).map(esc).join(" · ")}
        ${g.url ? ` <a href="${esc(g.url)}" target="_blank" rel="noopener">Open on ${esc(SITE[g.platform])}</a>` : ""}</p></div>
      <div id="ginfo"></div><div id="engine-detail"></div>
      <div class="movelist" id="gmoves"></div>
      <div class="row"><button id="g-error">Next mistake</button><button id="g-expand" aria-pressed="false">Expand graph</button></div>
      ${g.analysed === 1 ? `<p class="small">Your accuracy was ${fx(g.accuracy)}, with <span class="c-inaccuracy">${g.n_inaccuracy} ?! inaccuracies</span>, <span class="c-mistake">${g.n_mistake} ? mistakes</span> and <span class="c-blunder">${g.n_blunder} ?? blunders</span>.</p>`
        : `<p class="small">${g.analysed === -1 ? "Analysis failed." : "Analysis pending: this page will show evaluations once the game is analysed."}</p>`}</div></div>`;
  const board = new Board(document.getElementById("gboard"), { orientation: g.user_color });
  const panel = $view.querySelector(".game-panel");
  const list = document.getElementById("gmoves");
  const preview = document.createElement("div");
  preview.className = "move-preview";
  preview.hidden = true;
  preview.setAttribute("aria-hidden", "true");
  $view.querySelector(".game-stage").append(preview);
  list.onpointerover = event => {
    if (event.pointerType !== "mouse" || !matchMedia("(min-width: 1001px)").matches) return;
    const cell = event.target.closest("[data-p]");
    const index = Number(cell?.dataset.p);
    const fen = moves[index]?.fen || (index === moves.length ? finalFen : null);
    preview.hidden = !fen || index === cur;
    if (!preview.hidden) preview.innerHTML = `${miniBoard(fen, board.orientation, [], moves[index - 1].uci)}<span>Preview · ${plyLabel(startFen, index - 1, moves[index - 1].san)}</span>`;
  };
  list.onpointerleave = list.onscroll = () => { preview.hidden = true; };
  const more = document.getElementById("g-more");
  const actions = document.getElementById("g-actions");
  more.onclick = () => {
    actions.hidden = !actions.hidden;
    more.setAttribute("aria-expanded", String(!actions.hidden));
    panel.scrollTop = 0;
  };
  panel.querySelectorAll("[data-section]").forEach(button => button.onclick = () => {
    panel.dataset.tab = button.dataset.section;
    panel.querySelectorAll("[data-section]").forEach(tab => tab.setAttribute("aria-pressed", String(tab === button)));
    if (!actions.hidden) more.click();
    panel.scrollTop = 0;
    revealCurrentMove(list);
  });
  const expand = document.getElementById("g-expand");
  expand.onclick = () => {
    const expanded = document.getElementById("ggraph").classList.toggle("expanded");
    expand.setAttribute("aria-pressed", String(expanded));
    expand.textContent = expanded ? "Shrink graph" : "Expand graph";
  };
  const mistakes = moves.filter(move => move.by_user && ["mistake", "blunder"].includes(move.class));
  const jump = document.getElementById("g-error");
  jump.hidden = !mistakes.length;
  jump.onclick = () => {
    cur = (mistakes.find(move => move.ply >= cur) || mistakes[0]).ply + 1;
    panel.querySelector('[data-section="coach"]').click();
    show();
  };
  let curFen = startFen;
  const gameTitle = `Your ${tcName(g.time_class) || ""} game as ${g.user_color === "w" ? "White" : "Black"}${g.user_score != null ? `, which you ${g.user_score === 1 ? "won" : g.user_score === 0 ? "lost" : "drew"}` : ""}${g.opening ? ` (${g.opening})` : ""}`;
  setTeacher(() => ({
    context: { fen: curFen, start_fen: g.start_fen, moves: g.moves.split(" ").slice(0, cur), kind: "game", title: gameTitle, user_color: g.user_color },
    label: cur ? `After ${plyLabel(g.start_fen, cur - 1, moves[cur - 1].san)}${moves[cur - 1].by_user ? " (your move)" : ""}` : "Starting position",
    showMove: (uci) => board.setArrows([{ uci, color: YOURS }]),
  }));
  const wp = [...moves.map((m) => m.wp_white), g.final_wp_white];
  const marks = moves.map((m, i) => (m.by_user && CLASS_SYM[m.class] ? { i: i + 1, color: `var(--${m.class === "inaccuracy" ? "inacc" : m.class === "mistake" ? "mist" : "blun"})` } : null)).filter(Boolean);
  const fenAt = (i) => (i < moves.length ? moves[i].fen : null);

  let finalFen = null;
  async function show() {
    preview.hidden = true;
    let fen;
    if (!moves.length) fen = startFen;
    else if (cur < moves.length) fen = fenAt(cur);
    else {
      if (!finalFen) finalFen = (await post("/api/move", { fen: moves.at(-1).fen, uci: moves.at(-1).uci })).fen;
      if (cur !== moves.length || !panel.isConnected) return;
      fen = finalFen;
    }
    curFen = fen;
    const prev = cur > 0 ? moves[cur - 1] : null;
    const nextMv = cur < moves.length ? moves[cur] : null;
    document.getElementById("g-step").innerHTML = prev ? plyLabel(startFen, cur - 1, prev.san) : "Start";
    for (const name of ["g-first", "g-prev"]) document.getElementById(name).disabled = !cur;
    for (const name of ["g-last", "g-next"]) document.getElementById(name).disabled = cur === moves.length;
    document.getElementById("engine-detail").innerHTML = `<h2>${cur === moves.length ? "Final position" : "Current position"}</h2>
      ${wp[cur] != null ? `<p>White’s winning chances: <b>${pct(wp[cur], 1)}</b></p>` : ""}
      ${nextMv?.best_san ? `<p>Stockfish: ${san(nextMv.best_san)}</p>` : ""}
      ${nextMv?.pawn_best_san ? `<p>Pawn's first choice: ${san(nextMv.pawn_best_san)}</p>` : ""}
      ${prev?.pawn_best_san && prev.by_user ? `<p class="small">Before your last move, Pawn chose ${san(prev.pawn_best_san)}. ${prev.pawn_found ? "It matched Stockfish without searching." : "It missed Stockfish's choice, too."}</p>` : ""}`;
    const sideToMove = fen.split(" ")[1] === "w" ? "White" : "Black";
    const reply = nextMv?.best_san ? `${sideToMove} to move · Best reply: ${nextMv.best_san}` :
      nextMv ? `${sideToMove} to move · Best reply not analysed` : "End of game";
    document.getElementById("g-reply").textContent = reply;
    const value = wp[cur];
    const bar = document.getElementById("g-evalbar");
    bar.hidden = value == null;
    if (value != null) {
      const p = Math.round(Math.max(0, Math.min(1, value)) * 100);
      document.getElementById("g-eval").style.width = `${p}%`;
      bar.setAttribute("aria-valuenow", String(p));
      bar.setAttribute("aria-valuetext", `White ${p}%, Black ${100 - p}%`);
      document.getElementById("g-eval-v").textContent = Math.abs(p - 50) <= 2 ? "About even" : p > 50 ? `White ${p}%` : `Black ${100 - p}%`;
    } else {
      bar.removeAttribute("aria-valuenow");
      bar.removeAttribute("aria-valuetext");
      document.getElementById("g-eval-v").textContent = "Not analysed";
    }
    const arrows = nextMv?.best ? [{ uci: nextMv.best, color: BEST }] : [];
    board.set({ fen, legal: [], movable: null, last: prev ? prev.uci : null, arrows });
    document.getElementById("ggraph").innerHTML = evalGraph(wp, cur, marks);
    if (matchMedia("(max-width: 1000px)").matches && actions.hidden) panel.scrollTop = 0;
    const graph = document.querySelector("#ggraph svg");
    if (graph) graph.onclick = (e) => { const r = graph.getBoundingClientRect(); cur = Math.round(((e.clientX - r.left) / r.width) * (wp.length - 1)); show(); };
    const info = document.getElementById("ginfo");
    if (prev && prev.class) {
      const who = prev.by_user ? "You" : "Opponent";
      info.innerHTML = `<b>${who}: ${san(prev.san)}</b> <span class="c-${prev.class}">${prev.class}</span>
        ${prev.loss > 0.004 ? ` <span class="small">(−${pct(prev.loss, 1)} win chance)</span>` : ""}
        ${prev.best && prev.best !== prev.uci ? `<br>Better before ${san(prev.san)}: ${san(prev.best_san)}` : ""}
        ${prev.by_user && prev.motif_label ? `<div class="habit-note"><b>${esc(prev.motif_label)}.</b> ${esc(prev.motif_advice)}</div>` : ""}
        ${["inaccuracy", "mistake", "blunder"].includes(prev.class) ? `<div style="margin-top:8px"><button id="g-why" title="Ask the teacher to explain this move, checked with Stockfish">Why? Ask the teacher</button></div>` : ""}`;
      const why = document.getElementById("g-why");
      if (why) why.onclick = () => {
        const label = textOf(plyLabel(g.start_fen, cur - 1, prev.san));
        const q = prev.by_user
          ? `Why is my ${label} ${prev.class === "inaccuracy" ? "an" : "a"} ${prev.class}?${prev.motif_label ? ` The app labelled it "${prev.motif_label}".` : ""} Show me concretely what went wrong, what I should have played instead, and what to remember.`
          : `My opponent's ${label} was ${prev.class === "inaccuracy" ? "an" : "a"} ${prev.class}. Why, and how could I have punished it?`;
        openTeacher({ question: q });
      };
    } else info.innerHTML = nextMv && nextMv.best_san ? `<span class="small">Best move here: ${san(nextMv.best_san)}</span>` : "";
    const ml = document.getElementById("gmoves");
    let html = "";
    const startBlack = startFen.split(" ")[1] === "b";
    const cells = startBlack ? [null, ...moves] : moves;
    for (let i = 0; i < cells.length; i += 2) {
      html += `<span class="no">${i / 2 + 1}</span>`;
      for (const m of [cells[i], cells[i + 1]]) {
        if (!m) { html += `<span class="mv"></span>`; continue; }
        const sym = CLASS_SYM[m.class] || "";
        html += `<span class="mv${m.ply + 1 === cur ? " cur" : ""}" data-p="${m.ply + 1}">${m.by_user ? "<b>" : ""}${san(m.san)}${m.by_user ? "</b>" : ""}${sym ? `<span class="sym c-${m.class}">${sym}</span>` : ""}</span>`;
      }
    }
    ml.innerHTML = html;
    ml.querySelectorAll("[data-p]").forEach((s) => s.onclick = () => { cur = +s.dataset.p; show(); });
    revealCurrentMove(ml);
  }
  const step = (d) => { cur = Math.max(0, Math.min(moves.length, cur + d)); show(); };
  const controls = $view.querySelector(".move-controls");
  let startX = null;
  controls.ontouchstart = event => { startX = event.touches[0].clientX; };
  controls.ontouchend = event => {
    const distance = event.changedTouches[0].clientX - startX;
    if (startX !== null && Math.abs(distance) > 50) {
      event.preventDefault();
      step(distance < 0 ? 1 : -1);
    }
    startX = null;
  };
  document.getElementById("g-first").onclick = () => { cur = 0; show(); };
  document.getElementById("g-prev").onclick = () => step(-1);
  document.getElementById("g-next").onclick = () => step(1);
  document.getElementById("g-last").onclick = () => { cur = moves.length; show(); };
  document.getElementById("g-flip").onclick = () => board.flip();
  document.getElementById("g-play").onclick = async () => {
    const st = await post("/api/play", { start_fen: g.start_fen, moves: g.moves.split(" ").slice(0, cur) });
    location.hash = `#/play?fen=${encodeURIComponent(st.fen)}&color=${g.user_color}`;
  };
  document.getElementById("g-quiz").onclick = async () => {
    const ids = await api(`/api/drills/game/${encodeURIComponent(g.id)}`);
    startSession(`Quiz: your game against ${g.user_color === "w" ? g.black : g.white}`, ids);
  };
  document.getElementById("g-re").onclick = async () => { await post(`/api/games/${encodeURIComponent(g.id)}/reanalyse`); toast("Queued for analysis."); };
  const key = (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest("input, textarea, select, dialog, [contenteditable]")) return;
    if (e.key === "ArrowLeft") step(-1);
    else if (e.key === "ArrowRight") step(1);
    else if (e.key.toLowerCase() === "f") board.flip();
    else if (e.key === "Home") { cur = 0; show(); }
    else if (e.key === "End") { cur = moves.length; show(); }
    else return;
    e.preventDefault();
  };
  window.addEventListener("keydown", key);
  cleanup = () => window.removeEventListener("keydown", key);
  // Start at the user's first mistake if there is one.
  if (!Number.isFinite(at)) cur = mistakes.length ? mistakes[0].ply + 1 : moves.length;
  show();
};

// ------------------------------------------------------------------ today
// Chess.com opening names carry moves ("Englund Gambit 2.dxe5 Nc6 3.Nf3"): keep just the name.
// Games played here store "vs <opponent>" as their opening: that is not an opening name, so it shows nothing.
const openingName = (o) => (/^vs /.test(o || "") ? "" : (o || "").replace(/\s+\d+\..*$/, "").trim());
const opponent = (g) => (g ? (g.user_color === "w" ? g.black : g.white) : "");
const lineText = (sans, startPly = 0) => sans.map((s, i) => {
  const ply = startPly + i;
  const num = ply % 2 === 0 ? `${ply / 2 + 1}.` : i === 0 ? `${Math.floor(ply / 2) + 1}…` : "";
  return `${num ? `<span class="no">${num}</span>` : ""}${san(s)}`;
}).join(" ");

function habitBars(list, max = 3, { advice = true } = {}) {
  // Tactical habits first: "strategic error" has no single fix, so it never leads.
  const top = [...list.filter((h) => h.motif !== "positional"), ...list.filter((h) => h.motif === "positional")].slice(0, max);
  const peak = Math.max(...top.map((h) => h.share), 0.01);
  return top.map((h, i) => `<div class="habit${i === 0 ? " first" : ""}">
    <div class="habit-row"><span>${esc(h.label)}</span><span class="small">${h.count} errors, ${pct(h.share)}</span></div>
    <div class="habit-bar"><i style="width:${(h.share / peak) * 100}%"></i></div>
    ${i === 0 && advice ? `<p class="habit-advice">${esc(h.advice)}</p>` : ""}
    <a class="small" href="#/drills?motif=${h.motif}">Practise these</a></div>`).join("");
}

// ------------------------------------------------------------------ home
const dayKey = (t) => { const d = new Date(t * 1000); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const dayDate = (k) => new Date(`${k}T12:00:00`);
const longDay = (k) => dayDate(k).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
const clock = (t) => new Date(t * 1000).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
const VISION_UNIT = { find: "squares found", name: "squares named", colour: "colours named", knight: "knight routes", bishop: "diagonals" };

// The year as a long board: one square per day, weeks as columns, Monday on top.
function yearBoard(days) {
  const score = (d) => d.ex + 2 * d.games + d.asks;
  const vals = days.map(score).filter((v) => v > 0).sort((x, y) => x - y);
  const q = (f) => vals[Math.min(vals.length - 1, Math.floor(f * vals.length))] || 1;
  const cuts = [q(0.25), q(0.5), q(0.8)];
  const level = (v) => (v <= 0 ? 0 : v <= cuts[0] ? 1 : v <= cuts[1] ? 2 : v <= cuts[2] ? 3 : 4);
  const weeks = Math.ceil(days.length / 7);
  let months = "", lastM = -1;
  for (let w = 0; w < weeks; w++) {
    const m = dayDate(days[w * 7].day).getMonth();
    if (m !== lastM) {
      if (lastM !== -1 || dayDate(days[w * 7].day).getDate() <= 7) months += `<span style="grid-column:${w + 1}">${dayDate(days[w * 7].day).toLocaleDateString(undefined, { month: "short" })}</span>`;
      lastM = m;
    }
  }
  const tip = (d) => {
    const bits = [];
    if (d.ex) bits.push(`${plural(d.ex, "exercise")}${d.ex ? `, ${d.ok} right` : ""}`);
    if (d.games) bits.push(plural(d.games, "game"));
    if (d.asks) bits.push(plural(d.asks, "question") + " to the teacher");
    return `${longDay(d.day)}: ${bits.length ? bits.join(", ") : "nothing"}`;
  };
  const cells = days.map((d, i) => {
    const w = Math.floor(i / 7), r = i % 7;
    return `<i class="yb-sq ${(w + r) % 2 ? "dk" : "lt"} l${level(score(d))}" style="grid-column:${w + 1};grid-row:${r + 1};--d:${w}" title="${esc(tip(d))}"></i>`;
  }).join("");
  return `<div class="yb" style="--weeks:${weeks}">
    <div class="yb-months">${months}</div>
    <div class="yb-days"><span style="grid-row:1">Mon</span><span style="grid-row:3">Wed</span><span style="grid-row:5">Fri</span><span style="grid-row:7">Sun</span></div>
    <div class="yb-grid" role="img" aria-label="Days you trained over the last year">${cells}</div>
  </div>`;
}

function weekLedger(w, l) {
  const sign = (a, b, better = 1, d = 0) => {
    if (a == null || b == null || (!a && !b)) return "";
    const diff = a - b;
    if (Math.abs(diff) < (d ? 0.05 : 1)) return `<span class="dl">same</span>`;
    const good = diff * better > 0;
    return `<span class="dl ${good ? "up" : "down"}">${diff > 0 ? "+" : "−"}${Math.abs(diff).toFixed(d)}</span>`;
  };
  const rate = (ok, n) => (n ? ` <span class="small">${Math.round((ok / n) * 100)}% right</span>` : "");
  const row = (label, a, b, delta) => `<tr><th scope="row">${label}</th><td class="r now">${a}</td><td class="r">${b}</td><td class="r">${delta}</td></tr>`;
  return `<table class="ledger"><thead><tr><th></th><th class="r">This week</th><th class="r">Last week</th><th class="r"></th></tr></thead><tbody>
    ${row("Days you trained", `${w.days} <span class="small">of 7</span>`, l.days, sign(w.days, l.days))}
    ${row("Exercises", `${w.exercises}${rate(w.correct, w.exercises)}`, l.exercises, sign(w.exercises, l.exercises))}
    ${row("Puzzles solved", `${w.puzzles_ok} <span class="small">of ${w.puzzles}</span>`, `${l.puzzles_ok} <span class="small">of ${l.puzzles}</span>`, sign(w.puzzles_ok, l.puzzles_ok))}
    ${row("Opening line runs", `${w.lines}${w.lines_perfect ? ` <span class="small">${w.lines_perfect} perfect</span>` : ""}`, l.lines, sign(w.lines, l.lines))}
    ${row("Board vision rounds", w.vision, l.vision, sign(w.vision, l.vision))}
    ${row("Games", `${w.games}${w.games ? ` <span class="small">${w.won}–${w.drawn}–${w.lost}</span>` : ""}`, l.games, sign(w.games, l.games))}
    ${row("Accuracy", fx(w.accuracy), fx(l.accuracy), sign(w.accuracy, l.accuracy, 1, 1))}
    ${row("Blunders a game", fx(w.blunders, 2), fx(l.blunders, 2), sign(w.blunders, l.blunders, -1, 1))}
    ${row("Questions to the teacher", w.questions, l.questions, "")}
  </tbody></table>`;
}

function feedItem(f) {
  const piece = (p) => `<img src="/static/pieces/${p}.svg" alt="">`;
  let icon = "", body = "", meta = "";
  if (f.kind === "puzzles") {
    icon = piece("wN");
    body = `Solved <b>${f.ok} of ${plural(f.n, "puzzle")}</b>`;
    meta = f.motif ? `Mostly ${esc(f.motif.toLowerCase())}` : "";
  } else if (f.kind === "line") {
    icon = piece("wR");
    body = `Trained ${f.id ? `<a href="#/line/${f.id}">${esc(f.name)}</a>` : esc(f.name)}`;
    meta = f.ok == null ? "" : f.ok ? "A perfect run" : plural(f.mistakes || 1, "mistake");
  } else if (f.kind === "vision") {
    icon = piece("wB");
    body = `<a href="#/vision">Board vision</a>: ${esc(f.name.toLowerCase())}`;
    meta = `${f.score} ${VISION_UNIT[f.mode] || "points"}${f.errors ? `, ${plural(f.errors, "slip")}` : ""}`;
  } else if (f.kind === "game") {
    icon = piece(f.color === "w" ? "wK" : "bK");
    const verb = f.score === 1 ? "Won" : f.score === 0 ? "Lost" : f.score === 0.5 ? "Drew" : "Played";
    body = `<a href="#/game/${encodeURIComponent(f.id)}">${verb} against ${esc(f.opponent)}</a>`;
    const where = f.platform === "local" ? "" : `${SITE[f.platform] || f.platform}, ${tcName(f.time_class)}`;
    const acc = f.analysed === 1 ? `Accuracy ${fx(f.accuracy)}${f.blunders ? `, ${plural(f.blunders, "blunder")}` : ""}` : f.analysed === 0 ? "Being analysed" : "";
    meta = [where, f.opening && f.platform !== "local" ? openingName(f.opening) : "", acc].filter(Boolean).join(". ");
  } else if (f.kind === "teacher") {
    icon = piece("wQ");
    body = `Asked the teacher <a href="#/analysis?fen=${encodeURIComponent(f.fen)}&chat=${encodeURIComponent(f.id)}">“${esc(f.title)}”</a>`;
    meta = f.n > 1 ? `${f.n} questions in this chat` : "";
  } else if (f.kind === "saved") {
    icon = `<span class="fi-star">★</span>`;
    body = `Saved <a href="#/saved">“${esc(f.title)}”</a>`;
    meta = f.what === "explanation" ? "A teacher answer" : "A position";
  } else if (f.kind === "lesson") {
    icon = piece("wP");
    body = `Added the lesson <a href="#/lesson/${encodeURIComponent(f.lesson)}">${esc(f.name)}</a> to your repertoire`;
    meta = f.n > 1 ? `${f.n} chapters` : "";
  }
  return `<li class="fi"><span class="fi-icon">${icon}</span><div><div>${body}</div><div class="small">${clock(f.at)}${meta ? `. ${meta}` : ""}</div></div></li>`;
}

function feedList(items, today) {
  if (!items.length) return `<div class="empty small">Nothing yet. Puzzles, line runs, games and questions show up here as you go.</div>`;
  const yest = (() => { const d = dayDate(today); d.setDate(d.getDate() - 1); return dayKey(d / 1000); })();
  let out = "", last = null;
  for (const f of items) {
    const k = dayKey(f.at);
    if (k !== last) {
      if (last) out += "</ul>";
      out += `<h3 class="fday">${k === today ? "Today" : k === yest ? "Yesterday" : longDay(k)}</h3><ul class="feed">`;
      last = k;
    }
    out += feedItem(f);
  }
  return out + "</ul>";
}

function trendCharts(t) {
  const weeks = [];
  const d = dayDate(t.since);
  const now = new Date();
  while (d <= now) { weeks.push(dayKey(d / 1000)); d.setDate(d.getDate() + 7); }
  const by = (rows) => Object.fromEntries(rows.map((r) => [r.w, r]));
  const g = by(t.games), r = by(t.rating), ex = by(t.exercises);
  const lab = (k) => dayDate(k).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const pts = (m, f) => weeks.map((k) => ({ x: lab(k), y: m[k] ? f(m[k]) : null, n: m[k]?.games }));
  const ratingName = t.rating_of ? `${SITE[t.rating_of.platform]} ${tcName(t.rating_of.time_class)}` : "";
  return `<div class="grid cols-3 trends">
    <div class="card"><h3>Rating${ratingName ? `, ${esc(ratingName)}` : ""}</h3>${t.rating.length > 1 ? lineChart([{ label: "Rating", color: "var(--accent)", points: pts(r, (x) => x.rating) }], { height: 220, width: 380, connect: true, xLabelEvery: 6 }) : `<div class="empty small">Not enough rated games yet.</div>`}</div>
    <div class="card"><h3>Accuracy, by week</h3>${lineChart([{ label: "Accuracy", color: "var(--best)", points: pts(g, (x) => x.accuracy) }], { height: 220, width: 380, connect: true, xLabelEvery: 6 })}</div>
    <div class="card"><h3>Exercises, by week</h3>${lineChart([
      { label: "Done", color: "var(--ink)", points: weeks.map((k) => ({ x: lab(k), y: ex[k]?.ex ?? 0 })) },
      { label: "Right", color: "var(--best)", points: weeks.map((k) => ({ x: lab(k), y: ex[k]?.ok ?? 0 })) },
    ], { height: 220, width: 380, yMin: 0, xLabelEvery: 6 })}</div>
  </div>`;
}

routes.progress = async () => {
  $view.innerHTML = `<div class="empty">Loading…</div>`;
  const h = await api("/api/home");
  const active = h.year.filter((day) => day.ex || day.games || day.asks).length;
  $view.innerHTML = `<h1>Progress</h1>
    <section class="home-year">
      <div class="sec-head"><h2>Your year at the board</h2>
        <span class="small">${plural(active, "active day")} in the last year · ${plural(h.totals.questions, "teacher question")}</span>
        <span class="yb-key small" aria-hidden="true">Less <i class="yb-sq lt l0"></i><i class="yb-sq dk l1"></i><i class="yb-sq lt l2"></i><i class="yb-sq dk l3"></i><i class="yb-sq lt l4"></i> More</span></div>
      ${yearBoard(h.year)}
    </section>
    <div class="home-cols">
      <section><h2>This week</h2>${weekLedger(h.week, h.last_week)}</section>
      <section class="home-feed"><h2>What you've been doing</h2>${feedList(h.feed, h.today)}</section>
    </div>
    <section class="home-trends"><h2>Over the last six months</h2>${trendCharts(h.trends)}</section>`;
};

// Home: the lead (today's session and its first position), the training focus, this week, latest games, habits.
const HOME_IC = {
  arrow: "M5 12h14m-6-6 6 6-6 6",
  book: "M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
  chevron: "m9 6 6 6-6 6",
};
const homeIcon = (name, size = 18) => `<svg class="hm-ic" aria-hidden="true" viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="${HOME_IC[name]}"/></svg>`;
// What you played in the game, as the annotation symbol (never colour alone).
const MARK = { blunder: ["??", "a blunder"], mistake: ["?", "a mistake"], inaccuracy: ["?!", "an inaccuracy"] };
const shortDate = (t) => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
// The other player of a game: bot games show the bot's own name and rating.
function homeOpponent(g) {
  const card = g.bot_card;
  if (card) return { name: card.name, detail: `Bot · ${card.rating}`, card };
  const name = opponent(g) || "?";
  const elo = g.user_color === "w" ? g.black_elo : g.white_elo;
  const where = g.platform === "local" ? "Played here" : [SITE[g.platform] || g.platform, tcName(g.time_class)].filter(Boolean).join(" ");
  return { name: name.replace(/\s*\(bot\)$/, ""), detail: [where, elo].filter(Boolean).join(" · "), card: null };
}
const RESULT = { 1: ["W", "Won", "win"], 0: ["L", "Lost", "loss"], 0.5: ["D", "Drew", "draw"] };

function sessionStrip(items) {
  if (!items.length) return "";
  const n = (k) => items.filter((i) => i.class === k).length;
  const counts = ["blunder", "mistake", "inaccuracy"].filter((k) => n(k)).map((k) => `<span class="c-${k}">${MARK[k][0]}</span> ${plural(n(k), k)}`);
  const plain = items.filter((i) => !i.class);
  const plainNote = !plain.length ? "" : plain.every((i) => i.source === "line") ? " Unmarked ones are from your saved lines." : " Unmarked ones have no rating from the game.";
  return `<div class="hm-strip">
    <ol class="hm-cells" aria-label="Today's positions">${items.map((it, i) => {
      const m = MARK[it.class];
      const label = `Position ${i + 1}: ${m ? `in the game you played ${m[1]}` : it.source === "line" ? "from a saved line" : "no rating from the game"}`;
      return `<li class="hm-cell${i === 0 ? " now" : ""}${m ? ` c-${it.class}` : ""}" aria-label="${label}"${i === 0 ? ' aria-current="step"' : ""}><span class="hm-n">${i + 1}</span><span class="hm-mark">${m ? m[0] : ""}</span></li>`;
    }).join("")}</ol>
    ${counts.length || plainNote ? `<p class="hm-strip-note">${counts.length ? `The mark is what you played in the game: ${counts.join(", ")}.` : ""}${plainNote}</p>` : ""}
  </div>`;
}

function homeWeek(w, l) {
  const pctTxt = (v) => `${fx(v)}%`;
  // "up from 89.4% last week": the comparison in words, so it never rests on colour.
  const versus = (a, b, f) => {
    if (b == null) return "None last week";
    if (a == null) return `${f(b)} last week`;
    const same = f(a) === f(b);
    return same ? `Same as last week` : `${a > b ? "Up" : "Down"} from ${f(b)} last week`;
  };
  const row = (label, value, note, empty) => `<div class="hm-stat${empty ? " empty" : ""}"><dt>${label}</dt><dd>${value}</dd><span class="hm-cmp">${note}</span></div>`;
  const none = `<span class="hm-none">None yet</span>`;
  const record = [w.won && `${w.won} won`, w.drawn && `${w.drawn} drawn`, w.lost && `${w.lost} lost`].filter(Boolean).join(", ");
  return `<dl class="hm-stats">
    ${w.games ? row("Games", w.games, `${record} · ${l.games} last week`) : row("Games", none, `<a href="#/play">Play a game</a>`, true)}
    ${w.accuracy != null ? row("Accuracy", pctTxt(w.accuracy), versus(w.accuracy, l.accuracy, pctTxt)) : row("Accuracy", none, w.games ? "Waiting for analysis" : "From your analysed games", true)}
    ${w.blunders != null ? row("Blunders per game", fx(w.blunders, 2), versus(w.blunders, l.blunders, (v) => fx(v, 2))) : row("Blunders per game", none, w.games ? "Waiting for analysis" : "From your analysed games", true)}
    ${w.lines ? row("Clean opening runs", `${w.lines_perfect}<span class="hm-of"> of ${w.lines}</span>`, l.lines ? `${l.lines_perfect} of ${l.lines} last week` : "None last week") : row("Clean opening runs", none, `<a href="#/repertoire">Practise a line</a>`, true)}
  </dl>`;
}

function focusCard(focus, games, recent) {
  const hits = recent.filter((g) => g.hit);
  const ticks = recent.map((g) => {
    const o = homeOpponent(g);
    const label = `${RESULT[g.user_score]?.[1] || "Played"} against ${o.name}, ${shortDate(g.played_at)}`;
    return g.hit ? `<a class="hm-tick hit" href="#/game/${encodeURIComponent(g.id)}" title="${esc(label)}" aria-label="${esc(label)}"></a>` : `<i class="hm-tick" aria-hidden="true"></i>`;
  }).join("");
  const label = focus.label.charAt(0).toLowerCase() + focus.label.slice(1);
  return `<article class="hm-focus" aria-labelledby="hm-focus-h">
    <h2 id="hm-focus-h">Training focus: ${esc(label)}</h2>
    <p class="hm-focus-src">In ${focus.affected} of your last ${plural(games, "analysed game")}</p>
    ${recent.length > 1 ? `<div class="hm-ticks" role="group" aria-label="Your last ${recent.length} analysed games, oldest first; marked ones are links to the games where this came up">${ticks}</div>
      <div class="hm-ticks-key" aria-hidden="true"><span>${recent.length} games ago</span><span>Latest</span></div>` : ""}
    <p class="hm-focus-advice">${esc(focus.advice)}</p>
    <div class="hm-actions"><a class="btn" href="#/drills?motif=${encodeURIComponent(focus.motif)}">Practise this theme</a>
      ${hits.length ? `<button type="button" class="ghost" id="hm-focus-more" aria-expanded="false" aria-controls="hm-focus-games">See the ${plural(hits.length, "game")}</button>` : ""}</div>
    ${hits.length ? `<ul class="hm-focus-games" id="hm-focus-games" hidden>${hits.slice().reverse().map((g) => {
      const o = homeOpponent(g);
      return `<li><a href="#/game/${encodeURIComponent(g.id)}">${RESULT[g.user_score]?.[1] || "Played"} against ${esc(o.name)}</a><span class="t-meta">${shortDate(g.played_at)}</span></li>`;
    }).join("")}</ul>` : ""}
  </article>`;
}

function latestGames(list) {
  if (!list.length) return `<p class="hm-empty">Nothing new. Your games sync every few hours, and their key moments show up here.</p>`;
  return `<ul class="hm-games">${list.map((g) => {
    const game = g.game;
    const [letter, word, cls] = RESULT[game.user_score] || ["–", "Played", "draw"];
    const o = homeOpponent(game);
    const av = o.card ? Bots.avatar(o.card, esc, 32) : `<span class="hm-av" aria-hidden="true">${esc(o.name.slice(0, 1).toUpperCase())}</span>`;
    return `<li class="hm-game">
      <span class="hm-res ${cls}" aria-hidden="true">${letter}</span>
      ${av}
      <div class="hm-opp"><b>${word} against ${esc(o.name)}</b><span class="t-meta">${esc(o.detail)}</span></div>
      <span class="hm-when t-meta">${ago(game.played_at)}</span>
      <span class="hm-moments">${g.drill_ids.length} <span class="t-meta">${g.drill_ids.length === 1 ? "key moment" : "key moments"}</span></span>
      <span class="hm-acts"><a href="#/review/${encodeURIComponent(g.game_id)}">Guided review</a><button type="button" data-review="${esc(g.game_id)}">Quiz</button></span>
    </li>`;
  }).join("")}</ul>`;
}

routes.home = async () => {
  $view.innerHTML = `<div class="empty">Loading…</div>`;
  const loading = $view.firstElementChild;
  let t, h;
  try {
    [t, h] = await Promise.all([api("/api/today"), api("/api/home")]);
  } catch {
    if (!loading.isConnected) return;
    loading.innerHTML = `<p role="alert">Couldn’t load your training summary.</p><button>Try again</button>`;
    loading.querySelector("button").onclick = routes.home;
    return;
  }
  if (!loading.isConnected) return;
  if (!h.totals.games && !h.totals.exercises) { $view.innerHTML = needAccounts(); return; }
  const s = t.streak;
  const left = Math.max(0, t.goal - s.today);
  const ids = t.session;
  const items = t.session_items || ids.map((id) => ({ id, class: null, source: null }));
  const { focus, preview } = t;
  const line = h.feed.find(item => item.kind === "line" && item.id);
  const turn = preview?.fen.split(" ")[1];
  const streakText = s.days > 1 ? `${s.days} days in a row` : s.days === 1 ? (s.today ? "you trained today" : "you trained yesterday") : "no streak yet";
  const fromGames = items.length && items.every((i) => i.source === "game");
  const lede = !left ? `${s.today_correct} of ${s.today} exercises correct today. Your goal was ${t.goal}.`
    : !ids.length ? "New positions appear as your games are analysed."
    : `${plural(ids.length, "position")} from your ${fromGames ? "own games" : "games and saved lines"}, about ${plural(ids.length, "minute")}.`;
  const src = preview?.game;
  const srcLine = src ? `<a class="hm-src" href="#/game/${encodeURIComponent(src.id)}">From your game vs ${esc(homeOpponent(src).name)}, ${shortDate(src.played_at)}, move ${preview.move_no}</a>` : "";
  $view.innerHTML = `<div class="hm">
    <section class="hm-hero" aria-labelledby="hm-title">
      <h1 id="hm-title" class="t-display">${left ? (ids.length ? "What would you play?" : "No positions due") : "Daily goal reached"}</h1>
      <p class="hm-lede">${lede}</p>
      ${preview ? `<figure class="hm-board"><button type="button" id="preview-start" aria-label="Start practice from this position">${miniBoard(preview.fen, turn)}</button>
        <figcaption><span>${left ? "First position" : "Optional practice"} · <b>${turn === "w" ? "White" : "Black"} to move</b></span>${srcLine}</figcaption></figure>` : ""}
      ${ids.length && left ? sessionStrip(items) : ""}
      <div class="hm-cta">
        ${ids.length ? `<button type="button" class="${left ? "primary big" : ""}" id="t-start">${left ? `Start today's session ${homeIcon("arrow")}` : "Extra practice"}</button>` : ""}
        <a class="btn ghost" href="#/progress">View progress</a>
        ${ids.length && left ? `<p class="hm-cta-note">Missed positions come back once at the end.</p>` : ""}
      </div>
      <dl class="hm-meta">
        <div class="hm-meta-row"><dt>Today</dt><dd>${esc(longDay(h.today))} · ${streakText}</dd></div>
        <div class="hm-meta-row"><dt>Openings</dt><dd>${line
          ? `<a class="hm-open" href="#/line/${line.id}"><span class="hm-open-ic">${homeIcon("book")}</span><span class="hm-open-txt"><span class="hm-open-k">Continue your openings</span><span class="hm-open-v"><span class="hm-open-pre">Continue: </span>${esc(line.name)}</span></span>${homeIcon("chevron")}</a>`
          : `<a class="hm-open" href="#/repertoire"><span class="hm-open-ic">${homeIcon("book")}</span><span class="hm-open-txt"><span class="hm-open-k">Your openings</span><span class="hm-open-v">Practise a line from your repertoire</span></span>${homeIcon("chevron")}</a>`}</dd></div>
      </dl>
    </section>

    <div class="hm-band">
      ${focus ? focusCard(focus, t.focus_games, t.focus_recent || []) : `<article class="hm-focus"><h2>Training focus</h2><p class="hm-focus-advice">Your focus appears once a few games are analysed: the mistake that shows up most in your recent games.</p><div class="hm-actions"><a class="btn" href="#/games">See your games</a></div></article>`}
      <section class="hm-week" aria-labelledby="hm-week-h"><header class="hm-sec-head"><h2 id="hm-week-h">This week</h2><a href="#/progress">Progress</a></header>${homeWeek(h.week, h.last_week)}</section>
    </div>

    <div class="hm-lower">
      <section aria-labelledby="hm-games-h"><header class="hm-sec-head"><h2 id="hm-games-h">Review your latest games</h2><a href="#/games">All games</a></header>
        ${latestGames(t.new_games)}</section>
      <section class="hm-habits" aria-labelledby="hm-habits-h"><header class="hm-sec-head"><h2 id="hm-habits-h">All-time habits</h2><a href="#/insights">Patterns</a></header>
        ${t.habits.length ? habitBars(t.habits, 3, { advice: false }) : `<p class="hm-empty">Waiting for analysis. Your most common mistakes show up here.</p>`}
        ${t.timeouts ? `<p class="hm-note">${t.timeouts} of your ${t.losses} losses were on time. Move faster in positions you know, and keep your time for the critical moments.</p>` : ""}</section>
    </div>
  </div>`;
  Bots.dropBrokenPortraits($view);
  $view.querySelectorAll("#t-start, #preview-start").forEach(button => {
    button.onclick = () => startSession(left ? "Today's session" : "Extra practice", ids);
  });
  const more = document.getElementById("hm-focus-more");
  if (more) more.onclick = () => {
    const list = document.getElementById("hm-focus-games");
    list.hidden = !list.hidden;
    more.setAttribute("aria-expanded", String(!list.hidden));
  };
  $view.querySelectorAll("[data-review]").forEach((b) => (b.onclick = () => {
    const g = t.new_games.find((x) => x.game_id === b.dataset.review);
    startSession(`Review: your game against ${homeOpponent(g.game).name}`, g.drill_ids);
  }));
};

// ------------------------------------------------------------------ teacher chats
routes.chats = async () => {
  $view.innerHTML = `<div class="empty">Loading…</div>`;
  const [rows, memory] = await Promise.all([api("/api/teacher/chats?limit=200"), api("/api/teacher/memory")]);
  const cost = rows.reduce((a, r) => a + (r.cost || 0), 0);
  $view.innerHTML = `<h1>Teacher chats</h1>
    <details class="memory"><summary>Teacher memory · ${memory.enabled ? "On" : "Off"}</summary>
      <p>These settings apply to everyone using this installation. When enabled, new chats and position changes send your notes and practice summary to the selected model. Existing chats keep their history.</p>
      <label><input id="memory-on" type="checkbox" ${memory.enabled ? "checked" : ""}> Use my student profile</label>
      <label for="memory-notes">Goals, concepts you've learned and questions to revisit</label>
      <textarea id="memory-notes" rows="3" maxlength="1200" placeholder="I play the Italian. Help me spot when to play d4.">${esc(memory.notes)}</textarea>
      <h2 class="t-subsection">Practice summary</h2><ul>${memory.practice.map(fact => `<li>${esc(fact)}</li>`).join("") || "No practice recorded yet."}</ul>
      <label><input id="memory-questions" type="checkbox" ${memory.include_questions ? "checked" : ""}> Also share excerpts from my last four questions</label>
      <ul id="question-preview">${memory.questions.map(question => `<li>${esc(question)}</li>`).join("")}</ul>
      <div class="row"><button id="memory-save" class="primary">Save profile</button><button id="memory-clear">Clear notes and disable</button></div>
    </details>
    <p class="sub">Every conversation with the teacher, newest first. Opening one puts its position on the analysis board with the chat beside it, so you can carry on.</p>
    ${rows.length ? `<p class="small">${plural(rows.length, "chat")}${cost ? `, $${cost.toFixed(3)} in total` : ""}.</p>
      <div class="chats">${rows.map((r) => `<a class="chat-row" href="#/analysis?fen=${encodeURIComponent(r.fen)}&chat=${encodeURIComponent(r.id)}">
        ${miniBoard(r.fen, r.fen.split(" ")[1])}
        <div><b>${esc(r.title)}</b><span class="small">${date(r.updated_at)}, ${clock(r.updated_at)}. ${esc((r.model || "").split("/").pop())}${r.cost ? `, $${r.cost.toFixed(4)}` : ""}</span></div></a>`).join("")}</div>`
      : `<div class="empty">No chats yet. Open <a href="#/games">a game</a> or the <a href="#/analysis">analysis board</a> and press “Ask the teacher”.</div>`}`;
  const enabled = document.getElementById("memory-on");
  const questions = document.getElementById("memory-questions");
  const notes = document.getElementById("memory-notes");
  const preview = document.getElementById("question-preview");
  const update = () => {
    questions.disabled = !enabled.checked;
    preview.hidden = !enabled.checked || !questions.checked;
  };
  enabled.onchange = questions.onchange = update;
  update();
  async function saveProfile(clear) {
    if (clear && !await askInline(document.getElementById("memory-clear"), "Clear your profile notes and turn off memory? Chats and practice records stay.", "Clear")) return;
    try {
      await post("/api/settings", {
        teacher_memory: !clear && enabled.checked ? "on" : "off",
        teacher_questions: !clear && enabled.checked && questions.checked ? "on" : "off",
        teacher_notes: clear ? "" : notes.value.trim(),
      });
      toast(clear ? "Notes cleared and memory disabled." : "Profile saved.");
      if (enabled.isConnected) routes.chats();
    } catch (error) { toast(error.message); }
  }
  document.getElementById("memory-save").onclick = () => saveProfile(false);
  document.getElementById("memory-clear").onclick = () => saveProfile(true);
};

// ------------------------------------------------------------------ saved
routes.saved = async () => {
  $view.innerHTML = `<div class="empty">Loading…</div>`;
  const [rows, ans] = await Promise.all([api("/api/saved"), api("/api/analyses")]);
  const note = (t) => {
    const html = esc(t).split(/\n{2,}/).map((p) => `<p>${p.replace(/\n/g, "<br>").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")}</p>`).join("");
    return t.length > 420 ? `<details><summary>${esc(t.replace(/\*\*/g, "").slice(0, 200))}…</summary>${html}</details>` : html;
  };
  $view.innerHTML = `<h1>Saved</h1>
    <p class="sub">Positions and explanations you kept, and the analyses you saved. Save any position with <b>★ Save</b> at the bottom right of a board page, or keep a teacher answer with its ★.</p>
    <div class="card"><h2>Positions</h2>
      ${rows.length ? `<div class="saved">${rows.map((r) => `<div class="saved-item" data-id="${r.id}">
        ${miniBoard(r.fen, r.side)}
        <div class="saved-body">
          <div class="saved-head"><b>${esc(r.title)}</b>${r.kind === "explanation" ? ` <span class="tag">teacher</span>` : ""}${r.drill_id ? ` <span class="tag">In your puzzles</span>` : ""}</div>
          <div class="small">${date(r.created_at)}${r.href ? ` · <a href="${esc(r.href)}">where it's from</a>` : ""}</div>
          <div class="saved-note">${r.note ? note(r.note) : `<span class="small">No note.</span>`}</div>
          <div class="row">
            <a href="#/analysis?fen=${encodeURIComponent(r.fen)}"><button>Analyse</button></a>
            ${r.drill_id ? "" : `<button data-drill="${r.id}">Add to puzzles</button>`}
            <button class="ghost" data-edit="${r.id}">Edit note</button>
            <button class="ghost" data-del="${r.id}">Delete</button>
          </div>
        </div></div>`).join("")}</div>`
        : `<div class="empty small">Open <a href="#/games">a game</a>, <a href="#/repertoire">a lesson</a> or the <a href="#/analysis">analysis board</a> and press ★ Save.</div>`}
    </div>
    <div class="card" style="margin-top:28px"><h2>Analyses</h2>
      ${ans.length ? `<table><tr><th>Name</th><th>Last changed</th><th></th></tr>${ans.map((a) => `<tr>
        <td><img class="fig" src="/static/pieces/${a.side}K.svg" alt=""> ${esc(a.name)}${a.game_id ? ` <span class="small">from a game</span>` : ""}</td>
        <td class="small">${ago(a.updated_at)}</td>
        <td class="r"><a href="#/analysis/${a.id}"><button>Open</button></a> <button class="ghost" data-adel="${a.id}">Delete</button></td></tr>`).join("")}</table>`
        : `<div class="empty small">Explore a position on the <a href="#/analysis">analysis board</a> and press ★ Save analysis.</div>`}
    </div>`;
  $view.querySelectorAll("[data-drill]").forEach((b) => (b.onclick = async () => {
    b.disabled = true;
    b.textContent = "Asking Stockfish…";
    try { await post(`/api/saved/${b.dataset.drill}/drill`); toast("Added to your puzzles."); routes.saved(); pollStatus(); } catch (e) { toast(e.message); b.disabled = false; }
  }));
  $view.querySelectorAll("[data-edit]").forEach((b) => (b.onclick = () => {
    const item = b.closest(".saved-item");
    const r = rows.find((x) => x.id === +b.dataset.edit);
    item.querySelector(".saved-note").innerHTML = `<textarea rows="6" style="width:100%">${esc(r.note)}</textarea><div class="row"><button class="primary">Save note</button></div>`;
    item.querySelector(".saved-note button").onclick = async () => {
      await api(`/api/saved/${r.id}`, { method: "PATCH", body: { note: item.querySelector(".saved-note textarea").value } });
      routes.saved();
    };
  }));
  $view.querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => {
    if (!await askInline(b, "Delete this saved position?")) return;
    await api(`/api/saved/${b.dataset.del}`, { method: "DELETE" });
    routes.saved();
  }));
  $view.querySelectorAll("[data-adel]").forEach((b) => (b.onclick = async () => {
    if (!await askInline(b, "Delete this analysis?")) return;
    await api(`/api/analyses/${b.dataset.adel}`, { method: "DELETE" });
    routes.saved();
  }));
};

routes.branches = async (_, params) => {
  const side = params.side === "b" ? "b" : "w";
  const path = params.path?.split(" ").filter(Boolean) || [];
  const saved = params.saved === "1";
  const link = (moves, color = side, only = saved, test = false) => `#/branches?${new URLSearchParams({
    side: color, path: moves.join(" "), saved: only ? "1" : "0", test: test ? "1" : "0",
  })}`;
  const target = location.hash;
  $view.innerHTML = `<p>Loading opening moves…</p>`;
  let node;
  try {
    node = await api(`/api/branches?${new URLSearchParams({side, path: path.join(" "), saved_only: saved})}`);
  } catch (error) {
    if (location.hash === target) $view.innerHTML = `<p>${esc(error.message)}</p><a href="#/branches">Start over</a>`;
    return;
  }
  if (location.hash !== target) return;
  const mine = node.turn === side;
  const test = params.test === "1" && mine && !node.over;
  const book = node.options.filter(option => option.branches).sort((left, right) => (right.saved || 0) - (left.saved || 0));
  const other = node.options.filter(option => !option.branches);
  const choice = option => `<a class="branch" href="${link([...path, option.uci], side, saved, !mine && !option.branches)}">
    <b>${san(option.san)}</b><span>${option.games ? plural(option.games, "game") : "Not played"}${mine && option.errors ? ` · ${plural(option.errors, "error")}` : ""}</span>
    <span>${option.saved ? (option.runs ? `${option.perfect}/${option.runs} clean runs` : "Not trained") : option.branches ? plural(option.branches, "line") : mine ? "Explore" : "Try a reply"}</span></a>`;
  const chapters = node.chapters.map(chapter => `<div class="branch-chapter">${esc(chapter.title)}<div class="row">
    ${chapter.lesson ? `<a href="#/lesson/${chapter.lesson}?ch=${chapter.chapter}">Study chapter</a>` : ""}
    ${chapter.line ? `<a href="#/line/${chapter.line.id}">Train · ${chapter.line.perfect}/${chapter.line.reps} clean</a>` : ""}</div></div>`);
  const actions = `<div class="row"><a href="#/play?fen=${encodeURIComponent(node.fen)}&color=${side}">Play from here</a>
    <a href="#/analysis?fen=${encodeURIComponent(node.fen)}">Analyse</a></div>`;
  $view.innerHTML = `<div class="drill-head"><h1>Move tree</h1><div class="row">
    <a href="${link([], side === "w" ? "b" : "w")}">Switch to ${side === "w" ? "Black" : "White"}</a>
    <label><input id="branch-saved" type="checkbox" ${saved ? "checked" : ""}> Saved lines only</label></div></div>
    <div class="boardpage"><div><div id="branch-board"></div><div class="row branch-path">
      <a href="${link([])}">Start</a>${node.notation.map((move, index) => `<a href="${link(path.slice(0, index + 1))}">${lineText([move], index)}</a>`).join("")}
      ${path.length ? `<a href="${link(path.slice(0, -1))}">Back</a>` : ""}</div></div>
    <section class="card" id="branch-panel"><h2>${node.over ? "Game over" : test ? "Outside the line" : mine ? "Your move" : "Opponent replies"}</h2>
      ${test ? `<p>What would you play as ${side === "w" ? "White" : "Black"}? Try a move on the board to check it with Stockfish.</p><a href="${link(path)}">Explore instead</a>` : `
      ${node.notes.length ? `<div class="lesson-note">${node.notes.map(esc).join("<br>")}</div>` : ""}
      ${book.length ? book.map(choice).join("") : `<p>${saved && !node.saved_count ? "No saved lines from the starting position for this colour." : "No more book moves here."}</p>`}
      ${other.length ? `<h3>${mine ? "Other moves you played" : "Outside the line in your games"}</h3>${other.map(choice).join("")}` : ""}
      ${chapters.length ? `<details ${chapters.length < 4 ? "open" : ""}><summary>${plural(chapters.length, "matching line")}</summary>${chapters.join("")}</details>` : ""}
      ${actions}`}</section></div>`;
  const panel = document.getElementById("branch-panel");
  document.getElementById("branch-saved").onchange = () => { location.hash = link(path, side, !saved); };
  const board = new Board(document.getElementById("branch-board"), { orientation: side, onMove: async uci => {
    if (!test) {
      location.hash = link([...path, uci], side, saved, !mine && !book.some(option => option.uci === uci));
      return;
    }
    panel.innerHTML = "Checking your reply…";
    try {
      const result = await post("/api/check-move", { fen: node.fen, uci });
      if (!panel.isConnected) return;
      board.set({ fen: node.fen, legal: [], arrows: [{ uci, color: YOURS }], last: null });
      if (result.best && result.best.uci !== uci) board.setArrows([{ uci, color: YOURS }, { uci: result.best.uci, color: BEST }]);
      panel.innerHTML = `<h2>${result.loss <= 0.03 ? "Your reply works" : "Check their response"}</h2>
        ${result.reply ? `<p>They can answer ${san(result.reply.san)}. Your move gives up ${pct(result.loss, 1)} win chance.</p>` : ""}
        ${result.best ? `<p>Stockfish's choice: ${san(result.best.san)}.</p>` : ""}
        ${result.reply_line?.length ? `<p class="small">After your move: ${result.reply_line.map(san).join(" ")}</p>` : ""}
        <div class="row"><a href="${link([...path, uci])}">Continue your line</a><button>Try again</button></div>${actions}`;
      panel.querySelector("button").onclick = () => route();
      register();
    } catch (error) {
      if (panel.isConnected) {
        panel.innerHTML = `<p>${esc(error.message)}</p><a href="${link(path)}">Explore this position</a>`;
        board.set({ fen: node.fen, legal: node.legal, movable: node.turn, last: null });
      }
    }
  }});
  board.set({ fen: node.fen, legal: node.legal, movable: node.over ? null : node.turn, last: path.at(-1) });
  board.setCheck(node.check);
  function register() {
    setTeacher(() => ({ label: "Move tree", context: { kind: "lesson", fen: node.fen, moves: path, user_color: side,
      note: node.notes.join(" ") || "Explain the plan in this opening position." }, showMove: move => board.setArrows([{ uci: move, color: YOURS }]) }));
  }
  if (!test) register();
  cleanup = () => board.destroy();
  window.scrollTo(0, 0);
};

// ------------------------------------------------------------------ repertoire
routes.repertoire = async () => {
  $view.innerHTML = `<div class="empty">Loading…</div>`;
  // The game filter sentence is hidden here, so the opening habits come from all your games.
  let [r, lessons] = await Promise.all([api("/api/repertoire"), api("/api/lessons")]);
  const allTags = sortTags([...lessons, ...r.leaks, ...r.lines].flatMap((x) => x.tags || []));
  const none = `<p class="small tag-none" hidden>Nothing here has all the selected tags.</p>`;
  const own = lessons.filter((l) => l.custom);
  lessons = lessons.filter((l) => !l.custom);
  $view.innerHTML = `<div id="rep-root"><div class="rep-head"><h1>Your repertoire</h1>
      <button id="rep-add-btn" aria-expanded="false" aria-controls="rep-add">Add repertoire</button></div>
    <p class="sub">Explore your lines as <a href="#/branches?side=w">White</a> or <a href="#/branches?side=b">Black</a>. Try a reply when your opponent leaves the book.</p>
    <section class="rep-add" id="rep-add" hidden aria-labelledby="rep-add-title"></section>
    ${own.length ? `<section class="rep-own" data-tag-group><h2>Your own repertoires</h2>${none}<div class="active-lessons">${lessonCards(own)}</div></section>`
      : `<section class="rep-bring"><h2>Bring your own repertoire</h2>
        <p>Already have prep? Import it and Second turns every line into a lesson you can study and drill, alongside the built-in ones.</p>
        <div class="row"><button type="button" data-rep-open="search">Find an opening or study</button><button type="button" data-rep-open="pgn">Paste a PGN</button><button type="button" data-rep-open="games">Build one from my games</button></div></section>`}
    <details class="rep-filter"><summary>Filter by tag</summary>${tagBar(allTags)}</details>
    ${lessons.some(item => item.added) ? `<div class="active-lessons">${lessonCards(lessons.filter(item => item.added))}</div>` : ""}
    <details class="library" ${lessons.some(item => item.added) ? "" : "open"}><summary>Opening library · ${lessons.filter(item => !item.added).length} more lessons</summary>
      <div class="grid cols-2 lessons">
        <div data-tag-group><h3>As White</h3>${lessonCards(lessons.filter((l) => !l.added && l.side === "w"))}${none}</div>
        <div data-tag-group><h3>As Black</h3>${lessonCards(lessons.filter((l) => !l.added && l.side === "b"))}${none}</div>
      </div>
    </details>
    <div class="card" style="margin-top:28px" data-tag-group><h2>Opening habits to fix</h2>${none}
      ${r.leaks.length ? `<div class="rep">${r.leaks.map((l) => `<div class="rep-item" ${tagData(l.tags)}>
        ${miniBoard(l.fen, l.side, [{ uci: l.best, color: BEST }])}
        <div>${tagChips(l.tags)}<div class="rep-line">${lineText(l.line_san.slice(0, -1))} <b class="rep-fix">${lineText([l.line_san[l.line_san.length - 1]], l.line_san.length - 1)}</b></div>
          <p class="small">Wrong here ${times(l.missed)}${l.reached > l.missed ? ` out of ${l.reached}` : ""}: you played ${playedList(l)}. ${l.opening ? esc(openingName(l.opening)) + "." : ""}</p>
          <div class="row">${l.saved ? `<a href="#/line/${l.saved.id}"><button>Train this line</button></a>` : `<button data-learn="${esc(l.epd)}">Learn this line</button>`}
            <a href="#/analysis?fen=${encodeURIComponent(l.fen)}"><button class="ghost">Analyse</button></a></div></div></div>`).join("")}</div>`
        : `<div class="empty small">No repeated opening mistakes yet.</div>`}
    </div>
    <div class="card" style="margin-top:28px" data-tag-group><h2>Your lines</h2>${none}
      ${r.lines.length ? `<table><tr><th>Line</th><th>Moves</th><th class="r">Due</th><th class="r">Runs</th><th>Last trained</th><th></th></tr>
        ${r.lines.map((x) => `<tr ${tagData(x.tags)}><td><img class="fig" src="/static/pieces/${x.side}K.svg" alt=""> ${esc(x.name)}<div>${tagChips(x.tags)}</div></td>
          <td class="small">${lineText(x.san.slice(0, 10))}${x.san.length > 10 ? " …" : ""}</td>
          <td class="r">${x.due}</td><td class="r">${x.reps}${x.reps ? ` (${x.perfect} clean)` : ""}</td><td class="small">${x.last_trained_at ? ago(x.last_trained_at) : "never"}</td>
          <td class="r"><a href="#/line/${x.id}"><button>Train</button></a>${x.analysis_id ? ` <a href="#/analysis/${x.analysis_id}"><button class="ghost">Analysis</button></a>` : ""} <button class="ghost" data-del="${x.id}">Delete</button></td></tr>`).join("")}</table>`
        : `<div class="empty small">No saved lines yet. Learn one above, or open the <a href="#/analysis">analysis board</a>, explore a line and press “Train this line”.</div>`}
    </div></div>`;
  useTagFilter(document.getElementById("rep-root"), "rep-tags");
  import("./repertoire.js").then((m) => m.mountRepertoire({
    root: document.getElementById("rep-root"), api, post, esc, san, toast, tagLabel, styleTags: STYLE_ORDER, own, reload: () => routes.repertoire(),
  }));
  // No board here: the teacher gets the repertoire itself (lessons, your openings, habits, lines) from the server.
  setTeacher(() => ({
    context: { fen: START, kind: "repertoire", title: "lessons, your openings, habits and lines", user_color: null },
    label: "Your repertoire",
    quick: [
      "Which openings should I focus on, based on my games?",
      "Suggest a low-theory repertoire for me as Black.",
      "Which of my opening habits costs me most, and how do I fix it?",
      "Which lesson should I learn next?",
      "Do my White and Black openings fit together?",
    ],
  }), { save: false });
  $view.querySelectorAll("[data-learn]").forEach((b) => (b.onclick = async () => {
    const l = r.leaks.find((x) => x.epd === b.dataset.learn);
    const name = `${openingName(l.opening) || "Opening"}: ${l.line_san[l.line_san.length - 1]} on move ${l.move_no}`;
    const res = await post("/api/lines", { name, side: l.side, start_fen: null, moves: l.line, source: "repertoire" });
    location.hash = `#/line/${res.id}`;
  }));
  $view.querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => {
    if (!await askInline(b, "Delete this line and its exercises?")) return;
    await api(`/api/lines/${b.dataset.del}`, { method: "DELETE" });
    routes.repertoire();
  }));
};


// ------------------------------------------------------------------ opening tags
// Move tags ("vs 1.e4", "1...c5") are pills; style tags ("Solid", "Sharp") have square corners. All tags are neutral:
// colour is kept for the annotation symbols (?!, ?, ??) and results, so tags never compete with them.
const STYLE_ORDER = ["Solid", "Sharp", "Flexible", "System", "Open game", "Closed game", "Hypermodern", "Fianchetto", "Low theory", "Theory-heavy"];
const TAG_RE = /^(vs )?(1\.(?:\.\.)?)(.+)$/;
const tagLabel = (t) => { const m = TAG_RE.exec(t); return m ? `${m[1] || ""}${m[2].replace("...", "…")}${san(m[3])}` : esc(t); };
function tagChip(t) {
  const m = TAG_RE.exec(t);
  const label = tagLabel(t);
  return `<button type="button" class="otag ${m ? "mv" : "st"}" data-tag="${esc(t)}" title="Show only “${esc(t)}”">${label}</button>`;
}
const tagChips = (tags) => (tags && tags.length ? `<span class="otags">${tags.map(tagChip).join("")}</span>` : "");
const tagData = (tags) => `data-tags="${esc(JSON.stringify(tags || []))}"`;
function sortTags(tags) {
  const rank = (t) => { const m = TAG_RE.exec(t); return m ? (m[1] ? 1 : 0) * 100 + (m[2].length > 2 ? 50 : 0) : 1000 + STYLE_ORDER.indexOf(t); };
  return [...new Set(tags)].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
}
const tagBar = (tags) => `<div class="tagbar"><span class="small">Filter by tag</span>${tags.map(tagChip).join("")}
  <button type="button" class="ghost tag-clear" hidden>Clear</button><span class="small tag-count"></span></div>`;
// Clicking any tag inside `root` toggles it; items with data-tags must carry every selected tag to stay visible.
// Sections marked data-tag-group show their .tag-none note when everything in them is hidden.
function useTagFilter(root, storeKey) {
  let sel = new Set();
  try { sel = new Set(JSON.parse(sessionStorage.getItem(storeKey) || "[]")); } catch { /* ignore */ }
  const apply = () => {
    sessionStorage.setItem(storeKey, JSON.stringify([...sel]));
    let shown = 0, total = 0;
    root.querySelectorAll("[data-tags]").forEach((el) => {
      const ts = JSON.parse(el.dataset.tags);
      el.hidden = ![...sel].every((t) => ts.includes(t));
      total++; if (!el.hidden) shown++;
    });
    root.querySelectorAll(".otag[data-tag]").forEach((b) => b.classList.toggle("on", sel.has(b.dataset.tag)));
    root.querySelectorAll("[data-tag-group]").forEach((g) => {
      const none = g.querySelector(".tag-none");
      if (none) none.hidden = !sel.size || [...g.querySelectorAll("[data-tags]")].some((el) => !el.hidden);
    });
    root.querySelectorAll(".tag-clear").forEach((b) => (b.hidden = !sel.size));
    if (sel.size && root.id === "rep-root") {
      root.querySelector(".library").open = true;
      root.querySelector(".rep-filter").open = true;
    }
    root.querySelectorAll(".tag-count").forEach((c) => (c.textContent = sel.size ? `${shown} of ${total} shown` : ""));
  };
  root.addEventListener("click", (e) => {
    const b = e.target.closest(".otag[data-tag]");
    if (b) {
      e.preventDefault(); e.stopPropagation();
      const t = b.dataset.tag;
      if (sel.has(t)) sel.delete(t); else sel.add(t);
      apply();
    } else if (e.target.closest(".tag-clear")) { sel.clear(); apply(); }
  }, true);
  apply();
}

// ------------------------------------------------------------------ opening lessons
// "3...Bc5" -> "3…"; path items are "1.e4"-style labels for White moves, bare SAN for Black's.
const moveNo = (label) => label.replace(/[^.]+$/, "").replace("...", "…");
const pathMove = (x) => { const m = /^(\d+\.(?:\.\.)?)(.+)$/.exec(x); return m ? `${m[1].replace("...", "…")}${san(m[2])}` : san(x); };

const OWN_SOURCE = { pgn: "From a PGN", lichess: "From a Lichess study", games: "From your games", opening: "Built from master games" };
function lessonCards(list) {
  return list.map((l) => `<div class="lesson-card${l.custom ? " own" : ""}" ${tagData(l.tags)}>
    <div class="lesson-head"><img class="fig" src="/static/pieces/${l.side}K.svg" alt=""> <b class="lesson-title">${esc(l.title)}</b>${l.custom ? ` <span class="badge">Yours</span>` : ""}</div>
    ${l.custom ? `<div class="small own-source">${OWN_SOURCE[l.source] || "Imported"}</div>` : ""}
    ${l.added ? `<progress max="${l.chapters}" value="${l.trained}" aria-label="Chapters practised"></progress><span class="small">${l.trained} of ${l.chapters} chapters practised</span>` : ""}
    ${tagChips(l.tags)}
    ${l.summary ? `<p>${esc(l.summary)}</p>` : ""}
    <p class="small">${l.reached ? `In your games: ${l.reached} game${l.reached === 1 ? "" : "s"}, ${pct(l.score)} score${l.left_book ? `; you left the book ${times(l.left_book)}` : ""}.` : "You haven't played into it yet."}
      ${l.chapters} chapters${l.added ? `, ${l.added} in your repertoire` : ""}.</p>
    <a href="#/lesson/${l.id}"><button>${l.added ? "Continue" : "Open lesson"}</button></a>
    ${l.entry ? `<a href="#/branches?side=${l.side}&path=${encodeURIComponent(l.entry)}">Move tree</a>` : ""}
    ${l.custom ? `<div class="row rep-own-actions" data-rep="${esc(l.rep_id)}"><button type="button" class="ghost" data-act="rename">Rename</button><span class="share-wrap"><button type="button" class="ghost" data-act="share" aria-expanded="false">Share</button></span><button type="button" class="ghost" data-act="delete">Delete</button></div>` : ""}
  </div>`).join("");
}

routes.lesson = async ([id], params) => {
  const endpoint = `/api/lessons/${id}/branches`;
  const target = location.hash;
  const [L, repertoire] = await Promise.all([api(`/api/lessons/${id}`), api(endpoint)]);
  if (target !== location.hash) return;
  const side = L.side;
  const y = L.yours;
  let ci = Math.max(0, Math.min(Number.parseInt(params.ch) || 0, L.chapters.length - 1));
  let pos = Math.max(0, Math.min(Number.parseInt(params.pos) || 0, L.chapters[ci].plies.length));
  const palette = ["#78ab8b", "#779ed6", "#d6a257", "#b08cd1", "#d48178", "#54afba", "#c98eac", "#a4ae58"];
  const local = L.variations.filter(line => line.lesson === id);
  const color = line => palette[L.variations.indexOf(line) % palette.length];
  let previous = null;
  let free = null;
  $view.innerHTML = `<p class="small lesson-crumbs"><span><a href="#/repertoire">Openings</a> › ${L.custom || String(id).startsWith("u") ? "Your repertoires" : "Lessons"}</span><span class="share-wrap"><button type="button" class="ghost" id="ls-share" aria-expanded="false">Share</button></span></p>
    <h1>${esc(L.title)}</h1><details class="lesson-guide"><summary>Key ideas and your game history</summary><div id="ls-tags">${tagChips(L.tags)}</div><p class="sub">${esc(L.summary)}</p>
    <div class="grid cols-2" style="margin-bottom:30px">
      <div class="card"><h2>Key ideas</h2><ul class="ideas">${L.ideas.map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>
      <div class="card"><h2>In your games</h2>
        ${y.reached ? `<p class="small">You reached these lines in ${y.reached} games and scored ${pct(y.score)}.${y.deviations.length ? " Where you left the book on your own move:" : " You never left the book on your own move."}</p>
          <div class="devs">${y.deviations.map((d, k) => `<div class="dev" data-dev="${k}">
            ${miniBoard(d.fen, side, [{ uci: d.book_uci, color: BEST }, { uci: d.played_uci, color: BAD, opacity: 0.6 }])}
            <div class="small">After ${d.path.map(pathMove).join(" ")} you played <b>${moveNo(d.label)}${san(d.played)}</b> ${times(d.count)}${d.score != null ? ` (${pct(d.score)} score)` : ""}. The lesson plays <b>${moveNo(d.label)}${san(d.book)}</b>.</div></div>`).join("")}</div>`
          : `<p class="small">None of your games went into these lines yet. Learn them now and you'll be ready.</p>`}
      </div>
    </div></details>
    <div class="boardpage"><div><div class="ls-top"><div class="ls-stage"><div id="ls-eval" data-side="${side}" role="img"><i></i><span></span></div><div id="lsboard"></div></div>
      <div class="row lesson-step"><button id="ls-first" aria-label="First move">«</button><button id="ls-prev">‹ Back</button><button id="ls-next">Next move ›</button><button id="ls-last" aria-label="Last move">»</button></div>
      <div id="ls-plan-nav" role="group" aria-label="Plan steps" hidden><button type="button" data-go="-1">‹</button><p><span></span><b></b></p><button type="button" data-go="1">›</button></div></div>
      <div id="ls-plan-caption" hidden></div>
    </div><div class="card">
      <div id="ls-fork" hidden></div><p id="ls-plan-status" class="sr-only" role="status"></p><section id="ls-plan" aria-label="Opening plan" hidden></section><div id="ls-study">
      <details id="ls-picker"><summary id="ls-current"></summary>
      <div class="chapters" id="ls-chs">${L.chapters.map((c, k) => `<button data-ch="${k}" style="--line:${color(local[k])}" class="chap">${k + 1}. ${esc(c.title)}${c.line ? ` <span class="tag">in repertoire</span>` : ""}</button>`).join("")}</div></details>
      <button type="button" id="ls-plan-open">What's the plan?</button>
      <div id="ls-free" hidden></div><div id="ls-regular">
      <div id="ls-stats" class="small"></div>
      <div class="rep-line" id="ls-moves"></div>
      <div class="lesson-note" id="ls-note"></div>
      <div id="ls-options"></div>
      <div class="row" style="margin-top:16px" id="ls-actions"></div>
      </div><button id="ls-practice">Branch practice</button>
      <div id="ls-personal"></div></div>
    </div></div>`;
  const board = new Board(document.getElementById("lsboard"), { orientation: side });
  document.getElementById("ls-share").onclick = (e) => { const b = e.currentTarget; import("./repertoire.js").then((m) => m.toggleShare(b, `/api/lessons/${id}/pgn`, toast)); };
  const rail = document.getElementById("ls-eval");
  const scores = new Map();
  let scoreTimer, wanted, evaluating = false;
  function evaluate(fen) {
    wanted = fen;
    clearTimeout(scoreTimer);
    rail.style.visibility = fen ? "visible" : "hidden";
    if (!fen) return;
    const result = scores.get(fen) || repertoire.scores?.[fen.split(" ").slice(0, 4).join(" ")];
    const label = result ? `Stockfish · ${result.score} from White’s perspective` : "Evaluating…";
    rail.title = label;
    rail.setAttribute("aria-label", label);
    rail.querySelector("span").textContent = result?.score || "…";
    rail.querySelector("i").style.height = `${(result?.white ?? 0.5) * 100}%`;
    if (!result && !evaluating) scoreTimer = setTimeout(async () => {
      evaluating = true;
      try { scores.set(fen, await post("/api/lesson-score", {fen})); }
      catch {
        if (wanted === fen) {
          rail.querySelector("span").textContent = "–";
          rail.title = "Stockfish unavailable";
          rail.setAttribute("aria-label", rail.title);
        }
      } finally {
        evaluating = false;
        if (rail.isConnected && wanted && (wanted !== fen || scores.has(fen))) evaluate(wanted);
      }
    }, 100);
  }
  const lessonTeacher = () => {
    const ch = L.chapters[ci];
    const plies = ch.plies;
    const cur = pos ? plies[pos - 1] : null;
    return {
      context: {
        fen: pos < plies.length ? plies[pos].fen : ch.final_fen,
        moves: plies.slice(0, pos).map((p) => p.uci),
        played: pos < plies.length ? plies[pos].uci : null,
        kind: "lesson",
        title: `Opening lesson "${L.title}", chapter "${ch.title}"`,
        user_color: side,
        note: cur && cur.note ? `The lesson's note on ${cur.label}: ${cur.note}` : "",
      },
      label: cur ? `After ${moveNo(cur.label)}${san(cur.san)}` : "Starting position",
      showMove: (uci) => board.setArrows([{ uci, color: YOURS }]),
    };
  };
  document.getElementById("ls-tags").onclick = (e) => {
    const b = e.target.closest("[data-tag]");
    if (!b) return;
    sessionStorage.setItem("rep-tags", JSON.stringify([b.dataset.tag]));
    location.hash = "#/repertoire";
  };

  const fork = document.getElementById("ls-fork");
  const study = document.getElementById("ls-study");
  const freePanel = document.getElementById("ls-free");
  const regular = document.getElementById("ls-regular");
  const optionsPanel = document.getElementById("ls-options");
  const controls = $view.querySelector(".lesson-step");
  let busy = false;
  const plan = planMode({
    api, esc, san, toast, askInline, setTeacher, openTeacher, evaluate, board, study, controls, id, side, lesson: L,
    panel: document.getElementById("ls-plan"), caption: document.getElementById("ls-plan-caption"),
    nav: document.getElementById("ls-plan-nav"), status: document.getElementById("ls-plan-status"),
    getTeacher: () => teacherProvider,
    moveName: ply => `${moveNo(ply.label)}${san(ply.san)}`,
  });
  // Reply arrows that arrive or change while the plan is open belong to the lesson position waiting behind it.
  const paint = arrows => { if (!plan.hold(arrows)) board.setArrows(arrows); };
  document.getElementById("ls-plan-open").onclick = event => {
    if (busy) return;
    const cur = pos ? L.chapters[ci].plies[pos - 1] : null;
    plan.open({chapter: ci, opener: event.currentTarget, variation: free ? free.stack.at(-1).notation : null,
      back: free ? "Back to your variation" : cur ? `Back to ${moveNo(cur.label)}${san(cur.san)}` : "Back to the lesson"});
  };
  const button = (text, action, primary = false, parent = fork) => {
    const element = document.createElement("button");
    element.textContent = text;
    if (primary) element.className = "primary";
    element.onclick = () => run(action);
    parent.append(element);
    return element;
  };
  async function run(action) {
    if (busy) return;
    busy = true;
    fork.inert = true;
    study.inert = true;
    controls.inert = true;
    try { await action(); }
    catch (error) { toast(error.message); if (fork.isConnected) show(); }
    finally { busy = false; fork.inert = study.inert = controls.inert = false; }
  }
  function display(node, move, title, note) {
    plan.leave();
    study.hidden = true;
    controls.style.display = "none";
    fork.hidden = false;
    fork.innerHTML = "";
    button("‹ Return to lesson", show);
    fork.insertAdjacentHTML("beforeend", `<h2>${esc(title)}</h2><div class="rep-line">${lineText(node.notation)}</div>`);
    board.onMove = move ? uci => run(() => move(uci)) : null;
    board.set({fen: node.fen, legal: node.legal, movable: move && !node.over ? node.turn : null, last: node.path.at(-1), arrows: []});
    board.setCheck(node.check);
    evaluate(note ? node.fen : null);
    setTeacher(note ? () => ({label: title, context: {kind: "lesson", title: L.title, user_color: side,
      fen: node.fen, moves: node.path, note}, showMove: uci => board.setArrows([{uci, color: YOURS}])}) : null);
  }
  async function advance(node, uci) {
    board.movable = null;
    const next = await post("/api/move", {fen: node.fen, uci});
    return {...next, path: [...node.path, uci], notation: [...node.notation, next.san]};
  }
  async function save(node, prefer = false) {
    Object.assign(repertoire, await post(endpoint, {moves: node.path, prefer}));
    toast(prefer ? "Preferred reply saved" : "Branch saved for practice");
  }
  function matching(path) {
    return [local[ci], ...local.filter(line => line !== local[ci]), ...L.variations.filter(line => line.lesson !== id)]
      .filter(line => path.every((move, index) => line.moves[index] === move));
  }
  function choose(line, depth) {
    if (line.lesson !== id) {
      history.replaceState(null, "", `#/lesson/${id}?ch=${ci}&pos=${pos}`);
      location.hash = `#/lesson/${line.lesson}?ch=${line.chapter}&pos=${depth}&from=${id}:${ci}:${pos}`;
      return;
    }
    if (line.chapter !== ci) previous = {ci, pos};
    ci = line.chapter;
    pos = depth;
    show();
  }
  function follow(root, uci, original) {
    const path = [...root.path, uci];
    const [line] = matching(path);
    if (line) return choose(line, path.length);
    return advance(root, uci).then(next => explore(root, [next], original));
  }
  function replyList(panel, node, play) {
    const arrows = [];
    const add = (uci, name, title, reason, tint, selected = false) => {
      if (arrows.some(arrow => arrow.uci === uci)) return;
      const used = value => arrows.some(arrow => arrow.color === value);
      const shade = tint && !used(tint) ? tint : palette.find(value => !used(value)) || YOURS;
      const arrow = {uci, color: shade, opacity: 0.76};
      arrows.push(arrow);
      const option = document.createElement("button");
      option.className = "ls-choice";
      option.dataset.move = uci;
      option.style.setProperty("--line", shade);
      option.setAttribute("aria-pressed", String(selected));
      option.innerHTML = `<b>${lineText([name], node.path.length)}</b><span>${esc(title)}${selected ? " · Current" : ""}
        ${reason ? `<small>${esc(reason)}</small>` : ""}</span>`;
      option.onclick = () => run(() => play(uci));
      option.onmouseenter = option.onfocus = () => paint([arrow]);
      option.onmouseleave = option.onblur = () => { if (option.isConnected && fork.hidden) paint(arrows); };
      panel.insertBefore(option, panel.querySelector("[data-engine-replies]"));
    };
    const more = () => {
      const trigger = document.createElement("button");
      trigger.dataset.engineReplies = "";
      trigger.textContent = "Show Stockfish alternatives";
      trigger.onclick = async () => {
        trigger.disabled = true;
        trigger.textContent = "Checking replies…";
        try {
          const result = await post("/api/hint", {fen: node.fen, depth: 12});
          if (!trigger.isConnected || !fork.hidden || (plan.fen() ?? board.fen) !== node.fen) return;
          const before = arrows.length;
          for (const move of result.best) {
            if (move.loss <= 0.03) add(move.uci, move.san, "Stockfish", move.line.slice(0, 5).join(" "));
          }
          paint(arrows);
          if (before === arrows.length) trigger.textContent = "No other close replies found";
          else trigger.remove();
        } catch (error) {
          toast(error.message);
          trigger.textContent = "Retry Stockfish";
          trigger.disabled = false;
        }
      };
      panel.append(trigger);
    };
    return {arrows, add, more};
  }
  function explore(root, stack, original = null) {
    if (!fork.isConnected) return;
    if (!stack.length) return show();
    plan.leave();
    const node = stack.at(-1);
    free = {root, stack, original};
    regular.hidden = true;
    freePanel.hidden = false;
    freePanel.innerHTML = `<div class="rep-line">${lineText(node.notation)}</div><p class="lesson-note"><b>Personal variation</b><br>${node.over ? `Game over: ${esc(node.result)}` : node.turn === side ? "Play your response." : "Play the opponent’s reply on the board."}</p>`;
    const action = (label, fn, primary) => button(label, fn, primary, freePanel);
    const known = repertoire.nodes[node.epd];
    const comparison = original && stack.length ? `Compare ${stack[0].san} with the lesson move ${original} after ${root.notation.join(" ") || "the initial position"}.` : "";
    const play = async uci => {
      const [line] = matching([...node.path, uci]);
      if (line) return choose(line, node.path.length + 1);
      explore(root, [...stack, await advance(node, uci)], original);
    };
    board.onMove = uci => run(() => play(uci));
    board.set({fen: node.fen, legal: node.legal, movable: node.over ? null : node.turn, last: node.path.at(-1), arrows: []});
    board.setCheck(node.check);
    evaluate(node.fen);
    setTeacher(() => ({label: "Personal variation", context: {kind:"lesson", title:L.title, user_color:side,
      fen:node.fen, moves:node.path, note:comparison}, showMove: uci => board.setArrows([{uci, color:YOURS}])}));
    document.getElementById("ls-next").disabled = true;
    document.getElementById("ls-last").disabled = true;
    const history = known?.history || [];
    const options = new Map(Object.entries(known?.choices || {}));
    const replies = replyList(freePanel, node, play);
    for (const item of history) options.set(item.uci, item.san);
    for (const [uci, name] of options) {
      if (node.turn === side) {
        replies.add(uci, name, "Repertoire reply", known.review?.preferred === uci ? "Preferred" : "");
        continue;
      }
      const count = history.find(item => item.uci === uci)?.games;
      action(`${name}${count ? ` · ${plural(count, "game")}` : ""}${!known.choices[uci] ? " · Gap" : ""}`, () => play(uci));
    }
    if (node.turn === side && !node.over) {
      board.setArrows(replies.arrows);
      replies.more();
    }
    action("Resume chapter", show);
    if (node.turn !== side) action("Save branch", async () => { await save(node); library(); }, true);
    if (!node.over && node.turn !== side) action("Stockfish reply", async () => {
      const previous = stack.at(-2) || root;
      const result = await post("/api/check-move", {fen: previous.fen, uci: node.path.at(-1)});
      if (result.reply) action(`Play ${result.reply.san}`, () => play(result.reply.uci));
    });
    action("Ask teacher", () => openTeacher({question: `${comparison} What changed, what is threatened, and does my original plan still work?`}));
  }
  function practice(real) {
    const cards = Object.values(repertoire.nodes).filter(node => node.review && node.path.length);
    const pool = cards.filter(node => !real || node.games);
    const due = pool.filter(node => !(node.review.due > Date.now()/1000));
    const queue = due.length ? due : pool;
    const total = Math.min(10, queue.length);
    if (!total) return toast("No replies to practise yet");
    let score = 0;
    let number = 0;
    function next() {
      number++;
      const weights = queue.map(node => real ? node.games : 1);
      let draw = Math.random() * weights.reduce((sum, weight) => sum + weight, 0);
      const [node] = queue.splice(weights.findIndex(weight => (draw -= weight) < 0), 1);
      const title = `${real ? "Real-game" : "Branch"} practice · ${number}/${total}`;
      display(node, async uci => {
        const after = await advance(node, uci);
        const result = await post(`/api/lessons/${id}/answer`, {fen: node.fen, uci});
        if (!fork.isConnected) return;
        node.review = result.review;
        if (result.correct) score++;
        const preferred = node.choices[node.review.preferred];
        const answers = Object.values(node.choices).join(", ");
        const note = `I played ${after.san}. ${result.grade}. Repertoire: ${answers}.`;
        display(after, null, title, note);
        fork.insertAdjacentHTML("beforeend", `<p class="lesson-note">${san(after.san)} · ${result.grade}<br>Repertoire: ${esc(answers)}${preferred ? ` · Preferred: ${san(preferred)}` : ""}${result.engine?.reply ? `<br>Strongest reply: ${san(result.engine.reply.san)}` : ""}</p>
          <p class="small">${score}/${number} sound · ${node.review.streak} in a row here · Review ${date(node.review.due)}</p>`);
        button(number < total ? "Next position" : "Finish", number < total ? next : show, true);
        if (result.correct && node.review.preferred !== uci) button("Prefer my move", () => save(after, true));
        button("Ask teacher", () => openTeacher({question: `${note} Compare the plans and show why my move works or fails.`}));
      }, title);
      fork.insertAdjacentHTML("beforeend", `<p class="lesson-note">${side === "w" ? "White" : "Black"} to move. How do you respond to ${san(node.notation.at(-1))}?</p>`);
    }
    next();
  }
  function library() {
    const parent = document.getElementById("ls-personal");
    parent.innerHTML = "";
    const gaps = [];
    const nodes = Object.values(repertoire.nodes);
    const cards = nodes.filter(node => node.review && node.path.length);
    for (const node of nodes) for (const item of node.history || []) {
      if (!node.choices[item.uci] && !matching([...node.path, item.uci]).length) gaps.push({node, item});
    }
    const due = cards.filter(node => !(node.review.due > Date.now()/1000)).length;
    parent.innerHTML = `<p class="small">${cards.length} decisions · ${due} due or new</p>`;
    if (cards.some(node => node.games)) button("Real-game practice", () => practice(true), false, parent);
    if (repertoire.personal.length) parent.insertAdjacentHTML("beforeend", "<h3>My branches</h3>");
    for (const path of repertoire.personal) {
      const start = nodes.find(node => !node.path.length);
      button(path.notation.join(" "), () => {
        const stack = [];
        for (const [index, uci] of path.moves.entries()) {
          const epd = (stack.at(-1) || start).children[uci];
          stack.push({...repertoire.nodes[epd] || path.end, epd, san: path.notation[index],
            path: path.moves.slice(0,index+1), notation: path.notation.slice(0,index+1)});
        }
        explore(start, stack);
      }, false, parent);
      const drop = async () => {
        Object.assign(repertoire, await api(endpoint, {method:"DELETE", body:{moves:path.moves}}));
        library();
      };
      const remove = button("Remove", drop, false, parent);
      // Ask before run() makes the panel inert, so the inline question can still be answered.
      remove.onclick = async () => {
        if (!busy && await askInline(remove, "Remove this branch from practice?", "Remove")) run(drop);
      };
    }
    if (gaps.length) parent.insertAdjacentHTML("beforeend", "<h3>Uncovered replies in your games</h3>");
    for (const {node, item} of gaps.sort((left,right) => right.item.games - left.item.games).slice(0,5)) {
      button(`${node.notation.slice(-3).join(" ")} → ${item.san} · ${plural(item.games, "game")}`,
        () => follow(node, item.uci, Object.values(node.choices)[0]), false, parent);
    }
  }
  document.getElementById("ls-practice").onclick = () => practice(false);
  function variations(plies) {
    const active = local[ci];
    const depth = pos;
    const ply = plies[depth];
    const back = () => { pos = depth - 1; show(); };
    if (!ply) {
      board.onMove = null;
      optionsPanel.innerHTML = `<h3>End of this variation</h3>`;
      button("Review last move", back, false, optionsPanel);
      return [];
    }
    const root = {...repertoire.nodes[ply.epd], fen: ply.fen,
      path: active.moves.slice(0, depth), notation: active.notation.slice(0, depth)};
    const play = uci => follow(root, uci, ply.san);
    board.onMove = uci => run(() => play(uci));
    const choices = new Map();
    for (const line of matching(root.path)) {
      const move = line.moves[depth];
      if (move && !choices.has(move)) choices.set(move, line);
    }
    const mine = root.turn === side;
    const replies = replyList(optionsPanel, root, play);
    const label = root.turn === "w" ? "White" : "Black";
    optionsPanel.innerHTML = `<h3>${mine ? (depth ? "Your replies" : "Your first move") : `What if ${label} plays…`}</h3>`;
    for (const [uci, line] of choices) {
      const selected = line === active;
      const continuations = matching([...root.path, uci]);
      const next = line.notation[depth + 1];
      const shared = continuations.find(other => other.lesson === line.lesson && other.notes[depth]);
      const reason = shared?.notes[depth] || (next && line.notes[depth + 1] ? `${next}: ${line.notes[depth + 1]}` : "");
      const title = continuations.length > 1 && choices.size > 1 ? line.opening : line.title;
      replies.add(uci, line.notation[depth], title, reason || (next ? `Continue with ${next}.` : ""), color(line), selected);
    }
    if (mine) {
      for (const [uci, name] of Object.entries(root.choices)) {
        replies.add(uci, name, "Repertoire reply", root.review?.preferred === uci ? "Preferred" : "");
      }
      replies.more();
      if (depth) button("Change opponent’s move", back, false, optionsPanel);
    } else optionsPanel.insertAdjacentHTML("beforeend", `<p class="small">Or play a different move on the board.</p>`);
    for (const item of root.history || []) {
      if (!choices.has(item.uci)) button(`${item.san} · ${plural(item.games, "game")}`, () => follow(root, item.uci, plies[depth].san), false, optionsPanel);
    }
    if (previous) button("‹ Previous variation", () => {
      ({ci, pos} = previous);
      previous = null;
      show();
    }, false, optionsPanel);
    else if (params.from) {
      const [source, chapter, ply] = params.from.split(":");
      const origin = L.variations.find(line => line.lesson === source && line.chapter === +chapter);
      if (origin) button(`‹ Back to ${origin.opening}`, () => {
        location.hash = `#/lesson/${origin.lesson}?ch=${origin.chapter}&pos=${Number(ply) || 0}`;
      }, false, optionsPanel);
    }
    return replies.arrows;
  }
  function show() {
    if (!study.isConnected) return;
    plan.leave();
    free = null;
    regular.hidden = false;
    freePanel.hidden = true;
    document.getElementById("ls-picker").open = false;
    document.getElementById("ls-next").disabled = document.getElementById("ls-last").disabled = pos === L.chapters[ci].plies.length;
    const ch = L.chapters[ci];
    const plies = ch.plies;
    const fen = pos < plies.length ? plies[pos].fen : ch.final_fen;
    if (!fork.hidden || !document.getElementById("ls-personal").hasChildNodes()) library();
    fork.hidden = true;
    study.hidden = false;
    controls.style.display = "";
    study.style.setProperty("--line", color(local[ci]));
    document.getElementById("ls-current").textContent = ch.title;
    setTeacher(lessonTeacher);
    board.set({ fen, legal: plies[pos]?.legal || [], movable: plies[pos]?.turn || null,
      last: pos ? plies[pos - 1].uci : null, arrows: variations(plies) });
    board.setCheck(pos > 0 && /[+#]$/.test(plies[pos - 1].san));
    evaluate(fen);
    document.querySelectorAll("#ls-chs .chap").forEach((b) => b.classList.toggle("on", +b.dataset.ch === ci));
    document.getElementById("ls-moves").innerHTML = plies.map((p, k) => {
      const num = p.turn === "w" ? `<span class="no">${p.label.split(".")[0]}.</span>` : k === 0 ? `<span class="no">${p.label.split(".")[0]}…</span>` : "";
      return `${num}<a href="#" data-pos="${k + 1}" class="mv${k + 1 === pos ? " cur" : ""}${p.turn === side ? " mine" : ""}${p.note ? " noted" : ""}">${san(p.san)}</a>`;
    }).join(" ");
    const cur = pos ? plies[pos - 1] : null;
    document.getElementById("ls-note").innerHTML = cur
      ? `<b>${esc(cur.label.replace(/[^.]+$/, ""))}${san(cur.san)}</b> ${cur.note ? esc(cur.note) : `<span class="small">${cur.turn === side ? "Your move in this line." : "Your opponent's move."}</span>`}`
      : `<span class="small">Step through the line with Next move or the arrow keys. Moves with an explanation are underlined; yours are in bold.</span>`;
    const st = ch.stats;
    document.getElementById("ls-stats").innerHTML = st.reached
      ? `You reached this line in ${st.reached} game${st.reached === 1 ? "" : "s"} (${pct(st.score)})${st.completed ? `, followed it to the end ${times(st.completed)}` : ""}.`
      : "";
    document.getElementById("ls-actions").innerHTML = ch.line
      ? `<a href="#/line/${ch.line.id}"><button class="primary">Practise this chapter</button></a><span class="small">In your repertoire${ch.line.reps ? `, trained ${times(ch.line.reps)}` : ", not trained yet"}.</span>`
      : `<button class="primary" id="ls-add">Practise this chapter</button><button id="ls-addall" class="ghost">Add all ${L.chapters.length} chapters to my repertoire</button>`;
    const add = document.getElementById("ls-add");
    if (add) add.onclick = async () => { const r = await post(`/api/lessons/${id}/add`, { chapter: ci }); location.hash = `#/line/${r.ids[0]}`; };
    const all = document.getElementById("ls-addall");
    if (all) all.onclick = async () => { await post(`/api/lessons/${id}/add`, {}); toast("All chapters added: they're now in your daily session."); if (!study.isConnected) return; if (cleanup) { cleanup(); cleanup = null; } routes.lesson([id], { ch: ci }); };
    document.querySelectorAll("#ls-moves [data-pos]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); pos = +a.dataset.pos; show(); }));
  }
  const step = (delta) => {
    if (!fork.hidden || busy || plan.fen()) return;
    if (free) {
      if (delta < 0) explore(free.root, free.stack.slice(0, -1), free.original);
      return;
    }
    pos = Math.max(0, Math.min(L.chapters[ci].plies.length, pos + delta));
    show();
  };
  document.getElementById("ls-next").onclick = () => step(1);
  document.getElementById("ls-prev").onclick = () => step(-1);
  document.getElementById("ls-first").onclick = () => { pos = 0; show(); };
  document.getElementById("ls-last").onclick = () => { pos = L.chapters[ci].plies.length; show(); };
  document.querySelectorAll("#ls-chs .chap").forEach(element => element.onclick = () => {
    const line = local[+element.dataset.ch];
    const split = line.moves.findIndex((move, index) => move !== local[ci].moves[index]);
    choose(line, split < 0 ? pos : Math.min(pos, split + 1));
  });
  $view.querySelectorAll("[data-dev]").forEach((el) => (el.onclick = () => {
    const d = y.deviations[+el.dataset.dev];
    ci = d.chapter;
    pos = L.chapters[ci].plies.findIndex((p) => p.uci === d.book_uci && p.fen === d.fen) + 1 || 0;
    show();
    document.getElementById("lsboard").scrollIntoView({ behavior: "smooth", block: "center" });
  }));
  const key = (e) => {
    if (e.target.closest("input, textarea, select, dialog") || document.querySelector("dialog[open]")) return;
    if (plan.key(e)) return;
    if (e.key === "ArrowRight") step(1);
    else if (e.key === "ArrowLeft") step(-1);
  };
  window.addEventListener("keydown", key);
  window.addEventListener("keydown", plan.escape, true); // before focus mode and the teacher panel see the same Escape
  cleanup = () => {
    clearTimeout(scoreTimer);
    plan.destroy();
    board.destroy();
    window.removeEventListener("keydown", key);
    window.removeEventListener("keydown", plan.escape, true);
  };
  show();
};

// ------------------------------------------------------------------ line trainer
routes.line = async ([id]) => {
  const L = await api(`/api/lines/${id}`);
  const plies = L.plies;
  const startPly = plies.length ? plies[0].ply : 0;
  $view.innerHTML = `<h1>${esc(L.name)}</h1>
    <p class="sub">Play the line as ${L.side === "w" ? "White" : "Black"}. Your opponent's moves are played for you.${L.lesson ? ` From the lesson <a href="#/lesson/${L.lesson.split(":")[0]}?ch=${L.lesson.split(":")[1]}">${esc(L.lesson_title)}</a>.` : ""}</p>
    <div class="boardpage"><div id="lboard"></div><div class="card">
      <div id="l-status" style="font-weight:600;min-height:24px"></div>
      <div class="rep-line" id="l-moves" style="margin:10px 0"></div>
      <div class="lesson-note" id="l-note" hidden></div>
      <div id="l-fb" class="small"></div>
      <div class="row" style="margin-top:12px"><button id="l-hint">Show the move</button><button id="l-restart" class="ghost">Restart</button>
        <a href="#/repertoire"><button class="ghost">Repertoire</button></a>${L.analysis_id ? `<a href="#/analysis/${L.analysis_id}"><button class="ghost">Analysis</button></a>` : ""}</div>
    </div></div>`;
  let i = 0, mistakes = 0, wrongHere = 0, timer = null;
  const board = new Board(document.getElementById("lboard"), { orientation: L.side, onMove: (uci) => tryMove(uci) });
  const status = (t) => (document.getElementById("l-status").innerHTML = t);
  const shown = () => {
    document.getElementById("l-moves").innerHTML = lineText(plies.slice(0, i).map((p) => p.san), startPly);
    const last = i ? plies[i - 1] : null;
    const note = document.getElementById("l-note");
    note.hidden = !(last && last.note);
    if (last && last.note) note.innerHTML = `<b>${san(last.san)}</b> ${esc(last.note)}`;
  };

  function step() {
    shown();
    if (i >= plies.length) return done();
    const p = plies[i];
    board.set({ fen: p.fen, legal: p.turn === L.side ? p.legal : [], movable: p.turn === L.side ? L.side : null, last: i ? plies[i - 1].uci : null, arrows: [] });
    if (p.turn !== L.side) {
      status("Opponent to move…");
      timer = setTimeout(() => { i++; step(); }, 550);
    } else {
      wrongHere = 0;
      status("Your move");
    }
  }

  function tryMove(uci) {
    const p = plies[i];
    if (!p || p.turn !== L.side) return;
    if (uci === p.uci) {
      document.getElementById("l-fb").textContent = "";
      i++;
      step();
      return;
    }
    mistakes++;
    wrongHere++;
    document.getElementById("l-fb").innerHTML = `<span class="c-blunder">Not the move in your line.</span> ${wrongHere >= 2 ? `It's ${san(p.san)}.` : "Try again."}`;
    board.set({ fen: p.fen, legal: p.legal, movable: L.side, last: i ? plies[i - 1].uci : null, arrows: wrongHere >= 2 ? [{ uci: p.uci, color: BEST }] : [] });
  }

  async function done() {
    board.set({ fen: L.final_fen, legal: [], movable: null, last: plies.length ? plies[plies.length - 1].uci : null, arrows: [] });
    status(mistakes ? `Line complete, with ${mistakes} slip${mistakes === 1 ? "" : "s"}.` : "Line complete with no mistakes.");
    document.getElementById("l-fb").innerHTML = `<div class="row" style="margin-top:6px"><button class="primary" id="l-again">Again</button></div>`;
    document.getElementById("l-again").onclick = () => { i = 0; mistakes = 0; setTeacher(null); step(); };
    setTeacher(() => ({
      context: { fen: L.final_fen, start_fen: L.start_fen, moves: plies.map((p) => p.uci), kind: "line", title: `The player's repertoire line "${L.name}", just trained to the end`, user_color: L.side },
      label: `End of “${esc(L.name)}”`,
      showMove: (uci) => board.setArrows([{ uci, color: YOURS }]),
    }));
    try { await post(`/api/lines/${id}/result`, { mistakes }); pollStatus(); } catch { /* offline */ }
  }

  document.getElementById("l-hint").onclick = () => {
    const p = plies[i];
    if (!p || p.turn !== L.side) return;
    mistakes++;
    board.setArrows([{ uci: p.uci, color: BEST }]);
  };
  document.getElementById("l-restart").onclick = () => { clearTimeout(timer); i = 0; mistakes = 0; step(); };
  cleanup = () => clearTimeout(timer);
  step();
};

// ------------------------------------------------------------------ board vision (coach/static/vision.js)
routes.vision = async (_, params) => {
  const { visionView } = await import("./vision.js");
  const stop = await visionView($view, params, { api, post, esc, toast, Board });
  cleanup = stop;
};

// ------------------------------------------------------------------ analysis board (coach/static/analysis.js)
routes.analysis = async (parts, params) => {
  const { analysisView } = await import("./analysis.js");
  const ctx = { api, post, esc, san, toast, pct, Board, BEST, YOURS, BAD, setTeacher, START, saveDialog, openTeacher, askInline };
  const stop = await analysisView($view, parts, params, ctx);
  cleanup = typeof stop === "function" ? stop : null;
};

// ------------------------------------------------------------------ settings
// Teacher setup: a checklist from /api/teacher/status, and the commands that fix whatever is missing.
function teacherChecklist(t) {
  const item = (ok, label, detail) => `<li class="${ok ? "ok" : "bad"}"><span class="${ok ? "c-best" : "c-blunder"}" aria-hidden="true">${ok ? "✓" : "✗"}</span> <b>${label}</b> ${detail}</li>`;
  const out = [];
  if (t.node.ok) out.push(item(true, "Node.js", `v${esc(t.node.version)}`));
  else if (t.pi_path) out.push(item(true, "Node.js", `<span class="small">not needed: pi is installed</span>`));
  else out.push(item(false, "Node.js", `${t.node.version ? `v${esc(t.node.version)} is too old` : "not found"}: pi needs 22.19 or newer (<a href="https://nodejs.org/en/download" target="_blank" rel="noopener">nodejs.org</a>)`));
  out.push(t.pi_path
    ? item(!!t.version, "pi", `<code>${esc(t.pi_path)}</code>${t.version ? ` <span class="small">v${esc(t.version)}</span>` : ` <span class="c-blunder">doesn't run</span>`}`)
    : item(false, "pi", "not installed on the server"));
  if (t.pi_path) {
    out.push(t.ready_providers.length
      ? item(true, "Providers", t.ready_providers.map((p) => `<span class="badge">${esc(p)}</span>`).join(" "))
      : item(false, "Providers", `none logged in${t.list_error ? ` <span class="small">(${esc(t.list_error)})</span>` : ""}`));
  }
  if (t.ready) {
    const note = t.auto_picked ? ` <span class="small">${t.saved_model ? `(${esc(t.saved_model)} isn't available, so this was picked instead)` : "(picked automatically)"}</span>` : "";
    out.push(item(true, "Model", `<code>${esc(t.model)}</code>${note} · ${t.models.length} available · today ${t.today.answers} answer${t.today.answers === 1 ? "" : "s"}${t.today.cost ? `, $${t.today.cost.toFixed(4)}` : ""}`));
  }
  return out.join("");
}

function teacherSetup(t) {
  const cmd = (id, text) => `<div class="t-cmd"><code id="${id}">${esc(text)}</code><button type="button" class="ghost" data-copy="${id}">Copy</button></div>`;
  const providers = t.providers.filter((p) => !p.ready);
  const login = `<label class="small" for="t-prov">Provider</label> <select id="t-prov">${providers.map((p) => `<option value="${esc(p.id)}">${esc(p.id)}: ${esc(p.label)}</option>`).join("")}</select>
    ${cmd("t-login", `pi auth login ${providers.length ? providers[0].id : "<provider>"}`)}
    <p class="small">Or set the provider's API key (like <code>ANTHROPIC_API_KEY</code>) in the environment Second runs in.</p>`;
  const where = `<p class="small">Run these as the user that runs the Second server: pi keeps its logins in that user's <code>${esc(t.agent_dir || "~/.pi/agent")}</code>. Then press <b>Refresh</b>.</p>`;
  if (t.ready) return `<details class="t-more"><summary class="small">Log in to another provider</summary>${login}${where}</details>`;
  return `<div class="t-setup">
    <p><b>Recommended:</b> run the setup wizard in a terminal on the server. It installs pi, logs you in and picks a model.</p>
    ${cmd("t-wizard", t.install.wizard)}
    <p class="small">Or by hand:</p>
    <ol class="small">
      ${t.pi_path ? "" : `<li>Install pi (needs Node.js 22.19+): ${cmd("t-npm", t.install.npm)}</li>`}
      <li>Log in to a provider: ${login}</li>
    </ol>
    ${where}</div>`;
}

routes.settings = async () => {
  const [accs, s, status, pgnSum] = await Promise.all([api("/api/accounts"), api("/api/settings"), api("/api/status"), api("/api/import/pgn/summary")]);
  const themePref = localStorage.getItem("theme") || "study";
  $view.innerHTML = `<h1>Settings</h1><p class="sub">Add the accounts you play on, pick a theme, and tune the engine and the teacher.</p>
    <div class="card"><h2>Theme</h2>
      <div class="themes" role="radiogroup" aria-label="Theme">${THEMES.map((t) => `<label class="theme-pick${t.id === themePref ? " on" : ""}">
        <input type="radio" name="theme" value="${t.id}"${t.id === themePref ? " checked" : ""}>
        <span class="theme-sw">${t.sw.map((c) => `<i style="background:${c}"></i>`).join("")}</span>
        <b>${t.name}</b><span class="small">${t.note}</span></label>`).join("")}</div>
      <p class="small">Saved in this browser. Match the theme to the room: a light theme in daylight, a dark one at night.</p>
    </div>
    <div class="card" style="margin-top:16px"><h2>Add account</h2>
      <div class="row">
        <input id="a-in" aria-label="Account" placeholder="Username or Lichess or Chess.com profile URL" style="flex:1;min-width:min(320px,100%)">
        <select id="a-plat"><option value="auto">Auto-detect</option><option value="lichess">Lichess</option><option value="chesscom">Chess.com</option></select>
        <select id="a-max" title="How many of your most recent games to import first"><option value="">All games</option><option value="100">Last 100</option><option value="500" selected>Last 500</option><option value="2000">Last 2000</option></select>
        <button class="${accs.length ? "" : "primary"}" id="a-add">Add &amp; import</button>
      </div>
      <p class="small">With a bare username and "Auto-detect", both sites are checked and every match is added. You can import older games later.</p>
    </div>
    <div class="card" style="margin-top:16px"><h2>Accounts</h2>
      ${accs.length ? `<table class="accounts"><tr><th>Site</th><th>User</th><th class="r">Games</th><th class="r">Analysed</th><th>Last sync</th><th></th></tr>
        ${accs.map((a) => `<tr><td>${esc(a.platform_name)}</td><td><a href="${esc(a.profile_url)}" target="_blank" rel="noopener">${esc(a.username)}</a></td>
          <td class="r">${a.games}</td><td class="r">${a.analysed || 0}</td>
          <td class="small">${ago(a.last_sync_at)}${a.last_sync_error ? `<br><span class="c-blunder">${esc(a.last_sync_error)}</span>` : ""}</td>
          <td class="r"><button data-sync="${a.id}">Sync</button> <button data-back="${a.id}" title="Import games older than the oldest one you have">Import older</button> <button data-del="${a.id}" class="ghost">Remove</button></td></tr>`).join("")}</table>
        <div class="row" style="margin-top:10px"><button id="a-syncall">Sync all now</button></div>`
      : `<div class="empty">No accounts yet.</div>`}
    </div>
    <div class="card" style="margin-top:16px"><h2>ChessUp and other PGN files</h2>
      <p class="small">ChessUp has no online account to link, so export your games from the ChessUp app (Your Games → View All → a game → Export PGN, or copy it) and paste or drop them here. Online games you play on the board already show up in your Lichess or Chess.com account. Re-importing the same games is harmless: duplicates are skipped.</p>
      <div class="drop" id="p-drop">
        <textarea id="p-text" rows="7" placeholder="[Event &quot;ChessUp&quot;]&#10;[White &quot;You&quot;]&#10;[Black &quot;ChessUp Level 6&quot;]&#10;&#10;1. e4 e5 2. Nf3 …"></textarea>
        <div class="small">or <label class="link-btn">choose .pgn files<input type="file" id="p-file" accept=".pgn,.txt,text/plain" multiple hidden></label>, or drop them on the box</div>
      </div>
      <div class="row" style="margin-top:10px">
        <select id="p-src"><option value="chessup">From ChessUp</option><option value="pgn">Other source (OTB, other apps)</option></select>
        <select id="p-color" title="Which side you played"><option value="auto">Detect my side</option><option value="w">I played White in all of them</option><option value="b">I played Black in all of them</option></select>
        <input data-s="pgn_names" id="p-names" value="${esc(s.pgn_names)}" placeholder="your name in these files, e.g. Mohammed" style="flex:1;min-width:220px" title="Comma separated. Used to tell which side you played">
        <button id="p-go">Import games</button>
      </div>
      <p class="small">Your side is found from the name box and your account usernames, or as whichever side the ChessUp AI didn't play.</p>
      <div id="p-out"></div>
      ${pgnSum.length ? `<p class="small">Imported so far: ${pgnSum.map((r) => `${esc(SITE[r.platform] || r.platform)} ${r.games} games (${r.analysed || 0} analysed, latest ${date(r.last)})`).join(" · ")}. Filter by them with "on ChessUp" at the top.</p>` : ""}
    </div>
    <div class="card" style="margin-top:16px"><h2>Analysis engine</h2>
      <div class="form">
        <label>Stockfish</label><div class="small">${status.stockfish ? `Found: <code>${esc(status.stockfish)}</code>` : `<span class="c-blunder">Not found.</span> <button id="sf-get">Download Stockfish</button> <span id="sf-msg"></span><br>Or run <code>second setup stockfish</code>, or set a path below.`}</div>
        <label>Stockfish path</label><input data-s="stockfish_path" value="${esc(s.stockfish_path)}" placeholder="auto (downloaded copy or PATH)">
        <label>Depth</label><input data-s="sf_depth" type="number" min="8" max="30" value="${esc(s.sf_depth)}">
        <div class="help">12 is quick, 14 is a good default, 18+ is slow but sharper. Applies to new analysis.</div>
        <label>Parallel workers</label><input data-s="workers" type="number" min="1" max="16" value="${esc(s.workers)}">
        <div class="help">Stockfish processes analysing games at once (restart to apply).</div>
        <label>Threads per worker</label><input data-s="sf_threads" type="number" min="1" max="16" value="${esc(s.sf_threads)}">
        <label>Hash (MB) per worker</label><input data-s="sf_hash_mb" type="number" min="16" max="4096" value="${esc(s.sf_hash_mb)}">
        <label>Analyse only first N plies</label><input data-s="analysis_max_ply" type="number" min="0" value="${esc(s.analysis_max_ply)}">
        <div class="help">0 = whole game. 40 = first 20 moves (openings only, much faster).</div>
        <label>Auto-sync every (hours)</label><input data-s="auto_sync_hours" type="number" min="0" step="0.5" value="${esc(s.auto_sync_hours)}">
        <div class="help">0 disables automatic import.</div>
        <label>Lichess API token</label><input data-s="lichess_token" type="password" value="${esc(s.lichess_token)}" placeholder="optional: faster Lichess downloads">
        <div class="help">Optional. Create one at lichess.org/account/oauth/token with no scopes.</div>
        <span></span><div><button id="s-save">Save settings</button></div>
      </div>
    </div>
    <div class="card" style="margin-top:16px" id="t-card"><h2>Teacher</h2>
      <p class="small">The teacher talks to a language model through <a href="https://pi.dev" target="_blank" rel="noopener"><code>pi</code></a>, an agent CLI that runs on the server and handles the provider logins.</p>
      <ul class="t-check" id="t-check"><li>Checking pi…</li></ul>
      <div id="t-setup"></div>
      <div class="form">
        <label>Model</label><select data-s="teacher_model" id="t-model"><option value="${esc(s.teacher_model)}">${esc(s.teacher_model || "pick automatically")}</option></select>
        <div class="help">The model the teacher uses unless you pick another in the panel: every model of every provider pi is logged in to. A small, fast one is plenty; Stockfish does the calculating.</div>
        <label>Thinking</label><select data-s="teacher_thinking" id="t-thinking">${["off", "minimal", "low", "medium", "high", "xhigh", "max"].map((t) => `<option ${s.teacher_thinking === t ? "selected" : ""}>${t}</option>`).join("")}</select>
        <div class="help">More thinking is slower and costs more, and usually explains better. Low is a good default; xhigh and max only work on some models.</div>
        <label>Answers per day</label><input data-s="teacher_daily_cap" type="number" min="0" value="${esc(s.teacher_daily_cap)}">
        <div class="help">A spending guard: the teacher stops answering after this many answers a day, counting answers still being written. A corrected answer counts once. 0 = no limit.</div>
        <label>pi path</label><input data-s="teacher_pi_path" value="${esc(s.teacher_pi_path || "")}" placeholder="auto ($SECOND_PI, or pi on PATH)">
        <span></span><div class="row"><button id="t-save">Save settings</button><button id="t-test" title="Save the model and ask it a one-word question">Test connection</button><button class="ghost" id="t-refresh" title="Check pi again, after installing it or logging in">Refresh</button></div>
        <span></span><div class="small" id="t-test-out" aria-live="polite"></div>
      </div>
    </div>
    <div class="card" style="margin-top:16px" id="b-card"><h2>Bots</h2>
      <p class="small">The bots on the Play page talk through the same <code>pi</code> as the teacher, with a small, fast model. Without one, or when it's off, they use their own lines.</p>
      <div class="form">
        <label>Chat</label><select data-s="bot_chat" id="b-chat"><option value="on"${s.bot_chat !== "off" ? " selected" : ""}>On: a model speaks for the bots</option><option value="off"${s.bot_chat === "off" ? " selected" : ""}>Off: their own lines only</option></select>
        <label>Model</label><select data-s="bot_model" id="b-model"><option value="">automatic: a fast cheap model</option>${s.bot_model ? `<option value="${esc(s.bot_model)}" selected>${esc(s.bot_model)}</option>` : ""}</select>
        <div class="help">A line is one or two sentences, so the smallest model you have is plenty.</div>
        <label>Lines per day</label><input data-s="bot_daily_cap" type="number" min="0" max="10000" value="${esc(s.bot_daily_cap)}">
        <div class="help">After this many model-written lines in a day, the bots switch to their own lines. 0 = no limit.</div>
        <span></span><div><button id="b-save">Save settings</button></div>
      </div>
    </div>`;
  const renderTeacher = (t) => {
    if (!document.getElementById("t-check")) return; // left Settings before the answer came back
    document.getElementById("t-check").innerHTML = teacherChecklist(t);
    document.getElementById("t-setup").innerHTML = teacherSetup(t);
    const prov = document.getElementById("t-prov");
    if (prov) prov.onchange = () => { document.getElementById("t-login").textContent = `pi auth login ${prov.value}`; };
    const sel = document.getElementById("t-model");
    if (t.models.length) {
      const groups = {};
      for (const m of t.models) (groups[m.provider] ||= []).push(m);
      sel.innerHTML = Object.entries(groups).map(([p, ms]) => `<optgroup label="${esc(p)}">${ms.map((m) => `<option value="${esc(m.id)}"${m.id === t.model ? " selected" : ""}>${esc(m.model)}</option>`).join("")}</optgroup>`).join("");
    }
    document.getElementById("t-test").disabled = !t.ready;
    const bsel = document.getElementById("b-model");
    if (t.models.length && bsel) {
      const groups = {};
      for (const m of t.models) (groups[m.provider] ||= []).push(m);
      const known = t.models.some((m) => m.id === s.bot_model);
      bsel.innerHTML = `<option value="">automatic: a fast cheap model</option>${s.bot_model && !known ? `<option value="${esc(s.bot_model)}" selected>${esc(s.bot_model)} (not available)</option>` : ""}` +
        Object.entries(groups).map(([p, ms]) => `<optgroup label="${esc(p)}">${ms.map((m) => `<option value="${esc(m.id)}"${m.id === s.bot_model ? " selected" : ""}>${esc(m.model)}</option>`).join("")}</optgroup>`).join("");
    }
  };
  api("/api/teacher/status").then(renderTeacher).catch(() => { const el = document.getElementById("t-check"); if (el) el.innerHTML = `<li class="c-blunder">Couldn't reach the teacher.</li>`; });
  document.getElementById("t-card").addEventListener("click", (e) => {
    const b = e.target.closest("[data-copy]");
    if (!b) return;
    const text = document.getElementById(b.dataset.copy).textContent;
    navigator.clipboard.writeText(text).then(() => toast("Copied."), () => toast(text));
  });
  document.getElementById("t-refresh").onclick = async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    document.getElementById("t-check").innerHTML = "<li>Checking pi…</li>";
    try { renderTeacher(await post("/api/teacher/refresh")); } catch (err) { toast(err.message); }
    btn.disabled = false;
  };
  document.getElementById("t-test").onclick = async (e) => {
    const btn = e.currentTarget, out = document.getElementById("t-test-out"), model = document.getElementById("t-model").value;
    btn.disabled = true;
    out.textContent = `Asking ${model}…`;
    try {
      await post("/api/settings", { teacher_model: model });
      const r = await post("/api/teacher/test", { model });
      out.innerHTML = r.ok
        ? `<span class="c-best">✓ ${esc(r.model)} answered in ${r.seconds}s:</span> “${esc(r.reply)}”`
        : `<span class="c-blunder">✗ ${esc(r.model || model)} failed after ${r.seconds}s:</span> ${esc(r.error)}`;
    } catch (err) { out.innerHTML = `<span class="c-blunder">✗ ${esc(err.message)}</span>`; }
    btn.disabled = false;
  };
  const pText = document.getElementById("p-text"), pDrop = document.getElementById("p-drop");
  const readFiles = async (files) => {
    const texts = await Promise.all([...files].map((f) => f.text()));
    pText.value = [pText.value.trim(), ...texts.map((t) => t.trim())].filter(Boolean).join("\n\n");
  };
  document.getElementById("p-file").onchange = (e) => readFiles(e.target.files);
  pDrop.ondragover = (e) => { e.preventDefault(); pDrop.classList.add("over"); };
  pDrop.ondragleave = () => pDrop.classList.remove("over");
  pDrop.ondrop = (e) => { e.preventDefault(); pDrop.classList.remove("over"); readFiles(e.dataTransfer.files); };
  document.getElementById("p-go").onclick = async () => {
    const btn = document.getElementById("p-go"), out = document.getElementById("p-out");
    if (!pText.value.trim()) { toast("Paste a PGN or choose a file first."); return; }
    btn.disabled = true;
    btn.textContent = "Importing…";
    try {
      await post("/api/settings", { pgn_names: document.getElementById("p-names").value });
      const r = await post("/api/import/pgn", { pgn: pText.value, source: document.getElementById("p-src").value, color: document.getElementById("p-color").value });
      out.innerHTML = `<p><b>${r.added} new game${r.added === 1 ? "" : "s"} imported</b>${r.duplicates ? `, ${r.duplicates} already here` : ""}${r.skipped.length ? `, ${r.skipped.length} note${r.skipped.length === 1 ? "" : "s"}:` : "."}</p>
        ${r.skipped.length ? `<ul class="small">${r.skipped.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}`;
      if (r.added) { pText.value = ""; pollStatus(); }
    } catch (e) { toast(e.message); }
    btn.disabled = false;
    btn.textContent = "Import games";
  };
  $view.querySelectorAll('input[name="theme"]').forEach((r) => (r.onchange = () => {
    localStorage.setItem("theme", r.value);
    applyTheme(r.value);
    $view.querySelectorAll(".theme-pick").forEach((l) => l.classList.toggle("on", l.contains(r)));
  }));
  const add = async () => {
    const btn = document.getElementById("a-add");
    btn.disabled = true;
    btn.textContent = "Looking up…";
    try {
      const max = document.getElementById("a-max").value;
      const r = await post("/api/accounts", { input: document.getElementById("a-in").value, platform: document.getElementById("a-plat").value, max_games: max ? +max : null });
      toast(`Added ${r.added.map((a) => `${a.platform_name}/${a.username}`).join(", ")}. Importing…`);
      routes.settings();
      pollStatus();
    } catch (e) { toast(e.message); btn.disabled = false; btn.textContent = "Add & import"; }
  };
  document.getElementById("a-add").onclick = add;
  document.getElementById("a-in").onkeydown = (e) => { if (e.key === "Enter") add(); };
  $view.querySelectorAll("[data-sync]").forEach((b) => b.onclick = async () => { const r = await post("/api/sync", { account_id: +b.dataset.sync }); toast(r.started ? "Sync started." : r.message); });
  $view.querySelectorAll("[data-back]").forEach((b) => b.onclick = async () => { const r = await post("/api/sync", { account_id: +b.dataset.back, backfill: true, max_games: 1000 }); toast(r.started ? "Importing up to 1000 older games…" : r.message); });
  $view.querySelectorAll("[data-del]").forEach((b) => b.onclick = async () => {
    if (!await askInline(b, "Remove this account and all its imported games?", "Remove")) return;
    await api(`/api/accounts/${b.dataset.del}`, { method: "DELETE" });
    routes.settings();
  });
  const sa = document.getElementById("a-syncall");
  if (sa) sa.onclick = async () => { const r = await post("/api/sync", {}); toast(r.started ? "Sync started." : r.message); };
  document.getElementById("t-save").onclick = () => document.getElementById("s-save").click();
  document.getElementById("b-save").onclick = () => document.getElementById("s-save").click();
  const sfGet = document.getElementById("sf-get");
  if (sfGet) sfGet.onclick = async () => {
    const msg = document.getElementById("sf-msg");
    sfGet.disabled = true;
    msg.textContent = "Downloading the official Stockfish build…";
    await post("/api/setup/stockfish");
    for (;;) {
      await new Promise((r) => setTimeout(r, 1500));
      const st = await api("/api/setup/status");
      if (st.downloading) continue;
      if (st.stockfish_found) { msg.textContent = "Stockfish installed."; setTimeout(() => location.reload(), 1200); }
      else { msg.textContent = `Download failed: ${st.error || "unknown error"}`; sfGet.disabled = false; }
      break;
    }
  };
  document.getElementById("s-save").onclick = async () => {
    const body = {};
    $view.querySelectorAll("[data-s]").forEach((i) => (body[i.dataset.s] = i.value));
    try {
      const r = await post("/api/settings", body);
      toast(r.note ? `Saved. ${r.note}` : "Saved.");
    } catch (e) {
      const key = e.fields && Object.keys(e.fields)[0];
      const input = key && $view.querySelector(`[data-s="${key}"]`);
      const label = input?.previousElementSibling?.tagName === "LABEL" ? input.previousElementSibling.textContent : "";
      toast(label ? `${label}: ${e.message}` : e.message);
      input?.focus();
    }
  };
};

route();
