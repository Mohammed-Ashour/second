import { Board, miniBoard } from "./board.js";
import { evalGraph, lineChart, stackedBars, wdl } from "./charts.js";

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
const BEST = "#40a02b", YOURS = "#1e66f5", BAD = "#d20f39"; // Catppuccin Latte: strong enough on the light board
const SITE = { lichess: "Lichess", chesscom: "Chess.com", chessup: "ChessUp", pgn: "PGN", local: "vs Pawn" };
const TC = { otb: "over the board", local: "vs Pawn" };
const tcName = (t) => TC[t] || t || "";
const CLASS_SYM = { inaccuracy: "?!", mistake: "?", blunder: "??" };

async function api(path, opts = {}) {
  const init = { headers: { "Content-Type": "application/json" }, ...opts };
  if (opts.body && typeof opts.body !== "string") init.body = JSON.stringify(opts.body);
  const r = await fetch(path, init);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `${r.status} ${r.statusText}`);
  return data;
}
const post = (path, body = {}) => api(path, { method: "POST", body });

function toast(msg, ms = 3500) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast.h);
  toast.h = setTimeout(() => (t.hidden = true), ms);
}

// ------------------------------------------------------------------ themes
// Colours live in style.css (:root[data-theme=...]); index.html applies the saved one before the first paint.
const THEMES = [
  { id: "mocha", name: "Mocha", note: "Cool and dark. The default.", sw: ["#1e1e2e", "#cdd6f4", "#b4befe", "#adb4d0", "#6d7499"] },
  { id: "frappe", name: "Frappé", note: "A softer dark: less contrast between page and text.", sw: ["#303446", "#c6d0f5", "#babbf1", "#a9b0cd", "#707798"] },
  { id: "everforest", name: "Everforest", note: "Warm greens and sand, with less blue light. Good late at night.", sw: ["#2d353b", "#d3c6aa", "#a7c080", "#c4b998", "#7d8f6d"] },
  { id: "latte", name: "Latte", note: "Light, for daytime and bright rooms.", sw: ["#eff1f5", "#4c4f69", "#5a6fe0", "#dde1ee", "#9aa2c4"] },
  { id: "auto", name: "Auto", note: "Latte when your system is light, Mocha when it's dark.", sw: ["#eff1f5", "#4c4f69", "#1e1e2e", "#cdd6f4", "#b4befe"] },
];
const lightQuery = matchMedia("(prefers-color-scheme: light)");
function applyTheme(pref = localStorage.getItem("theme") || "mocha") {
  const t = pref === "auto" ? (lightQuery.matches ? "latte" : "mocha") : pref;
  document.documentElement.dataset.theme = t;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", getComputedStyle(document.documentElement).getPropertyValue("--rail").trim());
}
lightQuery.addEventListener("change", () => { if ((localStorage.getItem("theme") || "mocha") === "auto") applyTheme(); });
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
async function pollStatus() {
  try {
    const s = await api("/api/status");
    const d = await api("/api/drills/stats");
    lastStatus = s;
    const total = s.games || 0;
    const done = s.analysed || 0;
    let html = `<div>${done} / ${total} games analysed</div><div class="prog"><i style="width:${total ? (done / total) * 100 : 0}%"></i></div>`;
    if (s.pending) html += `<div>${s.pending} queued</div>`;
    if (s.sync_running || s.sync_message) html += `<div>${esc(s.sync_message)}</div>`;
    if (!s.stockfish) html += `<div class="err">Stockfish not found: analysis paused. See Settings.</div>`;
    if (s.failed) html += `<div class="err">${s.failed} failed <a href="#" id="retry-failed">retry</a></div>`;
    if (s.last_error) html += `<div class="err small" title="${esc(s.last_error)}">${esc(s.last_error.slice(0, 120))}</div>`;
    document.getElementById("status").innerHTML = html;
    const rf = document.getElementById("retry-failed");
    if (rf) rf.onclick = async (e) => { e.preventDefault(); await post("/api/reanalyse-failed"); };
    const badge = document.getElementById("due-badge");
    const left = Math.max(0, (d.goal || 10) - (d.done_today || 0));
    badge.hidden = !(left && d.due);
    badge.textContent = left;
    badge.title = `${left} exercises left in today's session`;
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
  repertoire: [["repertoire", "#/repertoire", "My repertoire"], ["openings", "#/openings", "Explorer"]],
};
const NAV_OF = { game: "games", line: "repertoire", lesson: "repertoire", openings: "repertoire", dashboard: "insights", mistakes: "insights", insights: "insights" };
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
  const navName = NAV_OF[name] || page;
  const tabs = document.getElementById("tabs");
  const set = TABSETS[navName];
  tabs.hidden = !set || ["line", "lesson"].includes(name);
  if (set) tabs.innerHTML = set.map(([k, href, label]) => `<a href="${href}" class="${k === page ? "on" : ""}">${label}</a>`).join("");
  document.querySelectorAll("nav a").forEach((a) => {
    a.classList.toggle("on", a.dataset.route === navName);
    if (a.dataset.route === navName) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  document.getElementById("filters").style.display = ["dashboard", "openings", "mistakes", "games", "repertoire"].includes(page) ? "" : "none";
  document.body.dataset.page = page;
  routes[page](parts.slice(1), params);
}
window.addEventListener("hashchange", route);

function needAccounts() {
  return `<h1>Start by adding the accounts you play on.</h1>
    <p class="sub">Pawn Coach imports your Lichess and Chess.com games, analyses every move, and shows the positions you keep getting wrong.</p>
    <a href="#/settings"><button class="primary">Add an account</button></a>`;
}

function kindNote(l) {
  return l.pattern_misses > 0
    ? `<span class="tag pattern" title="Pawn finds the best move without calculating">pattern</span>`
    : `<span class="tag calculation" title="Pawn misses it too">calculation</span>`;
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
        <a href="#/home"><button class="primary">Practise today's session</button></a></div></div>` : `<div class="empty small">Waiting for analysis.</div>`}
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
  return `<span class="tag ${t}">${t}</span>`;
}

function gameTable(rows, compact = false) {
  if (!rows.length) return `<div class="empty">No games.</div>`;
  return `<table><tr><th>Date</th><th>Opponent</th><th>Result</th>${compact ? "" : "<th>Opening</th><th>Speed</th>"}<th class="r">Acc.</th><th class="r">Err.</th></tr>
    ${rows.map((g) => {
      const [on, oe] = g.user_color === "w" ? [g.black, g.black_elo] : [g.white, g.white_elo];
      const opp = oe ? `${on} (${oe})` : on || "?";
      const errs = g.analysed === 1 ? `<span class="c-mistake">${g.n_mistake}</span>/<span class="c-blunder">${g.n_blunder}</span>` : g.analysed === -1 ? "failed" : "…";
      return `<tr class="click" data-href="#/game/${encodeURIComponent(g.id)}"><td class="small">${date(g.played_at)}</td>
        <td><img class="fig" src="/static/pieces/${g.user_color === "w" ? "bK" : "wK"}.svg" alt="${g.user_color === "w" ? "Black" : "White"}" title="Opponent had ${g.user_color === "w" ? "Black" : "White"}"> ${esc(opp)}</td><td>${resultTag(g)}</td>
        ${compact ? "" : `<td>${esc(g.opening || g.eco || "")}</td><td class="small">${esc(SITE[g.platform])}, ${esc(tcName(g.time_class))}</td>`}
        <td class="r">${fx(g.accuracy)}</td><td class="r">${errs}</td></tr>`;
    }).join("")}</table>`;
}

function bindGameRows() {
  $view.querySelectorAll("tr[data-href]").forEach((tr) => tr.addEventListener("click", () => (location.hash = tr.dataset.href)));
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
      <button data-c="w" class="${color === "w" ? "primary" : ""}">White</button><button data-c="b" class="${color === "b" ? "primary" : ""}">Black</button>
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
  $view.innerHTML = `<h1>${session ? esc(session.title) : "Puzzles"}</h1>
    <p class="sub">${session ? "Find the best move in each position. Missed ones come back once at the end."
      : "Your own mistakes and the lines you saved, as puzzles with spaced repetition. Find the move you missed."}</p>
    ${session ? `<div class="sessbar"><div class="prog"><i id="s-prog"></i></div><span id="s-count" class="small"></span><a href="#/home" class="small">End session</a></div>` : `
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
    </div>`}
    <div class="boardpage"><div id="dboard"></div><div id="dside" class="card"></div></div>`;
  if (!session) {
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
    board.set({ fen: START, legal: [], movable: null, arrows: [] });
    document.querySelector(".sessbar")?.remove();
    side.innerHTML = `<h3>Session done</h3>
      <p><b>${s.first} of ${s.ids.length}</b> right first time.</p>
      <p>${t.streak.days > 1 ? `That's a <b>${t.streak.days}-day streak</b>. ` : t.streak.days === 1 ? "Day one of a streak. " : ""}${t.streak.today} exercises today.</p>
      <div class="row"><a href="#/home"><button class="primary">Back to Home</button></a></div>`;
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
      side.innerHTML = `<h3>Nothing due</h3><p class="small">${st.total
        ? (st.next_due ? `Next review: ${new Date(st.next_due * 1000).toLocaleString()}.` : "All caught up.")
        : "Puzzles are made from your mistakes once your games are analysed."}</p>`;
      return;
    }
    const turn = drill.fen.split(" ")[1];
    setTeacher(null); // no hints while you're solving: the teacher appears once you've answered
    board.setOrientation(turn);
    board.set({ fen: drill.fen, legal: drill.legal, movable: turn, last: null, arrows: [] });
    board.setCheck(false);
    const g = drill.game;
    const isLine = drill.source === "line" && !drill.game;
    side.innerHTML = `<h3>${turn === "w" ? "White" : "Black"} to move: ${isLine ? "play your line's move" : "find the best move"}</h3>
      <p class="small">${drill.source === "saved" ? "From your saved positions." : isLine ? `From your saved line${drill.line_name ? ` “${esc(drill.line_name)}”` : ""}.`
        : `Move ${Math.floor(drill.ply / 2) + 1}${g ? ` of your game ${esc(g.white)} vs ${esc(g.black)}, ${date(g.played_at)}` : ""}${g?.opening ? `, ${esc(g.opening)}` : ""}.`}</p>
      <p>${isLine ? `<span class="tag">saved line</span>` : `<span class="tag ${drill.kind}">${drill.kind}</span>`}
        ${drill.times_seen > 1 ? `<span class="tag">went wrong here ${drill.times_seen}×</span>` : ""}
        <span class="tag">${drill.reps ? `review step ${drill.box} of 6` : "new"}</span></p>
      <div id="dfb"></div>
      <div class="row" id="d-actions"><button id="d-give">Show answer</button><button id="d-skip" class="ghost">Skip</button><button id="d-susp" class="ghost">Don't show again</button></div>`;
    document.getElementById("d-give").onclick = () => answer("", true);
    document.getElementById("d-skip").onclick = advance;
    document.getElementById("d-susp").onclick = async () => { await post(`/api/drills/${drill.id}/suspend`); advance(); };
  }

  function advance() {
    if (session) { session.i++; setSession(session); }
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
          ? `Comes back on ${new Date(r.next_due * 1000).toLocaleDateString()} (step ${r.box} of 6).`
          : session ? "It comes back once more at the end of this session." : "It comes back in about 10 minutes, then at growing intervals once you get it right."}</div></div>
        <div class="row"><button class="primary" id="d-next">${session && session.i + 1 >= session.ids.length + session.requeued.length ? "Finish" : "Next"}</button>
        <a href="#/play?fen=${encodeURIComponent(drill.fen)}&color=${drill.fen.split(" ")[1]}"><button>Play it out vs Pawn</button></a>
        <a href="#/analysis?fen=${encodeURIComponent(drill.fen)}"><button class="ghost">Analyse</button></a></div>`;
      document.getElementById("d-actions").style.display = "none";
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
      document.getElementById("d-next").focus();
      pollStatus();
    } catch (e) {
      fb.innerHTML = `<div class="feedback no">${esc(e.message)}</div>`;
      board.set({ fen: drill.fen, legal: drill.legal, movable: drill.fen.split(" ")[1], last: null });
    }
  }

  next();
};

// ------------------------------------------------------------------ play
routes.play = async (_, params) => {
  const saved = JSON.parse(localStorage.getItem("play") || "null");
  const fresh = params.fen ? { start_fen: params.fen, moves: [], color: params.color || "w", level: params.level || saved?.level || "club", over: false } : null;
  let g = fresh || saved || { start_fen: null, moves: [], color: "w", level: "club", over: false };
  $view.innerHTML = `<h1>Play</h1><p class="sub">Play Pawn, a 1-million-parameter model that plays by instinct without searching (at "Max" it also looks two moves ahead), or Stockfish at the depth you choose: depth 1–4 sees only short tactics, 8–12 is strong, 16 and up is far beyond any human.</p>
    <div class="boardpage"><div><div class="evalbar" title="White's winning chances according to Stockfish"><i id="p-eval"></i></div><div id="pboard"></div></div>
    <div class="card">
      <div class="row" style="margin-bottom:12px">
        <label class="small">Opponent <select id="p-opp"><option value="pawn">Pawn</option><option value="sf">Stockfish</option></select></label>
        <label class="small" id="p-level-l">Level <select id="p-level">
          <option value="beginner">Beginner</option><option value="casual">Casual</option><option value="club">Club</option>
          <option value="strong">Strong (pure Pawn)</option><option value="max">Max (Pawn + lookahead)</option></select></label>
        <label class="small" id="p-depth-l" title="How many moves ahead Stockfish searches (half-moves)">Depth <select id="p-depth">
          ${[1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 18, 20].map((d) => `<option value="${d}">${d}</option>`).join("")}</select></label>
        <label class="small" title="Stop and check before your move is played">Blunder check <select id="p-check">
          <option value="off">Off</option><option value="ask">Ask me to check every move</option><option value="warn">Warn me before a blunder</option></select></label>
      </div>
      <div class="row" style="margin-bottom:12px">
        <button id="p-white">New game as White</button><button id="p-black">New game as Black</button>
      </div>
      <div class="row" style="margin-bottom:12px">
        <input id="p-fen" placeholder="Start from FEN (optional)" style="flex:1;min-width:200px">
      </div>
      <div id="p-status" style="font-weight:600;min-height:22px"></div>
      <div class="movelist" id="p-moves"></div>
      <div class="row" style="margin-top:10px">
        <button id="p-hint">Hint</button><button id="p-undo">Take back</button><button id="p-flip">Flip</button><button id="p-resign">Resign</button>
      </div>
      <div id="p-confirm"></div>
      <div id="p-hints" class="small" style="margin-top:8px"></div>
    </div></div>`;
  const levelSel = document.getElementById("p-level");
  const oppSel = document.getElementById("p-opp");
  const depthSel = document.getElementById("p-depth");
  // g.level is a Pawn level ("club") or "sf:<depth>" for Stockfish.
  const isSf = (lv) => String(lv).startsWith("sf:");
  const opponentName = (lv) => (isSf(lv) ? `Stockfish at depth ${lv.slice(3)}` : `Pawn (level ${lv})`);
  function showLevel() {
    document.getElementById("p-level-l").hidden = oppSel.value !== "pawn";
    document.getElementById("p-depth-l").hidden = oppSel.value !== "sf";
  }
  const chosenLevel = () => (oppSel.value === "sf" ? `sf:${depthSel.value}` : levelSel.value);
  oppSel.value = isSf(g.level) ? "sf" : "pawn";
  levelSel.value = isSf(g.level) ? localStorage.getItem("play-pawn-level") || "club" : g.level;
  depthSel.value = isSf(g.level) ? g.level.slice(3) : localStorage.getItem("play-sf-depth") || "4";
  if (!depthSel.value) depthSel.value = "4";
  showLevel();
  const checkSel = document.getElementById("p-check");
  checkSel.value = localStorage.getItem("bcheck") || "off";
  checkSel.onchange = () => localStorage.setItem("bcheck", checkSel.value);
  let state = null;
  let busy = false;
  const board = new Board(document.getElementById("pboard"), { orientation: g.color, onMove: (uci) => userMove(uci) });
  const save = () => localStorage.setItem("play", JSON.stringify(g));
  let view = null; // { ply, fen } while looking at an earlier move; null = the live game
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

  function render(s) {
    state = s;
    view = null;
    g.moves = s.moves;
    save();
    board.set({ fen: s.fen, legal: s.over || busy ? [] : s.legal, movable: s.over ? null : g.color, last: s.moves[s.moves.length - 1] || null, arrows: [] });
    board.setCheck(s.check);
    document.getElementById("p-eval").style.width = `${(s.sf_wp_white ?? s.pawn_wp_white) * 100}%`;
    const ml = document.getElementById("p-moves");
    const startBlack = (g.start_fen || START).split(" ")[1] === "b";
    const startNo = +((g.start_fen || START).split(" ")[5] || 1);
    let html = "";
    const sans = startBlack ? ["…", ...s.san] : s.san;
    const off = startBlack ? 1 : 0; // sans[i] is the move after ply i - off + 1
    const cell = (i) => (i >= sans.length ? `<span class="mv"></span>` : sans[i] === "…" ? `<span class="mv">…</span>`
      : `<span class="mv" data-ply="${i - off + 1}">${san(sans[i])}</span>`);
    for (let i = 0; i < sans.length; i += 2) html += `<span class="no">${startNo + i / 2}</span>${cell(i)}${cell(i + 1)}`;
    ml.innerHTML = html;
    ml.scrollTop = ml.scrollHeight;
    markPly(s.moves.length);
    let status = s.over ? `Game over: ${s.result} (${s.reason})` : s.turn === g.color ? "Your move" : `${isSf(g.level) ? "Stockfish" : "Pawn"} is thinking…`;
    if (g.over && !s.over) status = `Game over: ${g.overText || "resigned"}`;
    document.getElementById("p-status").textContent = status;
    if (s.over && !g.over) finish(s.result);
  }

  function markPly(ply) {
    document.querySelectorAll("#p-moves .mv[data-ply]").forEach((el) => el.classList.toggle("cur", +el.dataset.ply === ply));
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
    document.getElementById("p-eval").style.width = `${(s.sf_wp_white ?? s.pawn_wp_white) * 100}%`;
    markPly(ply);
    document.querySelector(`#p-moves .mv[data-ply="${ply}"]`)?.scrollIntoView({ block: "nearest" });
    document.getElementById("p-status").innerHTML = `Looking at an earlier move. <a href="#" id="p-live">Back to the game</a> <span class="small">(← → to step)</span>`;
    document.getElementById("p-live").onclick = (e) => { e.preventDefault(); goPly(state.moves.length); };
  }
  document.getElementById("p-moves").onclick = (e) => {
    const m = e.target.closest(".mv[data-ply]");
    if (m) goPly(+m.dataset.ply);
  };
  const key = (e) => {
    if (!state || e.target.closest("input, textarea, select")) return;
    const cur = view ? view.ply : state.moves.length;
    if (e.key === "ArrowLeft") goPly(cur - 1);
    else if (e.key === "ArrowRight") goPly(cur + 1);
    else if (e.key === "Home") goPly(0);
    else if (e.key === "End") goPly(state.moves.length);
    else return;
    e.preventDefault();
  };
  window.addEventListener("keydown", key);
  cleanup = () => window.removeEventListener("keydown", key);

  async function finish(result, text) {
    g.over = true;
    g.overText = text;
    save();
    try {
      const r = await post("/api/play/save", { start_fen: g.start_fen, moves: g.moves, color: g.color, level: g.level, result });
      if (r.saved) {
        g.savedId = r.id;
        save();
        document.getElementById("p-status").innerHTML += `. <a href="#/game/${encodeURIComponent(r.id)}">review this game</a>`;
      }
    } catch (e) { toast(e.message); }
  }

  async function sync(engine) {
    busy = engine;
    const s = await post("/api/play", { start_fen: g.start_fen, moves: g.moves, level: g.level, engine_move: engine, evaluate: true });
    busy = false;
    render(s);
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
    try {
      await sync(false);
      if (!state.over) await sync(true);
    } catch (e) { toast(e.message); g.moves.pop(); sync(false); }
  }

  async function newGame(color) {
    const fen = document.getElementById("p-fen").value.trim() || null;
    g = { start_fen: fen, moves: [], color, level: chosenLevel(), over: false };
    board.setOrientation(color);
    try {
      await sync(false);
      if (state.turn !== color && !state.over) await sync(true);
    } catch (e) { toast(e.message); }
  }

  // Changing the opponent or its strength applies from the next engine move.
  const changeLevel = () => {
    showLevel();
    localStorage.setItem("play-pawn-level", levelSel.value);
    localStorage.setItem("play-sf-depth", depthSel.value);
    g.level = chosenLevel();
    save();
  };
  levelSel.onchange = changeLevel;
  oppSel.onchange = changeLevel;
  depthSel.onchange = changeLevel;
  document.getElementById("p-white").onclick = () => newGame("w");
  document.getElementById("p-black").onclick = () => newGame("b");
  document.getElementById("p-flip").onclick = () => board.flip();
  document.getElementById("p-undo").onclick = async () => {
    if (g.over && g.savedId) return toast("This game is finished. Start a new one.");
    // Take back to the last position where it's your move.
    const mv = [...g.moves];
    do { mv.pop(); } while (mv.length && (mv.length % 2 === 0) !== ((g.start_fen || START).split(" ")[1] === g.color));
    g.moves = mv;
    g.over = false;
    await sync(false);
  };
  document.getElementById("p-resign").onclick = () => {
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
        Pawn's first instinct is ${san(p.san)} (${pct(p.prob)} likely)${p.verdict === "good" ? ", which is fine here."
          : `, which ${p.verdict === "mistake" ? "is a mistake" : "is dubious"}: it gives up ${pct(p.loss)} win chance (${esc(p.score)}).`}`;
    } catch (e) { box.textContent = e.message; }
  };

  if (fresh) {
    document.getElementById("p-fen").value = fresh.start_fen;
    board.setOrientation(g.color);
    await newGame(g.color);
  } else {
    board.setOrientation(g.color);
    await sync(false);
    if (!g.over && !state.over && state.turn !== g.color) await sync(true);
  }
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
    <div class="row" style="margin-bottom:12px">${["", "win", "draw", "loss"].map((r) => `<a href="${link({ result: r, page: 0 })}"><button class="${r === result ? "primary" : ""}">${r || "All"}</button></a>`).join("")}</div>
    <div class="card">${gameTable(d.games)}</div>
    <div class="row" style="margin-top:12px">${page > 0 ? `<a href="${link({ page: page - 1 })}"><button>Newer games</button></a>` : ""}
      ${(page + 1) * 50 < d.total ? `<a href="${link({ page: page + 1 })}"><button>Older games</button></a>` : ""}</div>`;
  bindGameRows();
};

// ------------------------------------------------------------------ single game review
routes.game = async ([id]) => {
  const g = await api(`/api/games/${encodeURIComponent(decodeURIComponent(id))}`);
  const moves = g.moves_detail;
  let cur = moves.length; // number of moves applied
  const startFen = g.start_fen || START;
  $view.innerHTML = `<div class="row" style="justify-content:space-between">
      <div><h1>${esc(g.white)} – ${esc(g.black)} <span class="small">${esc(g.result)}</span></h1>
      <p class="sub">${esc(g.time_class ? tcName(g.time_class)[0].toUpperCase() + tcName(g.time_class).slice(1) : "")} ${esc(g.time_control || "")} on ${esc(SITE[g.platform])}, ${date(g.played_at)}.${g.opening || g.eco ? ` ${esc(g.opening || g.eco)}.` : ""}
        ${g.url ? ` <a href="${esc(g.url)}" target="_blank" rel="noopener">Open on ${esc(SITE[g.platform])}</a>` : ""}</p></div>
      <div class="row"><button id="g-quiz" class="primary">Quiz me on my mistakes</button>
        <a href="#/analysis?game=${encodeURIComponent(g.id)}"><button>Open in analysis board</button></a>
        <button id="g-re" class="ghost">Re-analyse</button></div></div>
    <div class="boardpage"><div><div id="gboard"></div>
      <div class="row" style="margin-top:10px"><button id="g-first" aria-label="First move">First</button><button id="g-prev" aria-label="Previous move">Previous</button><button id="g-next" aria-label="Next move">Next</button><button id="g-last" aria-label="Last move">Last</button><button id="g-flip">Flip</button><button id="g-play">Play from here</button></div></div>
      <div><div class="card"><div id="ggraph"></div><div id="ginfo" style="margin-top:10px"></div></div>
      <div class="movelist" id="gmoves" style="margin-top:12px;max-height:380px"></div>
      ${g.analysed === 1 ? `<p class="small">Your accuracy was ${fx(g.accuracy)}, with <span class="c-inaccuracy">${g.n_inaccuracy} ?! inaccuracies</span>, <span class="c-mistake">${g.n_mistake} ? mistakes</span> and <span class="c-blunder">${g.n_blunder} ?? blunders</span>.</p>`
        : `<p class="small">${g.analysed === -1 ? "Analysis failed." : "Analysis pending: this page will show evaluations once the game is analysed."}</p>`}</div></div>`;
  const board = new Board(document.getElementById("gboard"), { orientation: g.user_color });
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
    let fen;
    if (cur < moves.length) fen = fenAt(cur);
    else {
      if (!finalFen) finalFen = (await post("/api/play", { start_fen: g.start_fen, moves: g.moves.split(" ") })).fen;
      fen = finalFen;
    }
    if (cur === 0 && !moves.length) fen = startFen;
    curFen = fen;
    const prev = cur > 0 ? moves[cur - 1] : null;
    const nextMv = cur < moves.length ? moves[cur] : null;
    const arrows = [];
    if (nextMv && nextMv.best && nextMv.best !== nextMv.uci) arrows.push({ uci: nextMv.best, color: BEST });
    board.set({ fen, legal: [], movable: null, last: prev ? prev.uci : null, arrows });
    document.getElementById("ggraph").innerHTML = evalGraph(wp, cur, marks);
    const graph = document.querySelector("#ggraph svg");
    if (graph) graph.onclick = (e) => { const r = graph.getBoundingClientRect(); cur = Math.round(((e.clientX - r.left) / r.width) * (wp.length - 1)); show(); };
    const info = document.getElementById("ginfo");
    if (prev && prev.class) {
      const who = prev.by_user ? "You" : "Opponent";
      info.innerHTML = `<b>${who}: ${san(prev.san)}</b> <span class="c-${prev.class}">${prev.class}</span>
        ${prev.loss > 0.004 ? ` <span class="small">(−${pct(prev.loss, 1)} win chance)</span>` : ""}
        ${prev.best && prev.best !== prev.uci ? `<br>Better was ${san(prev.best_san)}` : ""}
        ${prev.by_user && prev.pawn_best_san ? `<br><span class="small">Pawn's one-glance move was ${san(prev.pawn_best_san)}. ${prev.pawn_found ? "It finds the best move without calculating, so missing it is a pattern miss." : "It misses the best move too, so this one takes calculation."}</span>` : ""}
        ${nextMv && nextMv.best ? `<br><span class="small">Green arrow: the best move in this position, ${san(nextMv.best_san)}.</span>` : ""}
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
    const c = ml.querySelector(".cur");
    if (c) c.scrollIntoView({ block: "nearest" });
  }
  const step = (d) => { cur = Math.max(0, Math.min(moves.length, cur + d)); show(); };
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
    if (e.target.tagName === "INPUT") return;
    if (e.key === "ArrowLeft") step(-1);
    else if (e.key === "ArrowRight") step(1);
    else if (e.key === "Home") { cur = 0; show(); }
    else if (e.key === "End") { cur = moves.length; show(); }
  };
  window.addEventListener("keydown", key);
  cleanup = () => window.removeEventListener("keydown", key);
  // Start at the user's first mistake if there is one.
  const first = moves.find((m) => m.by_user && (m.class === "mistake" || m.class === "blunder"));
  cur = first ? first.ply : moves.length;
  show();
};

// ------------------------------------------------------------------ today
// Chess.com opening names carry moves ("Englund Gambit 2.dxe5 Nc6 3.Nf3"): keep just the name.
const openingName = (o) => (o || "").replace(/\s+\d+\..*$/, "").trim();
const opponent = (g) => (g ? (g.user_color === "w" ? g.black : g.white) : "");
const lineText = (sans, startPly = 0) => sans.map((s, i) => {
  const ply = startPly + i;
  const num = ply % 2 === 0 ? `${ply / 2 + 1}.` : i === 0 ? `${Math.floor(ply / 2) + 1}…` : "";
  return `${num ? `<span class="no">${num}</span>` : ""}${san(s)}`;
}).join(" ");

function habitBars(list, max = 3) {
  // Tactical habits first: "strategic error" has no single fix, so it never leads.
  const top = [...list.filter((h) => h.motif !== "positional"), ...list.filter((h) => h.motif === "positional")].slice(0, max);
  const peak = Math.max(...top.map((h) => h.share), 0.01);
  return top.map((h, i) => `<div class="habit${i === 0 ? " first" : ""}">
    <div class="habit-row"><span>${esc(h.label)}</span><span class="small">${h.count} errors, ${pct(h.share)}</span></div>
    <div class="habit-bar"><i style="width:${(h.share / peak) * 100}%"></i></div>
    ${i === 0 ? `<p class="habit-advice">${esc(h.advice)}</p>` : ""}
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

routes.home = async () => {
  $view.innerHTML = `<div class="empty">Loading…</div>`;
  const [t, h] = await Promise.all([api("/api/today"), api("/api/home")]);
  if (!h.totals.games && !h.totals.exercises) { $view.innerHTML = needAccounts(); return; }
  const s = t.streak;
  const left = Math.max(0, t.goal - s.today);
  const ids = t.session;
  const parts = [];
  const nNew = t.new_games.slice(0, 2).reduce((a, g) => a + Math.min(3, g.drill_ids.length), 0);
  if (nNew) parts.push(`${nNew} from your latest games`);
  if (t.lines_due) parts.push(`${Math.min(3, t.lines_due)} from your opening lines`);
  if (t.habits[0]) parts.push(`the rest aimed at “${esc(t.habits.find((x) => x.motif !== "positional")?.label || t.habits[0].label)}”`);
  const focus = t.habits.find((x) => x.motif !== "positional") || t.habits[0];
  const active = h.year.filter((d) => d.ex || d.games || d.asks).length;
  const streakText = s.days > 1 ? `${s.days} days in a row` : s.days === 1 ? (s.today ? "You trained today" : "You trained yesterday") : "No streak yet";
  $view.innerHTML = `
    <section class="home-top">
      <div class="home-lead">
        <p class="dateline">${esc(longDay(h.today))}. ${streakText}${s.today ? `, ${plural(s.today, "exercise")} so far today` : ""}.</p>
        <h1>${left ? (ids.length ? `Today's session is ready: ${plural(ids.length, "position")}.` : "Nothing to practise yet.") : "You're done for today."}</h1>
        <p class="lede">${left ? (ids.length ? `About ten minutes. ${parts.length ? parts.join(", ") + "." : ""}` : "Puzzles come from your own games once they're analysed.") : `${plural(s.today, "exercise")} today. More never hurts, but rest is fine too.`}</p>
        <div class="row">
          <button class="primary big" id="t-start" ${ids.length ? "" : "disabled"}>${left ? "Start the session" : "Another session"}</button>
          ${t.due ? `<a href="#/drills"><button class="ghost">All ${t.due} due puzzles</button></a>` : ""}
        </div>
      </div>
      ${focus ? `<aside class="focus"><span class="small">This week's focus</span><b>${esc(focus.label)}</b><p>${esc(focus.advice)}</p><a class="small" href="#/drills?motif=${focus.motif}">Practise it now</a></aside>` : ""}
    </section>

    <section class="home-year">
      <div class="sec-head"><h2>Your year at the board</h2>
        <span class="small">${plural(active, "day")} with training or games in the last year${h.totals.questions ? `, ${plural(h.totals.questions, "question")} to the teacher` : ""}.</span>
        <span class="yb-key small" aria-hidden="true">Less <i class="yb-sq lt l0"></i><i class="yb-sq dk l1"></i><i class="yb-sq lt l2"></i><i class="yb-sq dk l3"></i><i class="yb-sq lt l4"></i> More</span></div>
      ${yearBoard(h.year)}
    </section>

    <div class="home-cols">
      <section><h2>This week</h2>${weekLedger(h.week, h.last_week)}</section>
      <section class="home-feed"><h2>What you've been doing</h2>${feedList(h.feed, h.today)}</section>
    </div>

    <div class="grid cols-2 home-more">
      <section class="card"><h2>Review your latest games</h2>
        ${t.new_games.length ? t.new_games.map((g) => `<div class="newgame">
          <div><b>${g.game.user_score === 1 ? "Won" : g.game.user_score === 0 ? "Lost" : "Drew"}</b> against ${esc(opponent(g.game))}, ${ago(g.game.played_at)}<br>
          <span class="small">${plural(g.drill_ids.length, "key moment")} to find again${g.game.opening ? `, ${esc(openingName(g.game.opening))}` : ""}</span></div>
          <div class="row"><button data-review="${esc(g.game_id)}">Review</button><a href="#/analysis?game=${encodeURIComponent(g.game_id)}"><button class="ghost">Analyse</button></a></div></div>`).join("")
          : `<div class="empty small">Nothing new. Your games sync every few hours, and their key moments show up here.</div>`}
      </section>
      <section class="card"><h2>Your habits</h2>${t.habits.length ? habitBars(t.habits) : `<div class="empty small">Waiting for analysis.</div>`}
        ${t.timeouts ? `<p class="small">${t.timeouts} of your ${t.losses} losses were on time. Move faster in positions you know, and keep your time for the critical moments.</p>` : ""}</section>
    </div>

    <section class="home-trends"><h2>Over the last six months</h2>${trendCharts(h.trends)}</section>`;
  document.getElementById("t-start").onclick = () => startSession("Today's session", ids);
  $view.querySelectorAll("[data-review]").forEach((b) => (b.onclick = () => {
    const g = t.new_games.find((x) => x.game_id === b.dataset.review);
    startSession(`Review: your game against ${opponent(g.game)}`, g.drill_ids);
  }));
};

// ------------------------------------------------------------------ teacher chats
routes.chats = async () => {
  $view.innerHTML = `<div class="empty">Loading…</div>`;
  const rows = await api("/api/teacher/chats?limit=200");
  const cost = rows.reduce((a, r) => a + (r.cost || 0), 0);
  $view.innerHTML = `<h1>Teacher chats</h1>
    <p class="sub">Every conversation with the teacher, newest first. Opening one puts its position on the analysis board with the chat beside it, so you can carry on.</p>
    ${rows.length ? `<p class="small">${plural(rows.length, "chat")}${cost ? `, $${cost.toFixed(3)} in total` : ""}.</p>
      <div class="chats">${rows.map((r) => `<a class="chat-row" href="#/analysis?fen=${encodeURIComponent(r.fen)}&chat=${encodeURIComponent(r.id)}">
        ${miniBoard(r.fen, r.fen.split(" ")[1])}
        <div><b>${esc(r.title)}</b><span class="small">${date(r.updated_at)}, ${clock(r.updated_at)}. ${esc((r.model || "").split("/").pop())}${r.cost ? `, $${r.cost.toFixed(4)}` : ""}</span></div></a>`).join("")}</div>`
      : `<div class="empty">No chats yet. Open a game or the analysis board and press “Ask the teacher”.</div>`}`;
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
          <div class="saved-head"><b>${esc(r.title)}</b>${r.kind === "explanation" ? ` <span class="tag">teacher</span>` : ""}${r.drill_id ? ` <span class="tag win">in puzzles${r.drill_box != null ? `, step ${r.drill_box} of 6` : ""}</span>` : ""}</div>
          <div class="small">${date(r.created_at)}${r.href ? ` · <a href="${esc(r.href)}">where it's from</a>` : ""}</div>
          <div class="saved-note">${r.note ? note(r.note) : `<span class="small">No note.</span>`}</div>
          <div class="row">
            <a href="#/analysis?fen=${encodeURIComponent(r.fen)}"><button>Analyse</button></a>
            ${r.drill_id ? "" : `<button data-drill="${r.id}">Add to puzzles</button>`}
            <button class="ghost" data-edit="${r.id}">Edit note</button>
            <button class="ghost" data-del="${r.id}">Delete</button>
          </div>
        </div></div>`).join("")}</div>`
        : `<div class="empty small">Nothing saved yet. Open a game, a lesson or the analysis board and press ★ Save.</div>`}
    </div>
    <div class="card" style="margin-top:28px"><h2>Analyses</h2>
      ${ans.length ? `<table><tr><th>Name</th><th>Last changed</th><th></th></tr>${ans.map((a) => `<tr>
        <td><img class="fig" src="/static/pieces/${a.side}K.svg" alt=""> ${esc(a.name)}${a.game_id ? ` <span class="small">from a game</span>` : ""}</td>
        <td class="small">${ago(a.updated_at)}</td>
        <td class="r"><a href="#/analysis/${a.id}"><button>Open</button></a> <button class="ghost" data-adel="${a.id}">Delete</button></td></tr>`).join("")}</table>`
        : `<div class="empty small">No saved analyses. On the analysis board, explore a game or a position and press ★ Save analysis.</div>`}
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
    if (!confirm("Delete this saved position?")) return;
    await api(`/api/saved/${b.dataset.del}`, { method: "DELETE" });
    routes.saved();
  }));
  $view.querySelectorAll("[data-adel]").forEach((b) => (b.onclick = async () => {
    if (!confirm("Delete this analysis?")) return;
    await api(`/api/analyses/${b.dataset.adel}`, { method: "DELETE" });
    routes.saved();
  }));
};

// ------------------------------------------------------------------ repertoire
routes.repertoire = async () => {
  $view.innerHTML = `<div class="empty">Loading…</div>`;
  const [r, lessons] = await Promise.all([api(`/api/repertoire?${qs()}`), api("/api/lessons")]);
  const allTags = sortTags([...lessons, ...r.leaks, ...r.lines].flatMap((x) => x.tags || []));
  const none = `<p class="small tag-none" hidden>Nothing here has all the selected tags.</p>`;
  $view.innerHTML = `<div id="rep-root"><h1>Your repertoire</h1>
    <p class="sub">Opening lessons to build a repertoire, the opening positions you keep getting wrong, and the lines you saved from the analysis board. Each line trains move by move.</p>
    ${tagBar(allTags)}
    <div class="card"><h2>Opening lessons</h2>
      <div class="grid cols-2 lessons">
        <div data-tag-group><h3>As White</h3>${lessonCards(lessons.filter((l) => l.side === "w"))}${none}</div>
        <div data-tag-group><h3>As Black</h3>${lessonCards(lessons.filter((l) => l.side === "b"))}${none}</div>
      </div>
    </div>
    <div class="card" style="margin-top:28px" data-tag-group><h2>Opening habits to fix</h2>${none}
      ${r.leaks.length ? `<div class="rep">${r.leaks.map((l) => `<div class="rep-item" ${tagData(l.tags)}>
        ${miniBoard(l.fen, l.side, [{ uci: l.best, color: BEST }])}
        <div>${tagChips(l.tags)}<div class="rep-line">${lineText(l.line_san.slice(0, -1))} <b class="rep-fix">${lineText([l.line_san[l.line_san.length - 1]], l.line_san.length - 1)}</b></div>
          <p class="small">Wrong here ${times(l.missed)}${l.reached > l.missed ? ` out of ${l.reached}` : ""}: you played ${playedList(l)}. ${l.opening ? esc(openingName(l.opening)) + "." : ""}</p>
          <div class="row">${l.saved ? `<a href="#/line/${l.saved.id}"><button>Train this line</button></a>` : `<button class="primary" data-learn="${esc(l.epd)}">Learn this line</button>`}
            <a href="#/analysis?fen=${encodeURIComponent(l.fen)}"><button class="ghost">Analyse</button></a></div></div></div>`).join("")}</div>`
        : `<div class="empty small">No repeated opening mistakes with these filters.</div>`}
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
    if (!confirm("Delete this line and its exercises?")) return;
    await api(`/api/lines/${b.dataset.del}`, { method: "DELETE" });
    routes.repertoire();
  }));
};


// ------------------------------------------------------------------ opening tags
// Move tags ("vs 1.e4", "1...c5", "1.e4", "vs 1...e5") take the colour of their move, so "vs 1.e4" as Black
// and "1.e4" as White match. Style tags ("Solid", "Sharp") have their own colours and square corners.
const TAG_MOVE = {
  e4: "#b5482b", d4: "#2b5fb0", Nf3: "#6b46c1", c4: "#0f8277", Nc3: "#7a5230", g3: "#5a6b7d", b3: "#8a4f7d", f4: "#9a3412",
  e5: "#c27c0e", c5: "#b8325f", c6: "#2f855a", e6: "#7d6a12", d5: "#4048c8", d6: "#8a5a2b", Nf6: "#9c36b5", Nc6: "#4d7c0f", g6: "#0e7490", b6: "#64748b",
};
const TAG_STYLE = {
  Solid: "#475569", Sharp: "#c53030", Flexible: "#a16207", System: "#0f766e", "Open game": "#c2410c", "Closed game": "#1e40af",
  Hypermodern: "#7c3aed", Fianchetto: "#0369a1", "Low theory": "#15803d", "Theory-heavy": "#86198f",
};
const STYLE_ORDER = Object.keys(TAG_STYLE);
const TAG_RE = /^(vs )?(1\.(?:\.\.)?)(.+)$/;
const hashColor = (t) => { let h = 0; for (const c of t) h = (h * 31 + c.charCodeAt(0)) % 360; return `hsl(${h} 55% 38%)`; };
const tagColor = (t) => { const m = TAG_RE.exec(t); return m ? TAG_MOVE[m[3]] || hashColor(m[3]) : TAG_STYLE[t] || hashColor(t); };
function tagChip(t) {
  const m = TAG_RE.exec(t);
  const label = m ? `${m[1] || ""}${m[2].replace("...", "…")}${san(m[3])}` : esc(t);
  return `<button type="button" class="otag ${m ? "mv" : "st"}" data-tag="${esc(t)}" style="--c:${tagColor(t)}" title="Show only “${esc(t)}”">${label}</button>`;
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

function lessonCards(list) {
  return list.map((l) => `<div class="lesson-card" ${tagData(l.tags)}>
    <div class="lesson-head"><img class="fig" src="/static/pieces/${l.side}K.svg" alt=""> <b>${esc(l.title)}</b></div>
    ${tagChips(l.tags)}
    <p>${esc(l.summary)}</p>
    <p class="small">${l.reached ? `In your games: ${l.reached} game${l.reached === 1 ? "" : "s"}, ${pct(l.score)} score${l.left_book ? `; you left the book ${times(l.left_book)}` : ""}.` : "You haven't played into it yet."}
      ${l.chapters} chapters${l.added ? `, ${l.added} in your repertoire` : ""}.</p>
    <a href="#/lesson/${l.id}"><button class="${l.added ? "" : "primary"}">${l.added ? "Continue" : "Open lesson"}</button></a>
  </div>`).join("");
}

routes.lesson = async ([id], params) => {
  $view.innerHTML = `<div class="empty">Loading…</div>`;
  const L = await api(`/api/lessons/${id}`);
  const side = L.side;
  const y = L.yours;
  let ci = Math.min(+(params.ch || 0), L.chapters.length - 1);
  let pos = 0; // number of moves shown
  $view.innerHTML = `<p class="small"><a href="#/repertoire">Openings</a> › Lessons</p>
    <h1>${esc(L.title)}</h1><div id="ls-tags">${tagChips(L.tags)}</div><p class="sub">${esc(L.summary)}</p>
    <div class="grid cols-2" style="margin-bottom:30px">
      <div class="card"><h2>Key ideas</h2><ul class="ideas">${L.ideas.map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>
      <div class="card"><h2>In your games</h2>
        ${y.reached ? `<p class="small">You reached these lines in ${y.reached} games and scored ${pct(y.score)}.${y.deviations.length ? " Where you left the book on your own move:" : " You never left the book on your own move."}</p>
          <div class="devs">${y.deviations.map((d, k) => `<div class="dev" data-dev="${k}">
            ${miniBoard(d.fen, side, [{ uci: d.book_uci, color: BEST }, { uci: d.played_uci, color: BAD, opacity: 0.6 }])}
            <div class="small">After ${d.path.map(pathMove).join(" ")} you played <b>${moveNo(d.label)}${san(d.played)}</b> ${times(d.count)}${d.score != null ? ` (${pct(d.score)} score)` : ""}. The lesson plays <b>${moveNo(d.label)}${san(d.book)}</b>.</div></div>`).join("")}</div>`
          : `<p class="small">None of your games went into these lines yet. Learn them now and you'll be ready.</p>`}
      </div>
    </div>
    <div class="boardpage"><div id="lsboard"></div><div class="card">
      <div class="chapters" id="ls-chs">${L.chapters.map((c, k) => `<button data-ch="${k}" class="chap">${k + 1}. ${esc(c.title)}${c.line ? ` <span class="tag">in repertoire</span>` : ""}</button>`).join("")}</div>
      <div id="ls-stats" class="small"></div>
      <div class="rep-line" id="ls-moves"></div>
      <div class="lesson-note" id="ls-note"></div>
      <div class="row" style="margin-top:10px"><button id="ls-first">«</button><button id="ls-prev">‹ Back</button><button id="ls-next" class="primary">Next move ›</button><button id="ls-last">»</button></div>
      <div class="row" style="margin-top:16px" id="ls-actions"></div>
    </div></div>`;
  const board = new Board(document.getElementById("lsboard"), { orientation: side });
  setTeacher(() => {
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
  });
  document.getElementById("ls-tags").onclick = (e) => {
    const b = e.target.closest("[data-tag]");
    if (!b) return;
    sessionStorage.setItem("rep-tags", JSON.stringify([b.dataset.tag]));
    location.hash = "#/repertoire";
  };

  function show() {
    const ch = L.chapters[ci];
    const plies = ch.plies;
    const fen = pos < plies.length ? plies[pos].fen : ch.final_fen;
    board.set({ fen, legal: [], movable: null, last: pos ? plies[pos - 1].uci : null, arrows: [] });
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
    if (all) all.onclick = async () => { await post(`/api/lessons/${id}/add`, {}); toast("All chapters added: they're now in your daily session."); routes.lesson([id], { ch: ci }); };
    document.querySelectorAll("#ls-moves [data-pos]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); pos = +a.dataset.pos; show(); }));
  }
  const step = (d) => { pos = Math.max(0, Math.min(L.chapters[ci].plies.length, pos + d)); show(); };
  document.getElementById("ls-next").onclick = () => step(1);
  document.getElementById("ls-prev").onclick = () => step(-1);
  document.getElementById("ls-first").onclick = () => { pos = 0; show(); };
  document.getElementById("ls-last").onclick = () => { pos = L.chapters[ci].plies.length; show(); };
  document.querySelectorAll("#ls-chs .chap").forEach((b) => (b.onclick = () => { ci = +b.dataset.ch; pos = 0; show(); }));
  $view.querySelectorAll("[data-dev]").forEach((el) => (el.onclick = () => {
    const d = y.deviations[+el.dataset.dev];
    ci = d.chapter;
    pos = L.chapters[ci].plies.findIndex((p) => p.uci === d.book_uci && p.fen === d.fen) + 1 || 0;
    show();
    document.getElementById("lsboard").scrollIntoView({ behavior: "smooth", block: "center" });
  }));
  const key = (e) => {
    if (e.target.closest("input, textarea, select")) return;
    if (e.key === "ArrowRight") step(1);
    else if (e.key === "ArrowLeft") step(-1);
  };
  window.addEventListener("keydown", key);
  cleanup = () => window.removeEventListener("keydown", key);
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
  const ctx = { api, post, esc, san, toast, pct, Board, BEST, YOURS, BAD, setTeacher, START, saveDialog, openTeacher };
  const stop = await analysisView($view, parts, params, ctx);
  cleanup = typeof stop === "function" ? stop : null;
};

// ------------------------------------------------------------------ settings
routes.settings = async () => {
  const [accs, s, status, pgnSum] = await Promise.all([api("/api/accounts"), api("/api/settings"), api("/api/status"), api("/api/import/pgn/summary")]);
  const themePref = localStorage.getItem("theme") || "mocha";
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
        <input id="a-in" placeholder="lichess.org/@/you, chess.com/member/you, or just you" style="flex:1;min-width:320px">
        <select id="a-plat"><option value="auto">Auto-detect</option><option value="lichess">Lichess</option><option value="chesscom">Chess.com</option></select>
        <select id="a-max" title="How many of your most recent games to import first"><option value="">All games</option><option value="100">Last 100</option><option value="500" selected>Last 500</option><option value="2000">Last 2000</option></select>
        <button class="primary" id="a-add">Add &amp; import</button>
      </div>
      <p class="small">With a bare username and "Auto-detect", both sites are checked and every match is added. You can import older games later.</p>
    </div>
    <div class="card" style="margin-top:16px"><h2>Accounts</h2>
      ${accs.length ? `<table><tr><th>Site</th><th>User</th><th class="r">Games</th><th class="r">Analysed</th><th>Last sync</th><th></th></tr>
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
        <button class="primary" id="p-go">Import games</button>
      </div>
      <p class="small">Your side is found from the name box and your account usernames, or as whichever side the ChessUp AI didn't play.</p>
      <div id="p-out"></div>
      ${pgnSum.length ? `<p class="small">Imported so far: ${pgnSum.map((r) => `${esc(SITE[r.platform] || r.platform)} ${r.games} games (${r.analysed || 0} analysed, latest ${date(r.last)})`).join(" · ")}. Filter by them with "on ChessUp" at the top.</p>` : ""}
    </div>
    <div class="card" style="margin-top:16px"><h2>Analysis engine</h2>
      <div class="form">
        <label>Stockfish</label><div class="small">${status.stockfish ? `Found: <code>${esc(status.stockfish)}</code>` : `<span class="c-blunder">Not found.</span> Run <code>scripts/setup_stockfish.sh</code> or set a path below.`}</div>
        <label>Stockfish path</label><input data-s="stockfish_path" value="${esc(s.stockfish_path)}" placeholder="auto (bin/stockfish or PATH)">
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
        <span></span><div><button class="primary" id="s-save">Save settings</button></div>
      </div>
    </div>
    <div class="card" style="margin-top:16px"><h2>Teacher</h2>
      <div class="form">
        <label>Status</label><div class="small" id="t-status">Checking pi…</div>
        <label>Default model</label><select data-s="teacher_model" id="t-model"><option value="${esc(s.teacher_model)}">${esc(s.teacher_model)}</option></select>
        <div class="help">The model the teacher uses unless you pick another in the panel. Models come from the <code>pi</code> agent: every provider you're logged in to with <code>pi auth login</code>.</div>
        <label>Thinking</label><select data-s="teacher_thinking">${["off", "minimal", "low", "medium", "high"].map((t) => `<option ${s.teacher_thinking === t ? "selected" : ""}>${t}</option>`).join("")}</select>
        <div class="help">More thinking is slower and costs more, and usually explains better. Low is a good default.</div>
        <label>Answers per day</label><input data-s="teacher_daily_cap" type="number" min="0" value="${esc(s.teacher_daily_cap)}">
        <div class="help">A spending guard: the teacher stops answering after this many answers a day. 0 = no limit.</div>
        <span></span><div><button class="primary" id="t-save">Save settings</button></div>
      </div>
    </div>`;
  api("/api/teacher/status").then((t) => {
    if (!document.getElementById("t-status")) return; // left Settings before the answer came back
    document.getElementById("t-status").innerHTML = t.ready
      ? `Ready through <code>pi</code>: ${t.models.length} models. Today: ${t.today.answers} answer${t.today.answers === 1 ? "" : "s"}${t.today.cost ? `, $${t.today.cost.toFixed(4)}` : ""}.`
      : `<span class="c-blunder">${esc(t.reason || "pi has no models. Run pi auth login opencode-go on the server.")}</span>`;
    const sel = document.getElementById("t-model");
    if (t.models.length) {
      const groups = {};
      for (const m of t.models) (groups[m.provider] ||= []).push(m);
      sel.innerHTML = Object.entries(groups).map(([p, ms]) => `<optgroup label="${esc(p)}">${ms.map((m) => `<option value="${esc(m.id)}"${m.id === t.model ? " selected" : ""}>${esc(m.model)}</option>`).join("")}</optgroup>`).join("");
    }
  }).catch(() => { const el = document.getElementById("t-status"); if (el) el.textContent = "Couldn't reach the teacher."; });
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
    if (!confirm("Remove this account and all its imported games?")) return;
    await api(`/api/accounts/${b.dataset.del}`, { method: "DELETE" });
    routes.settings();
  });
  const sa = document.getElementById("a-syncall");
  if (sa) sa.onclick = async () => { const r = await post("/api/sync", {}); toast(r.started ? "Sync started." : r.message); };
  document.getElementById("t-save").onclick = () => document.getElementById("s-save").click();
  document.getElementById("s-save").onclick = async () => {
    const body = {};
    $view.querySelectorAll("[data-s]").forEach((i) => (body[i.dataset.s] = i.value));
    const r = await post("/api/settings", body);
    toast(r.note ? `Saved. ${r.note}` : "Saved.");
  };
};

route();
