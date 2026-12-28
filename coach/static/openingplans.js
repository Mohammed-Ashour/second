// "What's the plan?": a separate mode of the lesson board for a chapter's strategic plan. The pieces stand still at the
// plan's anchor position while numbered steps draw multi-turn routes, support lines and key squares over them.
// The lesson page underneath is only hidden, never rebuilt, so closing returns to the same chapter, move, personal
// variation, drawings, scroll and focus. Nothing here asks a model for anything unless a button says so.

import { DRAW } from "./board.js";

const SQUARE = /^[a-h][1-8]$/;
const PIECE = { P: "pawn", N: "knight", B: "bishop", R: "rook", Q: "queen", K: "king" };
const MARK = { green: DRAW.g, red: DRAW.r, blue: DRAW.b, yellow: DRAW.y };
const sideName = (c) => (c === "w" ? "White" : "Black");
const capital = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const isSquare = (s) => typeof s === "string" && SQUARE.test(s);
// Drafts not kept yet, by lesson and chapter: closing the plan or leaving the page doesn't throw away a paid answer.
// Only in this tab's memory, and checked against the chapter's hash before one is shown again (see load).
const drafts = new Map();
const MAX_DRAFTS = 12;
function hold(key, draft) {
  drafts.delete(key);
  drafts.set(key, draft);
  if (drafts.size > MAX_DRAFTS) drafts.delete(drafts.keys().next().value); // the oldest
}
const placement = (fen) => String(fen || "").split(" ").slice(0, 2).join(" ");

function pieceAt(fen, sq) {
  const row = String(fen).split(" ")[0].split("/")[8 - +sq[1]] || "";
  let file = 0;
  for (const ch of row) {
    if (/\d/.test(ch)) { file += +ch; continue; }
    if (file === sq.charCodeAt(0) - 97) return PIECE[ch.toUpperCase()] || "";
    file++;
  }
  return "";
}

export function planMode({ api, esc, san, toast, askInline, setTeacher, getTeacher, openTeacher, evaluate, moveName,
  board, study, controls, panel, caption, nav, status, lesson, id, side }) {
  const host = panel.parentElement; // the side panel scrolls on its own on wide screens
  const page = host.parentElement, stage = nav.parentElement; // the stage (board and step bar) is sticky on small screens
  let view = null; // the open plan: chapter, what to put back on closing
  let data = null, problem = null; // the GET response, or why it failed
  let task = null; // "draft" | "keep" | "remove" while that request runs
  let notice = null; // a failed action's message, shown inline
  let tab = "own", step = 0;
  let seq = 0, abort = null; // every open, close or new request makes older answers stale

  const other = side === "w" ? "b" : "w";
  const chapter = () => lesson.chapters[view.chapter];
  const url = (tail = "") => `/api/lessons/${encodeURIComponent(id)}/plan${tail}?chapter=${view.chapter}`;
  const key = () => `${id}/${view.chapter}`;
  const draft = () => drafts.get(key());
  const plan = () => draft()?.plan || data?.plan || null;
  const position = (ply) => chapter().plies[ply]?.fen ?? (ply === chapter().plies.length ? chapter().final_fen : null);
  const where = (ply) => (ply ? `after ${moveName(chapter().plies[ply - 1])}` : "the starting position");
  const matches = (at) => Number.isInteger(at?.ply) && !!at.fen && placement(at.fen) === placement(position(at.ply));
  // A plan's marks are only drawn on the position they were written for.
  const drawable = () => { const p = plan(); return !!p && (!!draft() || !data.stale) && matches(p.anchor); };
  const diagrams = () => (data?.author_diagrams || []).filter(matches);
  const beats = () => (plan()?.beats || []).filter((b) => b.actor === (tab === "own" ? side : other));
  const items = () => (tab === "author" ? diagrams() : beats());

  // ---------------------------------------------------------------- requests
  function begin() {
    abort?.abort();
    abort = new AbortController();
    return { n: ++seq, signal: abort.signal };
  }

  async function load() {
    const { n, signal } = begin();
    data = problem = notice = task = null;
    render();
    await draft()?.saving; // kept a moment ago, then closed: the answer below should already have it
    if (n !== seq) return;
    try {
      const r = await api(url(), { signal });
      if (n !== seq) return;
      data = r;
      if (draft() && (r.source === "builtin" || draft().source_hash !== r.source_hash)) drafts.delete(key());
    } catch (e) {
      if (n !== seq) return;
      problem = e.message;
    }
    reset();
    if (!problem) announce();
    if (data && data.teacher_ready == null) checkTeacher(n, signal);
  }

  // The plan itself never waits for pi; whether the teacher can draft or answer is asked separately.
  async function checkTeacher(n, signal) {
    let ok = false;
    try { ok = (await api(url("/ready"), { signal })).teacher_ready === true; } catch { /* treat as not connected */ }
    if (n !== seq || !data) return;
    data.teacher_ready = ok;
    render();
  }

  async function write() {
    if (task) return;
    const { n, signal } = begin();
    task = "draft";
    notice = null;
    render();
    try {
      const r = await api(url("/draft"), { method: "POST", signal });
      if (n !== seq) return;
      hold(key(), r);
      task = null;
      reset();
      announce();
    } catch (e) {
      if (n !== seq) return;
      task = null;
      notice = e.message;
      render();
    }
  }

  // Keeping is not cancelled by closing: the choice was made. The answer only touches the page if this draft is still shown.
  async function keep() {
    const at = key(), kept = draft();
    if (task || kept.saving) return; // reopened while it is still being saved
    const here = () => !!view && key() === at && draft() === kept;
    let settled;
    task = "keep";
    kept.saving = new Promise((done) => { settled = done; });
    notice = null;
    render();
    try {
      const r = await api(url(), { method: "PUT", body: { draft_id: kept.draft_id, source_hash: kept.source_hash } });
      const shown = here();
      if (drafts.get(at) === kept) drafts.delete(at);
      if (!shown) return;
      seq++; // an older GET must not put the unsaved state back
      data = r;
      problem = task = null;
      render();
      toast("Plan kept for this chapter.");
    } catch (e) {
      kept.saving = null;
      kept.failed = true; // it may have expired on the server, so offer another one
      if (!here()) { toast(`The plan wasn't kept: ${e.message}`); return; }
      task = null;
      notice = e.message;
      render();
    } finally {
      settled();
    }
  }

  function discard() {
    const at = key(), dropped = draft();
    drafts.delete(at);
    notice = null;
    reset();
    toast("Draft discarded.", 6000, { label: "Undo", run: () => {
      if (drafts.has(at)) return;
      hold(at, dropped); // also after leaving the page: opening the plan again checks it
      if (panel.isConnected && view && key() === at && data && !task) reset();
    } });
  }

  async function remove(button) {
    if (task || !(await askInline(button, "Remove this saved plan?", "Remove")) || !button.isConnected || task) return;
    const { n, signal } = begin();
    task = "remove";
    render();
    try {
      await api(url(), { method: "DELETE", signal });
      if (n === seq) load();
    } catch (e) {
      if (n !== seq) return;
      task = null;
      notice = e.message;
      render();
    }
  }

  // ---------------------------------------------------------------- the board
  const announce = () => { status.textContent = `${draft() ? "Draft ready: " : ""}${panel.querySelector("h2").textContent}`; };
  function reset() {
    tab = plan() ? (beats_of(side).length || !beats_of(other).length ? "own" : "other") : diagrams().length ? "author" : "own";
    step = 0;
    render();
  }
  const beats_of = (c) => (plan()?.beats || []).filter((b) => b.actor === c);

  // What the board shows now: a real chapter position with its marks, or null for the lesson position left behind.
  function frame() {
    if (!data || problem) return null;
    if (tab === "author") {
      const d = diagrams()[step];
      return d && { ply: d.ply, fen: d.fen, kind: "Author's diagram",
        arrows: (d.arrows || []).filter((a) => isSquare(a.from) && isSquare(a.to)).map((a) => ({ uci: a.from + a.to, color: MARK[a.color] || DRAW.g })),
        plan: { rings: (d.squares || []).filter((s) => isSquare(s.square)).map((s) => ({ sq: s.square, color: MARK[s.color] || DRAW.g })) } };
    }
    if (!drawable()) return null;
    const p = plan(), b = beats()[step];
    return { ply: p.anchor.ply, fen: p.anchor.fen, kind: "Plan anchor", arrows: [], plan: b ? {
      routes: routes(b), support: bare(b), rings: squares(b).map((sq) => ({ sq })) } : null };
  }
  const routes = (b) => (b.routes || []).filter((r) => Array.isArray(r.path) && r.path.length > 1 && r.path.every(isSquare));
  const support = (b) => (b.support || []).filter((s) => Array.isArray(s) && s.length === 2 && s.every(isSquare));
  // Support lines to draw: one along a route's own leg would fill its dashes and make it look like a settled move.
  const bare = (b) => support(b).filter(([a, z]) => !routes(b).some((r) => r.path.some((sq, i) => sq === a && r.path[i + 1] === z)));
  const squares = (b) => (b.squares || []).filter(isSquare);

  function paint() {
    const f = frame(), left = view.board;
    board.set(f ? { fen: f.fen, last: null, arrows: f.arrows, plan: f.plan } : { fen: left.fen, last: left.last, arrows: [], plan: null });
    const check = f ? f.ply > 0 && /[+#]$/.test(chapter().plies[f.ply - 1].san) : !!left.checkSquare;
    if (check || board.checkSquare) board.setCheck(check);
    caption.innerHTML = f ? `<p><b>${f.kind}</b> · ${where(f.ply)}</p>${legend(f)}`
      : `<p>The board shows ${view.variation ? "your variation" : "your place in the lesson"}.</p>`;
    // Questions go to the position on the board: the plan's anchor or the author's diagram, otherwise the lesson as before.
    if (!f) setTeacher(view.teacher);
    else setTeacher(() => ({
      label: `${f.kind}, ${where(f.ply)}`,
      context: { kind: "lesson", fen: f.fen, moves: chapter().plies.slice(0, f.ply).map((p) => p.uci), user_color: side,
        title: `Opening lesson "${lesson.title}", chapter "${chapter().title}"`, note: teacherNote() },
      showMove: (uci) => board.setArrows([{ uci, color: DRAW.b }]),
    }));
  }

  function legend(f) {
    const line = (cls) => `<svg viewBox="0 0 1 .3" aria-hidden="true"><path class="plan-${cls} case" d="M.05 .15H.95"/><path class="plan-${cls} core" d="M.05 .15H.95"/></svg>`;
    if (tab === "author") return `<p class="small">Arrows and circles as the author drew them.</p>`;
    const out = [];
    if (f.plan?.routes.length) out.push(`<span>${line("route")}An idea over several turns, not a forced sequence</span>`);
    if (f.plan?.support.length) out.push(`<span>${line("support")}Covers that square</span>`);
    if (f.plan?.rings.length) out.push(`<span><svg viewBox="0 0 1 1" aria-hidden="true"><circle class="plan-ring case" cx=".5" cy=".5" r=".38"/><circle class="plan-ring core" cx=".5" cy=".5" r=".38"/></svg>Key square</span>`);
    return out.length ? `<p class="small plan-legend">${out.join("")}</p>` : "";
  }

  // ---------------------------------------------------------------- words
  // Every mark on the board also has these words next to it.
  const routeText = (r) => `${capital(PIECE[r.piece] || "piece")}: ${r.path.join(" → ")}`;
  function supportText(b, fen) {
    // A line can start where one of this step's routes leads: that piece isn't there yet.
    const later = new Map(routes(b).flatMap((r) => r.path.slice(1).map((sq) => [sq, PIECE[r.piece] || "piece"])));
    const now = new Map(), out = [];
    for (const [a, z] of support(b)) {
      if (later.has(a)) out.push(`From ${a}, the ${later.get(a)} covers ${z}`);
      else now.set(z, [...(now.get(z) || []), `${pieceAt(fen, a)} ${a}`.trim()]);
    }
    return [...[...now].map(([z, from]) => capital(`${from.length > 1 ? `${from.slice(0, -1).join(", ")} and ${from.at(-1)} cover` : `${from[0]} covers`} ${z}`)), ...out];
  }
  const beatLines = (b) => [...supportText(b, plan().anchor?.fen || ""),
    ...(squares(b).length ? [`Key square${squares(b).length === 1 ? "" : "s"}: ${squares(b).join(", ")}`] : [])];
  function markLines(d) {
    const list = (rows, name) => (rows.length ? [`${name}: ${rows.join(", ")}`] : []);
    return [...list((d.arrows || []).filter((a) => isSquare(a.from) && isSquare(a.to)).map((a) => `${a.from} → ${a.to} (${MARK[a.color] ? a.color : "green"})`), "Arrows"),
      ...list((d.squares || []).filter((s) => isSquare(s.square)).map((s) => `${s.square} (${MARK[s.color] ? s.color : "green"})`), "Squares")];
  }

  function teacherNote() {
    const at = items()[step];
    if (tab === "author") return `The student is looking at the author's own diagram here. ${markLines(at).join(". ")}. ${at.note || ""}`;
    const p = plan();
    const from = p.origin === "ai_draft" ? "an AI-written plan that nobody has reviewed" : "the lesson's plan";
    const all = (p.beats || []).map((b) => `- ${sideName(b.actor)}: ${b.title}. ${b.text} (${[...routes(b).map(routeText), ...beatLines(b)].join("; ")})`).join("\n");
    return `The student is reading ${from} for this chapter. Its routes are ideas over several turns, not a move sequence.\nGoal: ${p.goal}\n${all}\nWatch: ${p.watch || ""}${at ? `\nThey are on the step "${at.title}".` : ""}`;
  }
  const plain = (html) => { const d = document.createElement("div"); d.innerHTML = html; d.querySelectorAll("img[alt]").forEach((i) => i.replaceWith(i.alt)); return d.textContent; };

  function ask() {
    const f = frame(), at = items()[step];
    if (!f || !at) return;
    const place = `In the chapter "${chapter().title}", ${plain(where(f.ply))}`;
    // The teacher may still be loading when the plan closes or the page changes: the question keeps the position it was asked about.
    openTeacher({ point: getTeacher()(), question: tab === "author" ? `${place}: what is the author's diagram showing, and why does it matter?`
      : `${place}, one idea for ${sideName(at.actor)} is "${at.title}". Why does it make sense here, and what should make me change the plan?` });
  }
  function askVariation() {
    close();
    openTeacher({ point: getTeacher()?.(), question: "What is the plan for both sides in this position from my own variation, and does the chapter's plan still work here?" });
  }

  function sourceText() {
    const p = plan();
    if (tab === "author") return `From the author of this ${lesson.custom ? "repertoire" : "lesson"}`;
    if (p.origin !== "ai_draft") return `Written for this lesson · ${esc(lesson.title)}`;
    const model = p.model ? ` · ${esc(String(p.model).split("/").pop())}` : "";
    if (draft()) return `AI draft${model} · not saved, not reviewed`;
    const day = p.created_at ? ` · ${new Date(p.created_at * 1000).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" })}` : "";
    return `AI plan you kept${model}${day} · not reviewed by a coach`;
  }

  // ---------------------------------------------------------------- the panel
  const act = (name, label, cls = "") => `<button type="button" data-act="${name}" class="${cls}"${task ? " disabled" : ""}>${label}</button>`;
  const notesHtml = () => `<ul class="plan-notes">${data.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>`;
  const alertHtml = () => (notice ? `<p class="plan-alert" role="alert">${esc(notice)}</p>` : "");

  const waiting = () => `<div class="plan-wait" role="status"><p>${draft() ? "Drafting another plan for this chapter… The draft you have stays until it's ready." : "Drafting a plan for this chapter…"}</p>
        <p class="small">It can take up to two minutes. If you stop waiting or close the plan, the teacher may still finish; the ${draft() ? "new " : ""}draft is lost and still counts toward the daily limit.</p>
        <button type="button" data-act="cancel" class="ghost">Stop waiting</button></div>`;
  const oldNote = () => (data.stale && !plan() ? `<p class="plan-alert plan-old">You kept a plan for an earlier version of this chapter. The chapter has changed since, so that plan is hidden.</p>` : "");

  function draftOffer() {
    if (task === "draft") return waiting();
    if (data.teacher_ready == null) return `<p class="small">Checking whether the teacher is connected…</p>`;
    if (!data.teacher_ready) {
      return `<p class="small">Connect the teacher in <a href="#/settings">Settings</a> to draft a visual plan. ${data.notes?.length ? "These notes work without it." : "The lesson works without it."}</p>`;
    }
    return `${alertHtml()}<div class="row plan-actions">${act("draft", notice ? "Try again" : data.stale ? "Draft a new plan" : "Draft a visual plan", "primary")}</div>
      <p class="small">Only this chapter. Uses your teacher model and counts toward its daily limit.</p>`;
  }

  function variationNote(has) {
    if (!view.variation) return "";
    return `<div class="plan-variation"><p>You came from a personal variation. ${has ? `This belongs to the chapter ${tab === "author" ? "where the author drew it" : "position named under the board"}, so it may not fit yours.` : "Anything written here is about the chapter, not your position."}</p>
      ${data.teacher_ready ? act("variation", "Ask the teacher about my position") : ""}</div>`;
  }

  function body() {
    if (problem) return `<h2>The plan didn't load</h2><p class="plan-alert" role="alert">${esc(problem)}</p><div class="row plan-actions">${act("retry", "Try again")}</div>`;
    if (!data) return `<p class="plan-wait" role="status">Loading the plan…</p>`;
    const p = plan(), author = diagrams();
    const tabs = [...(p ? [["own", `Your plan · ${sideName(side)}`], ...(beats_of(other).length ? [["other", `Their plan · ${sideName(other)}`]] : [])] : []),
      ...(author.length ? [["author", "Author's diagrams"]] : [])];
    const switcher = tabs.length > 1 ? `<div class="plan-sides" role="group" aria-label="Whose plan">${tabs.map(([k, label]) => `<button type="button" data-tab="${k}" aria-pressed="${k === tab}">${label}</button>`).join("")}</div>` : "";
    if (!p && tab !== "author") {
      const notes = data.notes?.length;
      return `${variationNote(false)}${oldNote()}<h2>${notes ? "Notes on this chapter" : "No plan written yet"}</h2>
        ${notes ? `<p class="plan-source">From the ${lesson.custom ? "repertoire's" : "lesson's"} own notes · no visual plan yet</p>${notesHtml()}` : `<p>This chapter has moves but no strategic notes.</p>`}${draftOffer()}`;
    }
    const heading = tab === "author" ? "The author's diagrams" : tab === "other" ? `${sideName(other)}'s ideas` : p.goal;
    const list = items().map((x, k) => (tab === "author"
      ? `<li><button type="button" class="plan-step" data-step="${k}"><span>${capital(where(x.ply))}</span></button></li>`
      : `<li><button type="button" class="plan-step" data-step="${k}"><span class="plan-num" aria-hidden="true">${k + 1}</span><span>${esc(x.title)}</span></button></li>`)).join("");
    const old = tab !== "author" && !drawable();
    const saved = p && !draft() && data.source === "saved" && tab !== "author";
    const actions = tab === "author" ? "" : draft()
      ? `${act("keep", task === "keep" ? "Keeping…" : "Keep this plan", "primary")}${act("discard", "Discard", "ghost")}${notice || draft().failed ? act("draft", "Draft again", "ghost") : ""}` : "";
    const offer = old || (!p && tab === "author");
    return `${variationNote(true)}${oldNote()}<h2>${esc(heading)}</h2>${switcher}
      ${old ? `<p class="plan-alert">This plan was written for an earlier version of the chapter, so its arrows are hidden.</p>` : ""}
      ${tab === "author" ? `<ul class="plan-steps">${list}</ul>` : `<ol class="plan-steps">${list}</ol>`}
      <div class="plan-detail" id="plan-detail" aria-live="polite"></div>
      ${tab !== "author" && p.watch ? `<p class="plan-watch"><b>Before you go on:</b> ${esc(p.watch)}</p>` : ""}
      <p class="plan-source">${sourceText()}</p>
      ${draft()?.note && tab !== "author" ? `<p class="small">${esc(draft().note)}</p>` : ""}
      ${offer ? "" : alertHtml()}
      ${task === "draft" ? waiting() : `<div class="row plan-actions">${actions}${data.teacher_ready && !old && list ? act("ask", tab === "author" ? "Ask the teacher about this" : "Ask the teacher why") : ""}${saved ? act("remove", "Remove plan", "ghost") : ""}</div>`}
      ${p?.origin === "ai_draft" && data.notes?.length && tab !== "author" ? `<details class="plan-more"><summary>The chapter's own notes</summary>${notesHtml()}</details>` : ""}
      ${tab === "author" && !p && data.notes?.length ? `<details class="plan-more"><summary>Notes on this chapter</summary>${notesHtml()}</details>` : ""}
      ${offer && task !== "draft" ? draftOffer() : ""}`;
  }

  function render() {
    const inside = panel.contains(document.activeElement) && document.activeElement;
    const again = inside && ["act", "tab", "step"].map((k) => inside.dataset[k] !== undefined && `[data-${k}="${inside.dataset[k]}"]`).find(Boolean);
    panel.innerHTML = `<button type="button" class="ghost plan-back" data-act="close">‹ ${view.back}</button>${body()}`;
    panel.setAttribute("aria-busy", String(!!task || (!data && !problem)));
    select(step);
    if (!inside) return;
    const next = (again && panel.querySelector(`${again}:not(:disabled)`)) || panel.querySelector("h2") || panel.querySelector(".plan-back");
    if (next.matches("h2")) next.tabIndex = -1;
    next.focus({ preventScroll: true });
  }

  // Change step in place, so the pressed button keeps its focus and only the text below is announced.
  function select(k) {
    step = Math.max(0, Math.min(items().length - 1, k));
    panel.querySelectorAll("[data-step]").forEach((b) => b.setAttribute("aria-pressed", String(+b.dataset.step === step)));
    const detail = panel.querySelector("#plan-detail"), at = items()[step];
    showNav(at);
    if (detail && at) {
      const lines = tab === "author" ? markLines(at) : beatLines(at);
      detail.innerHTML = `<p class="plan-title sr-only">${stepTitle(at)}</p>${tab === "author" ? "" : routes(at).map((x) => `<p class="plan-route-text">${esc(routeText(x))}</p>`).join("")}${lines.map((l) => `<p class="plan-mark-text">${esc(l)}</p>`).join("")}<p>${esc((tab === "author" ? at.note : at.text) || "")}</p>${(at.warnings || []).map(w => `<p class="plan-alert" role="note">${esc(w)}</p>`).join("")}`;
    } else if (detail) detail.innerHTML = `<p>No separate steps for this side.</p>`;
    paint();
  }

  const stepTitle = (at) => (tab === "author" ? capital(where(at.ply)) : esc(at.title));

  // The bar right under the board: on a phone the list of steps is too far down to reach for while looking at the pieces.
  function showNav(at) {
    const what = tab === "author" ? "diagram" : "step", total = items().length;
    nav.hidden = !at && !!(data || problem);
    nav.style.visibility = at ? "" : "hidden"; // keeps its place while the plan loads
    if (!at) return;
    nav.querySelector("span").textContent = `${capital(what)} ${step + 1} of ${total}`;
    nav.querySelector("b").innerHTML = stepTitle(at);
    nav.querySelectorAll("button").forEach((b) => {
      const to = step + +b.dataset.go;
      b.setAttribute("aria-label", `${+b.dataset.go < 0 ? "Previous" : "Next"} ${what}`);
      b.setAttribute("aria-disabled", String(to < 0 || to >= total)); // not disabled, which would drop the keyboard focus
    });
  }

  function go(k) {
    if (k < 0 || k >= items().length) return;
    select(k);
    reveal();
  }
  // Where the stage is sticky, bring the step's words next to it when they aren't fully in view.
  function reveal() {
    const detail = panel.querySelector("#plan-detail");
    if (!detail || !sticky()) return;
    const d = detail.getBoundingClientRect(), s = stage.getBoundingClientRect();
    const top = s.left < d.right && s.right > d.left ? stage.offsetHeight : 0; // under the board, or beside it
    const bottom = window.innerHeight - (document.getElementById("bottom-nav")?.offsetHeight || 0);
    if (d.top >= Math.max(top, s.top + top) && d.bottom <= bottom) return;
    window.scrollBy({ top: d.top - top - 8, behavior: "instant" });
  }
  const sticky = () => getComputedStyle(stage).position === "sticky";

  nav.onclick = (e) => {
    const b = e.target.closest("button");
    if (b && view) go(step + +b.dataset.go);
  };

  panel.onclick = (e) => {
    const b = e.target.closest("button");
    if (!b || !view || b.disabled) return;
    if (b.dataset.step !== undefined) { go(+b.dataset.step); return; }
    if (b.dataset.tab) { if (b.dataset.tab !== tab) { tab = b.dataset.tab; step = 0; render(); } return; }
    ({ close, retry: load, draft: write, keep, discard, ask, variation: askVariation, remove: () => remove(b),
      cancel: () => { begin(); task = null; render(); } })[b.dataset.act]?.();
  };

  // ---------------------------------------------------------------- open and close
  // { chapter, opener, back: label html, variation: the moves of a personal variation, or null }
  function open(next) {
    if (view) return;
    const active = document.activeElement;
    view = { ...next, focus: active && active !== document.body ? active : next.opener, scroll: [window.scrollX, window.scrollY],
      panelTop: host.scrollTop, board: board.snapshot(), teacher: getTeacher() };
    study.hidden = true;
    controls.style.display = "none";
    panel.hidden = caption.hidden = false;
    page.classList.add("planning");
    board.clearDrawings(false);
    board.onMove = null;
    board.set({ legal: [], movable: null, arrows: [] });
    evaluate(null); // the rail scores the lesson position, and a score is no verdict on a plan
    tab = "own";
    step = 0;
    load();
    panel.querySelector(".plan-back").focus({ preventScroll: true });
    host.scrollTop = 0;
    if (sticky()) { window.scrollBy({ top: page.getBoundingClientRect().top, behavior: "instant" }); return; }
    const top = board.el.getBoundingClientRect().top;
    if (top < 0 || top > window.innerHeight / 2) board.el.scrollIntoView({ block: "start" });
  }

  // Stop the plan without putting the board back: the page is about to show something else.
  function leave() {
    if (!view) return;
    seq++;
    abort?.abort();
    abort = task = data = problem = notice = null;
    view = null;
    panel.hidden = caption.hidden = nav.hidden = true;
    panel.innerHTML = caption.innerHTML = status.textContent = "";
    page.classList.remove("planning");
    study.hidden = false;
    controls.style.display = "";
    board.plan = null;
  }

  function close() {
    if (!view) return;
    const { board: left, teacher, focus, opener, scroll, panelTop } = view;
    leave();
    board.restore(left);
    setTeacher(teacher);
    evaluate(left.fen);
    host.scrollTop = panelTop;
    (focus?.isConnected ? focus : opener).focus({ preventScroll: true });
    window.scrollTo({ left: scroll[0], top: scroll[1], behavior: "instant" });
  }

  return {
    open, leave,
    fen: () => (view ? view.board.fen : null), // the lesson position waiting behind the plan
    hold(arrows) { if (view) view.board.arrows = arrows; return !!view; },
    // Left and right go through the steps while the plan is open. True when the page should leave the key alone.
    key(e) {
      if (!view) return false;
      if ((e.key === "ArrowRight" || e.key === "ArrowLeft") && !e.ctrlKey && !e.metaKey && !e.altKey) {
        const onStep = document.activeElement?.closest("[data-step]");
        go(step + (e.key === "ArrowRight" ? 1 : -1));
        if (onStep) panel.querySelector(`[data-step="${step}"]`)?.focus({ preventScroll: true });
      }
      return true;
    },
    escape(e) {
      if (e.key !== "Escape" || !view || document.body.classList.contains("teacher-open")
        || document.querySelector("dialog[open], .share-pop") || e.target.closest?.(".ask-inline, input, textarea, select")) return;
      e.preventDefault();
      e.stopPropagation();
      close();
    },
    destroy() { seq++; abort?.abort(); view = null; },
  };
}
