// Bring your own repertoire: the "Add repertoire" panel on Openings → My repertoire, the actions on your own
// repertoire cards (rename, share, delete) and the Share menu on lesson pages. Loaded on demand by app.js.
// Flow: pick a source (search an opening or a Lichess study, a study link, a PGN, your games)
//   → POST /api/repertoires/preview (with merge_into to add to one you have) → check and edit
//   → POST /api/repertoires, or POST /api/repertoires/{id}/merge.

const SOURCES = [
  { id: "search", label: "Search" },
  { id: "lichess", label: "Lichess study" },
  { id: "pgn", label: "PGN" },
  { id: "games", label: "From my games" },
];
const SIDE_NAME = { w: "White", b: "Black" };
const STATUS = { new: "New", duplicate: "Already have", extends: "Extends yours" };
const OPENINGS_SHOWN = 8;

let X = null; // helpers from app.js: api, post, esc, san, toast, tagLabel, styleTags, own, reload

const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// Recognise a pasted Lichess URL: a study, opening or game link. Returns null when the text isn't a URL,
// or { type: "url" } for a URL we can't import.
function parseLichessUrl(text) {
  const t = (text || "").trim();
  if (!t) return null;
  let m;
  if ((m = t.match(/^https:\/\/(?:www\.)?lichess\.org\/study\/([A-Za-z0-9]{8})(?:\/([A-Za-z0-9]{8}))?\/?$/))) {
    return { type: "study", url: t };
  }
  if ((m = t.match(/^https:\/\/(?:www\.)?lichess\.org\/opening\/([^/?#]+)(?:\/([^?#]*))?\/?$/))) {
    const dec = (s) => { try { return decodeURIComponent(s); } catch { return s; } };
    const name = dec(m[1]).replace(/_/g, " ").trim();
    const moves = m[2] ? dec(m[2]).replace(/_/g, " ").trim().split(/\s+/).filter(Boolean) : [];
    return { type: "opening", name, moves };
  }
  if ((m = t.match(/^https:\/\/(?:www\.)?lichess\.org\/([A-Za-z0-9]{8})(?:[A-Za-z0-9]{4})?(?:\/(white|black))?(?:#\d+)?\/?$/))) {
    return { type: "game", url: t, side: m[2] || null };
  }
  if (/^https?:\/\//i.test(t) || /^www\./i.test(t)) return { type: "url" };
  return null;
}

export function mountRepertoire(ctx) {
  X = ctx;
  const root = ctx.root;
  const panel = root.querySelector("#rep-add");
  const openBtn = root.querySelector("#rep-add-btn");
  const bring = root.querySelector(".rep-bring");
  const own = ctx.own || [];
  const state = {
    source: "search", text: "", url: "", side: "auto", gameSide: "w", depth: "12", dest: "new",
    q: "", openings: [], openingsAll: false, opening: null, openingSide: "w", openingDepth: "7",
    studies: [], studyPage: 1, studyNext: null, studyErr: "", studyBusy: false, studyQ: "",
    studyOrder: "popular", studyOrderQ: "", urlAction: null, openingHighlight: null, openingHighlightIndex: -1,
    preview: null, request: null, busy: false, styles: new Set(),
  };
  const target = () => own.find((r) => String(r.rep_id) === String(state.dest));

  const open = (source) => {
    if (source) { state.source = source; state.preview = null; }
    panel.hidden = false;
    if (bring) bring.hidden = true;
    openBtn.setAttribute("aria-expanded", "true");
    state.preview ? renderPreview() : renderForm();
    panel.scrollIntoView({ block: "nearest", behavior: reduced() ? "auto" : "smooth" });
    if (!state.preview) panel.querySelector(state.source === "search" ? "#rep-q" : "[role=tab][aria-selected=true]")?.focus();
  };
  const close = () => {
    panel.hidden = true;
    if (bring) bring.hidden = false;
    openBtn.setAttribute("aria-expanded", "false");
    openBtn.focus();
  };
  openBtn.onclick = () => (panel.hidden ? open() : close());
  root.querySelectorAll("[data-rep-open]").forEach((b) => (b.onclick = () => open(b.dataset.repOpen)));
  const onKey = (e) => {
    if (!panel.isConnected) { document.removeEventListener("keydown", onKey); return; }
    if (e.key === "Escape" && !panel.hidden && !e.defaultPrevented && !document.querySelector("dialog[open]")) { e.preventDefault(); close(); }
  };
  document.addEventListener("keydown", onKey);
  const hashParams = new URLSearchParams(location.hash.split("?")[1] || "");
  if (hashParams.get("add")) open(SOURCES.some((s) => s.id === hashParams.get("add")) ? hashParams.get("add") : null);

  // ---------------------------------------------------------------- step 1: the source
  function destField() {
    if (!own.length) return "";
    return `<label class="rep-dest">Save as<select id="rep-dest">
      <option value="new"${state.dest === "new" ? " selected" : ""}>A new repertoire</option>
      <optgroup label="Add to one of yours">${own.map((r) => `<option value="${X.esc(r.rep_id)}"${String(r.rep_id) === String(state.dest) ? " selected" : ""}>${X.esc(r.title)} (${SIDE_NAME[r.side]})</option>`).join("")}</optgroup>
    </select></label>`;
  }

  function sideField() {
    const t = target();
    if (t) return `<p class="small rep-side-fixed">Read as ${SIDE_NAME[t.side]}, the side of “${X.esc(t.title)}”.</p>`;
    return `<fieldset class="rep-side"><legend>I play</legend>${[["auto", "Auto"], ["w", "White"], ["b", "Black"]].map(([v, l]) =>
      `<label><input type="radio" name="rep-side" value="${v}"${state.side === v ? " checked" : ""}> ${l}</label>`).join("")}</fieldset>`;
  }

  // Side and depth for an opening or your games; a repertoire you add to fixes the side.
  function sideDepth(sideKey, depthKey, depths) {
    const t = target();
    return `<div class="rep-fields">
      ${t ? `<p class="small rep-side-fixed">As ${SIDE_NAME[t.side]}, the side of “${X.esc(t.title)}”.</p>` : `<label class="rep-label">I play<select data-k="${sideKey}">${["w", "b"].map((v) => `<option value="${v}"${state[sideKey] === v ? " selected" : ""}>${SIDE_NAME[v]}</option>`).join("")}</select></label>`}
      <label class="rep-label">Depth<select data-k="${depthKey}">${depths.map((n) => `<option value="${n}"${String(n) === state[depthKey] ? " selected" : ""}>${n} moves</option>`).join("")}</select></label>
    </div>`;
  }

  function renderForm() {
    const { esc } = X;
    const s = state.source;
    const showPreviewBtn = s !== "search"; // the search tab's Preview sits with the chosen opening
    panel.innerHTML = `<div class="rep-add-head"><h2 id="rep-add-title">Add a repertoire</h2>
        <button type="button" class="ghost" data-close>Close</button></div>
      <div class="rep-src" role="tablist" aria-labelledby="rep-add-title">${SOURCES.map((x) => `<button type="button" role="tab" id="rep-tab-${x.id}"
        aria-controls="rep-src-panel" aria-selected="${x.id === s}" tabindex="${x.id === s ? 0 : -1}" data-src="${x.id}">${x.label}</button>`).join("")}</div>
      <form id="rep-src-panel" role="tabpanel" aria-labelledby="rep-tab-${s}" novalidate>
        ${s === "search" ? `
          <label class="rep-label" for="rep-q">Search openings and Lichess studies</label>
          <input id="rep-q" type="search" autocomplete="off" placeholder="Caro-Kann, London System, Najdorf…" value="${esc(state.q)}" aria-describedby="rep-q-help">
          <p class="small" id="rep-q-help">Type a name, ECO code or moves to find openings. Press Enter to search public Lichess studies, or paste a Lichess study, game or opening link.</p>
          <div id="rep-opening-pick"></div>
          <section class="rep-res" aria-labelledby="rep-res-op"><h3 id="rep-res-op">Openings <span class="small">Built from master games on Lichess</span></h3><div id="rep-openings" aria-live="polite"></div></section>
          <section class="rep-res" aria-labelledby="rep-res-st"><h3 id="rep-res-st">Lichess studies <label class="small rep-order">Sort by<select id="rep-order" aria-label="Sort studies">${[
            ["popular", "Most liked"], ["relevance", "Relevance"], ["hot", "Trending"], ["newest", "Newest"], ["updated", "Recently updated"],
          ].map(([v, l]) => `<option value="${v}"${state.studyOrder === v ? " selected" : ""}>${l}</option>`).join("")}</select></label></h3><div id="rep-studies" aria-live="polite"></div></section>`
        : s === "pgn" ? `
          <label class="rep-label" for="rep-pgn">Paste a PGN, or drop .pgn files on the box</label>
          <div class="drop" id="rep-drop">
            <textarea id="rep-pgn" rows="8" spellcheck="false" placeholder="[Event &quot;My Caro-Kann&quot;]&#10;&#10;1. e4 c6 2. d4 d5 3. e5 (3. Nc3 dxe4 4. Nxe4 Bf5) 3... Bf5 {Develop the bishop before e6.} *">${esc(state.text)}</textarea>
            <div class="small">or <label class="link-btn" tabindex="0" id="rep-file-lbl">choose .pgn files<input type="file" id="rep-file" accept=".pgn,.txt,text/plain" multiple hidden></label>. Several files are joined into one repertoire.</div>
          </div>
          <p class="small">Exports from ChessBase, Chessable, Lichess or your own prep. Variations become chapters, comments become notes. A file a friend shared from Second imports here too.</p>`
        : s === "lichess" ? `
          <label class="rep-label" for="rep-url">Lichess link</label>
          <input id="rep-url" type="url" inputmode="url" autocomplete="off" placeholder="https://lichess.org/…" value="${esc(state.url)}">
          <p class="small">Paste a study, game or opening link. A study imports every chapter (private studies need a Lichess token in <a href="#/settings">Settings</a>); a game imports its opening; an opening link opens it in the Search tab.</p>`
        : `
          ${sideDepth("gameSide", "depth", [6, 8, 10, 12, 16, 20])}
          <p class="small">Builds a repertoire from the moves you actually play, and the replies you actually face.</p>`}
        ${showPreviewBtn || own.length ? `<div class="rep-foot">
          ${s === "pgn" || s === "lichess" ? sideField() : ""}
          ${destField()}
          ${showPreviewBtn ? `<button class="primary" id="rep-preview">Preview</button>` : ""}
        </div>` : ""}
        <p class="rep-err" role="alert" hidden></p>
      </form>`;
    panel.querySelector("[data-close]").onclick = close;
    const tabs = [...panel.querySelectorAll("[role=tab]")];
    tabs.forEach((t, i) => {
      t.onclick = () => { keep(); state.source = t.dataset.src; renderForm(); panel.querySelector(`#rep-tab-${state.source}`).focus(); };
      t.onkeydown = (e) => {
        const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
        if (d) { e.preventDefault(); tabs[(i + d + tabs.length) % tabs.length].click(); }
      };
    });
    const dest = panel.querySelector("#rep-dest");
    if (dest) dest.onchange = () => { keep(); state.dest = dest.value; renderForm(); panel.querySelector("#rep-dest").focus(); };
    panel.querySelectorAll("select[data-k]").forEach((sel) => (sel.onchange = () => { state[sel.dataset.k] = sel.value; }));
    const form = panel.querySelector("form");
    form.onsubmit = (e) => { e.preventDefault(); if (state.source !== "search" || state.opening) preview(); };
    if (s === "search") bindSearch();
    if (s === "pgn") {
      const text = panel.querySelector("#rep-pgn"), drop = panel.querySelector("#rep-drop");
      const read = async (files) => {
        const texts = await Promise.all([...files].map((f) => f.text()));
        text.value = [text.value.trim(), ...texts.map((t) => t.trim())].filter(Boolean).join("\n\n");
        state.text = text.value;
      };
      panel.querySelector("#rep-file").onchange = (e) => read(e.target.files);
      panel.querySelector("#rep-file-lbl").onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); panel.querySelector("#rep-file").click(); } };
      drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("over"); };
      drop.ondragleave = () => drop.classList.remove("over");
      drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove("over"); read(e.dataTransfer.files); };
    }
  }

  // ---------------------------------------------------------------- search: openings (instant) and Lichess studies
  let opTimer, stTimer, opSeq = 0, stSeq = 0;
  function bindSearch() {
    const q = panel.querySelector("#rep-q");
    q.oninput = () => {
      state.q = q.value;
      const u = parseLichessUrl(state.q);
      clearTimeout(opTimer); clearTimeout(stTimer);
      state.urlAction = null;
      state.openingHighlight = null;
      state.openingHighlightIndex = -1;
      if (u) {
        state.openings = [];
        state.studies = [];
        state.studyErr = "";
        state.studyNext = null;
        state.studyQ = "";
        state.studyBusy = false;
        if (u.type === "opening") {
          state.q = u.name;
          q.value = u.name;
          state.openingHighlight = u.moves;
          searchOpenings();
          renderStudies();
        } else {
          state.urlAction = u;
          renderOpenings();
          renderStudies();
        }
        return;
      }
      opTimer = setTimeout(searchOpenings, 150);
      stTimer = setTimeout(() => searchStudies(1), 600);
      renderOpeningPick();
      renderOpenings();
      renderStudies();
    };
    q.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        clearTimeout(stTimer);
        const u = state.urlAction;
        if (u && (u.type === "study" || u.type === "game")) {
          panel.querySelector("[data-import-url]")?.click();
        } else {
          searchStudies(1);
        }
      }
    };
    const order = panel.querySelector("#rep-order");
    if (order) order.onchange = () => { state.studyOrder = order.value; searchStudies(1); };
    renderOpeningPick();
    renderOpenings();
    renderStudies();
    if (state.q && !state.openings.length) searchOpenings();
  }

  async function searchOpenings() {
    const seq = ++opSeq, q = state.q.trim();
    if (!q) { state.openings = []; renderOpenings(); return; }
    try {
      const list = await X.api(`/api/repertoires/openings?${new URLSearchParams({ q })}`);
      if (seq !== opSeq) return;
      state.openings = list;
      state.openingsAll = false;
      state.openingsErr = "";
      // a pasted opening link names a specific line: prefer (and highlight) the opening whose moves match it.
      const hl = state.openingHighlight || [];
      let hit = -1;
      if (hl.length) {
        list.forEach((o, i) => {
          if (o.moves.length <= hl.length && o.moves.every((m, j) => hl[j] === m)) {
            if (hit === -1 || o.moves.length > list[hit].moves.length) hit = i;
          }
        });
        if (hit > 0) { const [x] = list.splice(hit, 1); list.unshift(x); state.openings = list; hit = 0; }
      }
      state.openingHighlightIndex = hit;
    } catch (e) { if (seq === opSeq) { state.openings = []; state.openingsErr = e.message; } }
    renderOpenings();
  }

  async function searchStudies(page) {
    const q = state.q.trim();
    if (!q) { state.studies = []; state.studyErr = ""; state.studyNext = null; state.studyQ = ""; state.studyOrderQ = ""; renderStudies(); return; }
    if (page === 1 && q === state.studyQ && state.studyOrder === state.studyOrderQ && !state.studyErr) return; // already showing these
    const seq = ++stSeq;
    state.studyBusy = true;
    state.studyErr = "";
    renderStudies();
    try {
      const r = await X.api(`/api/repertoires/search/lichess?${new URLSearchParams({ q, page, order: state.studyOrder })}`);
      if (seq !== stSeq) return;
      state.studies = page === 1 ? r.results : [...state.studies, ...r.results];
      state.studyPage = r.page;
      state.studyNext = r.next_page;
      state.studyQ = q;
      state.studyOrderQ = state.studyOrder;
    } catch (e) {
      if (seq !== stSeq) return;
      state.studyErr = e.message;
      if (page === 1) state.studies = [];
    }
    state.studyBusy = false;
    renderStudies();
  }

  function renderOpenings() {
    const box = panel.querySelector("#rep-openings");
    if (!box) return;
    const { esc } = X;
    const list = state.openingsAll ? state.openings : state.openings.slice(0, OPENINGS_SHOWN);
    box.innerHTML = !state.q.trim() ? ""
      : state.openingsErr ? `<p class="small c-blunder">${esc(state.openingsErr)}</p>`
      : !state.openings.length ? `<p class="small">No opening by that name.</p>`
      : `<ul class="rep-openings">${list.map((o, i) => `<li><button type="button" class="rep-op${state.opening && state.opening.pgn === o.pgn ? " on" : ""}${state.openingHighlightIndex === i ? " hl" : ""}" data-op="${i}"
          aria-pressed="${!!(state.opening && state.opening.pgn === o.pgn)}"><span class="rep-eco">${esc(o.eco)}</span><b>${esc(o.name)}</b><span class="rep-op-moves">${movesText(o.moves, o.side_hint, true)}</span></button></li>`).join("")}</ul>
        ${state.openings.length > OPENINGS_SHOWN && !state.openingsAll ? `<button type="button" class="ghost" data-op-more>Show all ${state.openings.length}</button>` : ""}`;
    box.querySelectorAll("[data-op]").forEach((b) => (b.onclick = () => {
      const o = state.openings[+b.dataset.op];
      state.opening = o;
      state.openingSide = o.side_hint === "b" ? "b" : "w";
      keep();
      renderForm();
      panel.querySelector("#rep-opening-pick select, #rep-preview")?.focus();
    }));
    const more = box.querySelector("[data-op-more]");
    if (more) more.onclick = () => { state.openingsAll = true; renderOpenings(); };
  }

  function renderOpeningPick() {
    const box = panel.querySelector("#rep-opening-pick");
    if (!box) return;
    const o = state.opening;
    if (!o) { box.innerHTML = ""; return; }
    box.innerHTML = `<div class="rep-pick"><div class="rep-pick-head"><div><span class="rep-eco">${X.esc(o.eco)}</span> <b>${X.esc(o.name)}</b>
        <div class="rep-op-moves">${movesText(o.moves, o.side_hint, true)}</div></div>
        <button type="button" class="ghost" data-unpick>Change</button></div>
      ${sideDepth("openingSide", "openingDepth", [5, 7, 9, 12])}
      <div class="rep-pick-foot"><p class="small">Lines are built from the moves masters play most often from here, ending on your move.</p>
        <button class="primary" id="rep-preview">Preview</button></div></div>`;
    box.querySelectorAll("select[data-k]").forEach((sel) => (sel.onchange = () => { state[sel.dataset.k] = sel.value; }));
    box.querySelector("[data-unpick]").onclick = () => { state.opening = null; renderForm(); panel.querySelector("#rep-q").focus(); };
  }

  function renderStudies() {
    const box = panel.querySelector("#rep-studies");
    if (!box) return;
    const { esc } = X;
    if (state.urlAction) {
      const u = state.urlAction;
      if (u.type === "url") {
        box.innerHTML = `<div class="rep-quiet"><p>Only lichess.org study, opening and game links can be imported.</p></div>`;
        return;
      }
      const title = u.type === "study" ? "Lichess study link" : "Import this game's opening";
      box.innerHTML = `<ul class="rep-studies"><li class="rep-study">
          <div class="rep-study-main"><b>${esc(title)}</b><div class="small">${esc(u.url)}</div></div>
          <div class="rep-study-act"><a href="${esc(u.url)}" target="_blank" rel="noopener">Open on Lichess ↗</a>
            <button type="button" data-import-url>Import</button></div></li></ul>`;
      box.querySelector("[data-import-url]").onclick = () => {
        const direct = u.type === "study" ? { source: "lichess", url: u.url, side: "auto" }
          : { source: "lichess_game", url: u.url, side: "auto" };
        preview(null, direct, box.querySelector("[data-import-url]"));
      };
      return;
    }
    if (state.studyErr) {
      box.innerHTML = `<div class="rep-quiet"><p>${esc(state.studyErr)}</p><button type="button" data-to-url>Use a study link</button></div>`;
      box.querySelector("[data-to-url]").onclick = () => { keep(); state.source = "lichess"; renderForm(); panel.querySelector("#rep-url").focus(); };
      return;
    }
    if (!state.studies.length) {
      box.innerHTML = state.studyBusy ? `<p class="small"><span class="spin" aria-hidden="true"></span>Searching Lichess…</p>`
        : state.studyQ ? `<p class="small">No public studies match “${esc(state.studyQ)}”.</p>`
        : "";
      return;
    }
    box.innerHTML = `<ul class="rep-studies">${state.studies.map((st, i) => `<li class="rep-study">
        <div class="rep-study-main"><b>${esc(st.name)}</b>
          <div class="small">by ${esc(st.owner || "someone")} · <span aria-label="${st.likes} likes">♥ ${st.likes ?? 0}</span>${st.chapters != null ? ` · ${plural(st.chapters, "chapter")}` : ""}</div>
          ${st.topics?.length ? `<div class="rep-topics">${st.topics.slice(0, 6).map((t) => `<span class="tag">${esc(t)}</span>`).join("")}</div>` : ""}</div>
        <div class="rep-study-act"><a href="${esc(st.url)}" target="_blank" rel="noopener">Open on Lichess ↗</a>
          <button type="button" data-import="${i}">Import</button></div></li>`).join("")}</ul>
      ${state.studyNext ? `<button type="button" data-more${state.studyBusy ? " disabled" : ""}>${state.studyBusy ? `<span class="spin" aria-hidden="true"></span>Loading…` : "More studies"}</button>` : ""}`;
    box.querySelectorAll("[data-import]").forEach((b) => (b.onclick = () => {
      const st = state.studies[+b.dataset.import];
      preview(null, { source: "lichess", url: st.url, side: "auto" }, b);
    }));
    const more = box.querySelector("[data-more]");
    if (more) more.onclick = () => searchStudies(state.studyNext);
  }

  // Remember what was typed, so switching tabs or going back never loses it.
  function keep() {
    const v = (sel) => panel.querySelector(sel)?.value;
    state.text = v("#rep-pgn") ?? state.text;
    state.url = v("#rep-url") ?? state.url;
    state.q = v("#rep-q") ?? state.q;
    state.side = panel.querySelector("input[name=rep-side]:checked")?.value ?? state.side;
  }

  function showError(msg) {
    const err = panel.querySelector(".rep-err");
    if (!err) { if (msg) X.toast(msg); return; }
    err.textContent = msg;
    err.hidden = !msg;
  }

  // sideOverride: re-read the same source as the other side. direct: a request built elsewhere (a study's Import button).
  async function preview(sideOverride, direct, button) {
    if (state.busy) return;
    let body;
    if (sideOverride) body = { ...state.request, side: sideOverride };
    else if (direct) body = { ...direct };
    else {
      keep();
      const s = state.source;
      body = { source: s };
      if (s === "pgn") {
        if (!state.text.trim()) { showError("Paste a PGN or choose a .pgn file first."); panel.querySelector("#rep-pgn")?.focus(); return; }
        body.text = state.text;
        body.side = state.side;
      } else if (s === "lichess") {
        const u = parseLichessUrl(state.url);
        if (!u || u.type === "url") {
          showError("Only lichess.org study, opening and game links can be imported.");
          panel.querySelector("#rep-url")?.focus(); return;
        }
        if (u.type === "opening") {
          state.urlAction = null;
          state.openingHighlight = u.moves;
          state.openingHighlightIndex = -1;
          state.openings = [];
          state.openingsAll = false;
          state.q = u.name;
          state.source = "search";
          renderForm();
          return;
        }
        if (u.type === "game") { body = { source: "lichess_game", url: u.url, side: "auto" }; }
        else { body.url = u.url; body.side = state.side; }
      } else if (s === "search") {
        body = { source: "opening", eco_pgn: state.opening.pgn, name: state.opening.name, side: state.openingSide, max_plies: Number(state.openingDepth) * 2 };
      } else {
        body.side = state.gameSide;
        body.max_plies = Number(state.depth) * 2;
      }
    }
    const t = target();
    if (t) { body.merge_into = Number(t.rep_id); body.side = t.side; } else delete body.merge_into;
    const btn = button || panel.querySelector("#rep-preview, [data-reside]");
    const label = btn?.innerHTML;
    state.busy = true;
    showError("");
    if (btn) {
      btn.disabled = true;
      const msg = body.source === "opening" ? "Asking Lichess for master games… this can take up to a minute" : "Reading…";
      btn.innerHTML = `<span class="spin" aria-hidden="true"></span>${msg}`;
    }
    panel.setAttribute("aria-busy", "true");
    try {
      const before = sideOverride && state.preview;
      state.preview = await X.post("/api/repertoires/preview", body);
      if (before) Object.assign(state.preview, { title: before.title, summary: before.summary });
      state.request = body;
      state.styles = new Set((state.preview.tags || []).filter((tg) => X.styleTags.includes(tg)));
      if (panel.isConnected) { renderPreview(); panel.querySelector("#rep-title, #rep-save")?.focus(); }
    } catch (e) {
      if (btn?.isConnected) { btn.disabled = false; btn.innerHTML = label; }
      showError(e.message);
    } finally {
      state.busy = false;
      panel.removeAttribute("aria-busy");
    }
  }

  // ---------------------------------------------------------------- step 2: check, edit and save (or add to one you have)
  function renderPreview() {
    const { esc } = X;
    const p = state.preview;
    const side = p.side;
    const other = side === "w" ? "b" : "w";
    const st = p.stats || {};
    const merge = target();
    const moveTags = (p.tags || []).filter((t) => !X.styleTags.includes(t));
    const count = (k) => p.chapters.filter((c) => c.status === k).length;
    const adding = merge ? count("new") + count("extends") : p.chapters.length;
    const diagramOnly = merge && p.chapters.some(c => c.status === "duplicate" && c.annotations?.length);
    const statsLine = merge
      ? [count("new") && `${count("new")} new`, count("extends") && `${count("extends")} extend yours`, count("duplicate") && `${count("duplicate")} you already have`].filter(Boolean).join(" · ")
      : `${plural(st.chapters ?? p.chapters.length, "chapter")} · ${plural(st.user_moves ?? 0, "of your moves", "of your moves")}`;
    panel.innerHTML = `<div class="rep-add-head"><h2 id="rep-add-title">${merge ? `Add to “${esc(merge.title)}”` : "Check your repertoire"}</h2>
        <button type="button" class="ghost" data-close>Close</button></div>
      <form class="rep-preview" novalidate>
        ${merge ? `<p class="small rep-merge-note">From “${esc(p.title)}”. New lines are added as chapters, a line that continues one of yours replaces it, and lines you already have keep their moves and gain missing author diagrams.</p>` : `
        <label class="rep-label" for="rep-title">Title</label>
        <input id="rep-title" maxlength="200" required value="${esc(p.title)}">`}
        <div class="rep-meta">
          <span class="rep-side-badge"><img class="fig" src="/static/pieces/${side}K.svg" alt=""> You play ${SIDE_NAME[side]}</span>
          ${p.side_guessed && !merge ? `<span class="rep-guess">Guessed from the moves. Check it.</span>` : ""}
          ${merge || ["games", "opening"].includes(state.request.source) ? "" : `<button type="button" class="ghost" data-reside="${other}">I play ${SIDE_NAME[other]} instead</button>`}
        </div>
        <p class="rep-stats">${statsLine || "Nothing to add"}${st.conflicts ? ` · <button type="button" class="ghost rep-jump" data-jump>${plural(st.conflicts, "conflict")}</button>` : ""}</p>
        ${p.warnings?.length ? `<ul class="rep-warn">${p.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}
        ${merge ? "" : `<label class="rep-label" for="rep-summary">Summary <span class="small">(optional)</span></label>
        <textarea id="rep-summary" rows="2" maxlength="2000" placeholder="What this repertoire is for, in a sentence or two.">${esc(p.summary || "")}</textarea>`}
        <ol class="rep-chapters" aria-label="Chapters">${p.chapters.map((c) => {
          const notes = Object.keys(c.notes || {}).length;
          return `<li class="${c.status === "duplicate" ? "dup" : ""}"><b>${esc(c.title)}</b>
            <span class="rep-ch-meta">${c.status ? `<span class="rep-status ${c.status}">${STATUS[c.status] || esc(c.status)}</span>` : ""}${notes ? `<span class="small">${plural(notes, "note")}</span>` : ""}</span>
            <div class="rep-moves">${movesText(c.moves, side)}</div></li>`;
        }).join("")}</ol>
        ${p.conflicts?.length ? `<section class="rep-conflicts" id="rep-conflicts"><h3>More than one move</h3>
          <p class="small">In these positions you have more than one move. That's fine for variety, but you'll be quizzed on all of them.</p>
          <ul>${p.conflicts.map((c) => `<li>${conflictText(c, p.chapters, merge)}</li>`).join("")}</ul></section>` : ""}
        ${merge ? "" : `<div class="rep-tags"><span class="rep-label">Style <span class="small">(optional, helps you filter)</span></span>
          <div class="otags">${moveTags.map((t) => `<span class="otag mv rep-fixed">${X.tagLabel(t)}</span>`).join("")}
          ${X.styleTags.map((t) => `<button type="button" class="otag st${state.styles.has(t) ? " on" : ""}" data-style="${esc(t)}" aria-pressed="${state.styles.has(t)}">${esc(t)}</button>`).join("")}</div></div>`}
        <label class="rep-check"><input type="checkbox" id="rep-train" checked> Add ${merge ? "the new chapters" : "all chapters"} to daily training</label>
        <div class="rep-foot">
          <button type="button" data-back>Back</button>
          <button class="primary" id="rep-save"${adding || diagramOnly ? "" : " disabled"}>${merge ? (adding ? `Add ${plural(adding, "chapter")}` : diagramOnly ? "Add missing diagrams" : "Nothing new to add") : "Save repertoire"}</button>
        </div>
        <p class="rep-err" role="alert" hidden></p>
      </form>`;
    panel.querySelector("[data-close]").onclick = close;
    panel.querySelector("[data-back]").onclick = () => { state.preview = null; renderForm(); panel.querySelector("#rep-preview, #rep-q")?.focus(); };
    const jump = panel.querySelector("[data-jump]");
    if (jump) jump.onclick = () => panel.querySelector("#rep-conflicts")?.scrollIntoView({ block: "center", behavior: reduced() ? "auto" : "smooth" });
    const re = panel.querySelector("[data-reside]");
    if (re) re.onclick = () => { keepPreview(); preview(re.dataset.reside); };
    panel.querySelectorAll("[data-style]").forEach((b) => (b.onclick = () => {
      const t = b.dataset.style;
      if (state.styles.has(t)) state.styles.delete(t); else state.styles.add(t);
      b.classList.toggle("on", state.styles.has(t));
      b.setAttribute("aria-pressed", state.styles.has(t));
    }));
    panel.querySelector("form").onsubmit = (e) => { e.preventDefault(); save(); };
  }

  function keepPreview() {
    if (!state.preview) return;
    state.preview.title = panel.querySelector("#rep-title")?.value ?? state.preview.title;
    state.preview.summary = panel.querySelector("#rep-summary")?.value ?? state.preview.summary;
  }

  async function save() {
    keepPreview();
    const p = state.preview, req = state.request, merge = target();
    const chapters = p.chapters.filter((c) => c.status !== "duplicate" || c.annotations?.length)
      .map(({ title, moves, notes, annotations }) => ({ title, moves, notes: notes || {}, annotations: annotations || [] }));
    const train = panel.querySelector("#rep-train").checked;
    const title = (p.title || "").trim();
    if (!merge && !title) { showError("Give the repertoire a title."); panel.querySelector("#rep-title").focus(); return; }
    const btn = panel.querySelector("#rep-save");
    const label = btn.textContent;
    btn.disabled = true;
    btn.innerHTML = `<span class="spin" aria-hidden="true"></span>${merge ? "Adding…" : "Saving…"}`;
    showError("");
    try {
      if (merge) {
        const r = await X.post(`/api/repertoires/${merge.rep_id}/merge`, { chapters, add_to_training: train });
        X.toast([r.added && `Added ${plural(r.added, "new chapter")}`, r.extended && `extended ${r.extended}`, r.skipped && `kept ${r.skipped} existing lines`, r.diagrams_added && `added ${plural(r.diagrams_added, "diagram")}`, r.diagram_conflicts && `kept your ${plural(r.diagram_conflicts, "conflicting diagram")}`]
          .filter(Boolean).join(", ").replace(/^./, (c) => c.toUpperCase()) + ".", 5000);
        location.hash = `#/lesson/${merge.id}`;
        return;
      }
      const moveTags = (p.tags || []).filter((t) => !X.styleTags.includes(t));
      const r = await X.post("/api/repertoires", {
        title, side: p.side, summary: p.summary || "", ideas: p.ideas || [], tags: [...moveTags, ...X.styleTags.filter((t) => state.styles.has(t))],
        chapters, source: req.source,
        source_ref: req.source === "lichess" ? req.url : req.source === "lichess_game" ? req.url : req.source === "games" ? `${req.side} ${req.max_plies}` : req.source === "opening" ? req.eco_pgn : "",
        add_to_training: train,
      });
      X.toast(`Saved “${title}”.`);
      location.hash = `#/lesson/${r.lesson_id}`;
    } catch (e) {
      btn.disabled = false;
      btn.textContent = label;
      showError(e.message);
    }
  }

  bindCards(root);
}

// "1.e4 e5 2.Nf3 …": your moves in ink, theirs muted. plain: no emphasis (an opening's name moves).
function movesText(moves, side, plain = false) {
  const mineParity = side === "b" ? 1 : 0;
  return moves.map((m, i) => {
    const num = i % 2 === 0 ? `<span class="no">${i / 2 + 1}.</span>` : i === 0 ? `<span class="no">1…</span>` : "";
    return `${num}<span class="${plain ? "" : i % 2 === mineParity ? "mine" : "theirs"}">${X.san(m)}</span>`;
  }).join(" ");
}

function conflictText(c, chapters, merge) {
  const f = (c.fen || "").split(" ");
  const n = f[5] || "";
  const no = n ? `${n}${f[1] === "b" ? "…" : "."}` : "";
  const moves = c.moves.map((m) => `<b>${no}${X.san(m)}</b>`);
  const where = (c.chapters || []).map((i) => chapters[i] ? X.esc(chapters[i].title) : `chapter ${i + 1}`);
  if (merge && c.existing?.length) where.push(`your “${X.esc(merge.title)}”`);
  return `${moves.length > 1 ? `${moves.slice(0, -1).join(", ")} or ${moves.at(-1)}` : moves.join("")}
    ${where.length ? `<span class="small">in ${where.join(", ")}</span>` : ""}`;
}

// ---------------------------------------------------------------- your repertoire cards: rename, share, delete
function bindCards(root) {
  root.querySelectorAll(".rep-own-actions").forEach((bar) => {
    const id = bar.dataset.rep;
    const card = bar.closest(".lesson-card");
    const titleEl = card.querySelector(".lesson-title");
    bar.querySelector("[data-act=rename]").onclick = () => rename(id, card, titleEl);
    bar.querySelector("[data-act=share]").onclick = (e) => toggleShare(e.currentTarget, `/api/repertoires/${id}/pgn`, X.toast);
    const del = bar.querySelector("[data-act=delete]");
    del.onclick = () => confirmDelete(id, bar, del);
  });
}

function rename(id, card, titleEl) {
  if (card.querySelector(".rep-rename")) return;
  const old = titleEl.textContent;
  const form = document.createElement("form");
  form.className = "rep-rename row";
  form.innerHTML = `<label class="sr-only" for="rep-rn-${id}">New title</label><input id="rep-rn-${id}" maxlength="200" value="${X.esc(old)}">
    <button class="primary">Save</button><button type="button" class="ghost" data-cancel>Cancel</button>`;
  const head = titleEl.closest(".lesson-head");
  head.hidden = true;
  head.after(form);
  const input = form.querySelector("input");
  input.focus();
  input.select();
  const done = () => { form.remove(); head.hidden = false; card.querySelector("[data-act=rename]").focus(); };
  form.querySelector("[data-cancel]").onclick = done;
  form.onkeydown = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(); } };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const title = input.value.trim();
    if (!title || title === old) { done(); return; }
    form.querySelector("button.primary").disabled = true;
    try {
      await X.api(`/api/repertoires/${id}`, { method: "PATCH", body: { title } });
      titleEl.textContent = title;
      done();
      X.toast("Renamed.");
    } catch (err) { form.querySelector("button.primary").disabled = false; X.toast(err.message); }
  };
}

// Two steps, no browser dialog: "Delete" becomes "Delete for good" plus "Keep it" for a few seconds.
function confirmDelete(id, bar, del) {
  if (bar.classList.contains("confirming")) return;
  bar.classList.add("confirming");
  const label = del.textContent;
  del.textContent = "Delete for good";
  del.classList.replace("ghost", "danger");
  const keep = document.createElement("button");
  keep.type = "button";
  keep.className = "ghost";
  keep.textContent = "Keep it";
  del.after(keep);
  const note = document.createElement("span");
  note.className = "small";
  note.textContent = "Removes the lesson and the training lines added from it.";
  keep.after(note);
  const reset = () => {
    clearTimeout(timer);
    bar.classList.remove("confirming");
    del.textContent = label;
    del.classList.replace("danger", "ghost");
    keep.remove(); note.remove();
    del.onclick = () => confirmDelete(id, bar, del);
  };
  const timer = setTimeout(reset, 6000);
  keep.onclick = () => { reset(); del.focus(); };
  del.onclick = async () => {
    clearTimeout(timer);
    del.disabled = true;
    try {
      await X.api(`/api/repertoires/${id}`, { method: "DELETE" });
      X.toast("Repertoire deleted.");
      X.reload();
    } catch (err) { X.toast(err.message); reset(); del.disabled = false; }
  };
  keep.focus();
}

// ---------------------------------------------------------------- Share: download the PGN or copy it
// btn sits in a .share-wrap; the menu opens under it. url is the PGN endpoint (…/pgn).
export function toggleShare(btn, url, toast = X?.toast) {
  const wrap = btn.closest(".share-wrap") || btn.parentElement;
  const existing = wrap.querySelector(".share-pop");
  if (existing) { existing._close(); return; }
  const pop = document.createElement("div");
  pop.className = "share-pop";
  pop.setAttribute("role", "group");
  pop.setAttribute("aria-label", "Share");
  pop.innerHTML = `<a class="share-item" href="${url}?download=1" download>Download .pgn</a>
    <button type="button" class="share-item" data-copy>Copy PGN to clipboard</button>
    <p class="small">Send the file to a friend. They import it with Add repertoire → PGN, as a new repertoire or into one of theirs.</p>`;
  wrap.appendChild(pop);
  btn.setAttribute("aria-expanded", "true");
  const close = (focus = true) => {
    pop.remove();
    btn.setAttribute("aria-expanded", "false");
    document.removeEventListener("pointerdown", outside, true);
    document.removeEventListener("keydown", onEsc, true);
    if (focus) btn.focus();
  };
  pop._close = close;
  const outside = (e) => { if (!wrap.contains(e.target)) close(false); };
  document.addEventListener("pointerdown", outside, true);
  // Escape closes the menu first (capture phase, so the Add panel's own Escape doesn't fire too).
  const onEsc = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(wrap.contains(document.activeElement) || document.activeElement === document.body); } };
  document.addEventListener("keydown", onEsc, true);
  pop.querySelector("a").onclick = () => setTimeout(() => close(), 0);
  const copy = pop.querySelector("[data-copy]");
  copy.onclick = async () => {
    if (copy.dataset.busy) return;
    copy.dataset.busy = "1";
    try {
      const r = await fetch(url);
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `Couldn't read the PGN (${r.status})`);
      await copyText(await r.text());
      copy.textContent = "Copied";
      copy.classList.add("done");
      setTimeout(() => { if (copy.isConnected) { copy.textContent = "Copy PGN to clipboard"; copy.classList.remove("done"); delete copy.dataset.busy; } }, 2000);
    } catch (e) {
      delete copy.dataset.busy;
      (toast || console.error)(e.message);
    }
  };
  pop.querySelector(".share-item").focus();
}

// The clipboard API needs a secure context; a self-hosted server on the LAN over http falls back to execCommand.
async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return; }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.cssText = "position:fixed;opacity:0;top:0;left:0";
  document.body.appendChild(ta);
  ta.select();
  const ok = document.execCommand("copy");
  ta.remove();
  if (!ok) throw new Error("Your browser blocked copying. Use Download .pgn instead.");
}
