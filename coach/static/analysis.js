// Analysis board: paste a PGN/FEN or open a game, explore lines with Stockfish, save, and turn lines into exercises.
// The move tree lives in memory as {id, uci, san, fen, comment, children, parent, ply}; FENs come from /api/move,
// resolved lazily (one request at a time along a path) and cached on the node.

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const HINT_DEPTH = 16;
const PV_SHOWN = 8;

function linkCss() {
  if (document.querySelector('link[href="/static/analysis.css"]')) return;
  const l = document.createElement("link");
  l.rel = "stylesheet";
  l.href = "/static/analysis.css";
  document.head.appendChild(l);
}

const date = (t) => (t ? new Date(t * 1000).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }) : "");

// The engine reports scores from the side to move; show them from White's side, as chess books do.
function whiteScore(text, turn) {
  const m = /^(gets mated|mate) in (\d+)/.exec(text || "");
  if (m) {
    const good = (m[1] === "mate") === (turn === "w");
    return good ? `#${m[2]}` : `#−${m[2]}`;
  }
  let v = parseFloat(text);
  if (Number.isNaN(v)) return text || "";
  if (turn === "b") v = -v;
  return v > 0 ? `+${v.toFixed(2)}` : v < 0 ? `−${Math.abs(v).toFixed(2)}` : "0.00";
}

const CLASS_SYM = { inaccuracy: "?!", mistake: "?", blunder: "??" };
const SUB = "Paste a game or a position, explore it with Stockfish, then train the lines you want to remember.";

export async function analysisView(root, parts, params, ctx) {
  const { api, post, esc, san, toast, pct, Board, BEST, YOURS, BAD } = ctx;
  linkCss();

  let alive = true;
  let gen = 0; // bumps on every load, so stale background work stops
  let nextId = 1;
  const byId = new Map();
  const hintCache = new Map(); // fen -> hint
  let A = null; // {id, name, root_fen, side, game_id, lines}
  let tree = null; // root node
  let cur = null;
  let dirty = false;
  let navSeq = 0;
  let engineOn = localStorage.getItem("an-engine") !== "off";
  let hintTimer = null, hintBusy = false;

  root.innerHTML = `
    <div class="an-head"><h1>Analysis board</h1><p class="sub" id="an-sub">${SUB}</p></div>
    <div class="boardpage an-page">
      <div class="an-boardcol">
        <div class="an-evalrow"><div class="evalbar" id="an-evalbar" role="meter" aria-label="White's winning chances, by Stockfish" aria-valuemin="0" aria-valuemax="100" aria-valuenow="50" aria-valuetext="Even"><i id="an-eval" style="width:50%"></i></div>
          <span class="small an-evalval" id="an-evalval" aria-hidden="true"></span></div>
        <div id="an-board"></div>
        <div class="row an-nav">
          <button id="an-first" aria-label="Start (Home)" title="Start (Home)">«</button>
          <button id="an-prev" aria-label="Back (←)" title="Back (←)">‹</button>
          <button id="an-next" aria-label="Forward (→)" title="Forward (→)">›</button>
          <button id="an-last" aria-label="End of line (End)" title="End of line (End)">»</button>
          <button id="an-flip" title="Flip board (F)">Flip</button>
        </div>
      </div>
      <div class="an-side">
        <details class="an-load" id="an-load">
          <summary>Paste a PGN or FEN</summary>
          <div class="drop"><textarea id="an-text" rows="5" spellcheck="false" aria-label="PGN or FEN" placeholder="1. e4 e5 2. Nf3 (2. f4 exf4) Nc6 …  or a FEN"></textarea></div>
          <div class="row an-gap"><button class="primary" id="an-loadbtn">Load</button><button class="ghost" id="an-new">Empty board</button><span class="small" id="an-loadmsg" role="status"></span></div>
        </details>
        <section class="card">
          <div class="row an-between"><h2>Moves</h2><span class="small" id="an-where"></span></div>
          <div class="an-moves" id="an-moves"></div>
          <div class="row an-gap an-tools">
            <input id="an-comment" placeholder="Comment on this move" aria-label="Comment on this move">
            <button id="an-main">Make main line</button>
            <button id="an-del">Delete from here</button>
            <button id="an-why" title="Ask the teacher about the move just played, checked with Stockfish">Why? Ask the teacher</button>
          </div>
        </section>
        <section class="card">
          <div class="row an-between"><h2>Engine</h2>
            <label class="small an-toggle"><input type="checkbox" id="an-engine"> Stockfish, depth ${HINT_DEPTH}</label></div>
          <div id="an-engbody"></div>
        </section>
        <section class="card">
          <h2>Save and train</h2>
          <div class="row an-gap"><input id="an-name" placeholder="Analysis name" aria-label="Analysis name" class="an-grow"><button id="an-save" title="Save the whole analysis (every line). It's listed under Study › Saved.">★ Save analysis</button></div>
          <div class="small" id="an-savemsg"></div>
          <div class="an-train">
            <h3>Train this line</h3>
            <p class="small an-tight" id="an-linepreview"></p>
            <div class="row an-gap">
              <input id="an-lname" placeholder="Line name" aria-label="Line name" class="an-grow">
              <select id="an-lside" aria-label="Side to train"><option value="w">as White</option><option value="b">as Black</option></select>
              <button id="an-train">Create</button>
            </div>
            <div id="an-trainmsg"></div>
            <div id="an-lines"></div>
          </div>
        </section>
      </div>
    </div>
    <section class="card an-saved" id="an-saved"></section>`;

  const $ = (id) => root.querySelector(`#${id}`);
  const board = new Board($("an-board"), { orientation: "w", onMove: (uci) => playMove(uci) });
  if (ctx.setTeacher) {
    ctx.setTeacher(() => (cur && cur.fen ? {
      context: {
        fen: cur.fen,
        start_fen: A.root_fen === ctx.START ? null : A.root_fen,
        moves: pathTo(cur).map((n) => n.uci),
        played: A.game_id && isMain(cur) && cur.children[0] ? cur.children[0].uci : null,
        kind: "analysis",
        title: A.game_id ? "Analysis board, on one of the player's games (the main line is the game)" : "Analysis board",
        user_color: A.side,
      },
      label: cur === tree ? "Start position" : `After ${moveLabel(cur)}`,
      showMove: (uci) => board.setArrows([{ uci, color: YOURS }]),
    } : null));
  }
  $("an-engine").checked = engineOn;

  // "Why?": the teacher explains the move that led here (the panel follows the board, so it sees this position).
  function whyQuestion(n) {
    const label = moveLabel(n);
    const mover = (n.fen || "").split(" ")[1] === "w" ? "b" : "w";
    const mine = A.game_id ? mover === A.side : true;
    const m = /^(inaccuracy|mistake|blunder)\b:?\s*(.*)$/.exec(n.comment || "");
    if (m) {
      const art = m[1] === "inaccuracy" ? "an" : "a";
      return mine
        ? `Why is my ${label} ${art} ${m[1]}?${m[2] ? ` The app labelled it "${m[2]}".` : ""} Show me concretely what went wrong, what I should have played instead, and what to remember.`
        : `My opponent's ${label} was ${art} ${m[1]}. Why, and how could I have punished it?`;
    }
    return `Explain ${label}: is it a good move, what's the idea behind it, and was there something better?`;
  }
  $("an-why").onclick = () => { if (cur !== tree && ctx.openTeacher) ctx.openTeacher({ question: whyQuestion(cur) }); };

  // ------------------------------------------------------------------ tree
  function mkNode(parent, d) {
    const n = { id: nextId++, uci: d.uci, san: d.san || null, comment: d.comment || "", children: [], parent, ply: parent.ply + 1, fen: d.fen || null, pos: d.pos || null };
    byId.set(n.id, n);
    for (const c of d.children || []) n.children.push(mkNode(n, c));
    return n;
  }

  function strip(n) {
    return n.children.map((c) => ({ uci: c.uci, san: c.san, comment: c.comment || "", children: strip(c) }));
  }

  const posOf = (r) => ({ legal: r.legal, turn: r.turn, check: r.check, over: r.over, result: r.result });

  // Resolve a node's FEN (and its parent's first). Deduplicated, so concurrent callers share one request.
  function ensureFen(n) {
    if (n.fen && n.pos) return Promise.resolve(n);
    if (n._p) return n._p;
    n._p = (async () => {
      try {
        if (!n.parent) {
          const r = await post("/api/position", { fen: n.fen || A.root_fen });
          n.fen = r.fen;
          n.pos = posOf(r);
          return n;
        }
        await ensureFen(n.parent);
        const r = await post("/api/move", { fen: n.parent.fen, uci: n.uci });
        n.fen = r.fen;
        n.san = n.san || r.san;
        n.pos = posOf(r);
        return n;
      } finally {
        n._p = null;
      }
    })();
    return n._p;
  }

  // Walk the main line once in the background, one request at a time, so jumping around is instant.
  async function warmMainLine(g) {
    let n = tree;
    while (n && alive && g === gen) {
      try { await ensureFen(n); } catch { return; }
      n = n.children[0];
    }
  }

  const pathTo = (n) => { const out = []; for (let x = n; x && x.parent; x = x.parent) out.unshift(x); return out; };
  const lineEnd = (n) => { let x = n; while (x.children.length) x = x.children[0]; return x; };
  const isMain = (n) => pathTo(n).every((x) => x.parent.children[0] === x);
  const moveLabel = (n) => {
    const p = n.ply - 1, no = Math.floor(p / 2) + 1;
    return `${no}${p % 2 === 0 ? "." : "…"}${n.san || n.uci}`;
  };

  // ------------------------------------------------------------------ loading
  async function load(data, { id = null, lines = [], startAt = null } = {}) {
    gen++;
    byId.clear();
    A = { id, name: data.name || "Analysis", root_fen: data.root_fen || START, side: data.side === "b" ? "b" : "w", game_id: data.game_id || null, lines };
    const f = A.root_fen.split(" ");
    tree = { id: 0, uci: null, san: null, comment: "", children: [], parent: null, ply: (Math.max(1, +f[5] || 1) - 1) * 2 + (f[1] === "b" ? 1 : 0), fen: null, pos: null };
    byId.set(0, tree);
    for (const c of data.tree || []) tree.children.push(mkNode(tree, c));
    dirty = false;
    $("an-name").value = A.name;
    $("an-lside").value = A.side;
    board.setOrientation(A.side);
    const h = data.headers || {};
    const bits = [];
    if (h.White || h.Black) bits.push(`${esc(h.White || "?")} – ${esc(h.Black || "?")}${h.Result && h.Result !== "*" ? ` (${esc(h.Result)})` : ""}`);
    if (h.Opening) bits.push(esc(h.Opening));
    if (A.game_id) bits.push(`<a href="#/game/${encodeURIComponent(A.game_id)}">Open the game report</a>`);
    if (!bits.length) bits.push(A.name && A.name !== "Analysis" ? esc(A.name) : SUB); // the name alone, never a bare "Analysis"
    $("an-sub").innerHTML = bits.join(". ");
    $("an-savemsg").textContent = id ? "Saved." : "";
    $("an-trainmsg").innerHTML = "";
    renderLines();
    let target = tree;
    if (startAt === "mistake") {
      const walk = (n) => { for (const c of n.children) { if (/^(mistake|blunder)/.test(c.comment)) return n; } return n.children[0] ? walk(n.children[0]) : null; };
      target = walk(tree) || tree;
    }
    await goto(target);
    warmMainLine(gen);
  }

  async function loadText(text) {
    const msg = $("an-loadmsg");
    msg.textContent = "Reading…";
    try {
      const d = await post("/api/pgn/parse", { text });
      await load(d);
      if (!alive) return;
      msg.textContent = d.errors && d.errors.length ? `Loaded, with problems: ${d.errors.join("; ")}` : "";
      $("an-load").open = false;
      history.replaceState(null, "", "#/analysis");
    } catch (e) {
      msg.textContent = e.message;
    }
  }

  // ------------------------------------------------------------------ navigation and rendering
  async function goto(n) {
    const seq = ++navSeq;
    cur = n;
    renderMoves();
    try {
      await ensureFen(n);
    } catch (e) {
      toast(`Couldn't play ${n.san || n.uci}: ${e.message}`);
      return;
    }
    if (seq !== navSeq || !alive) return;
    const p = n.pos;
    board.set({ fen: n.fen, legal: p.over ? [] : p.legal, movable: p.over ? null : p.turn, last: n.uci || null, arrows: [] });
    board.setCheck(p.check);
    renderNode();
    renderTrain();
    showHint();
  }

  async function playMove(uci) {
    const from = cur;
    const existing = from.children.find((c) => c.uci === uci);
    if (existing) return goto(existing);
    try {
      await ensureFen(from);
      const r = await post("/api/move", { fen: from.fen, uci });
      if (!alive) return;
      const again = from.children.find((c) => c.uci === uci); // a double click may have raced us
      const n = again || mkNode(from, { uci, san: r.san, fen: r.fen, pos: posOf(r) });
      if (!again) { from.children.push(n); markDirty(); }
      await goto(n);
    } catch (e) {
      toast(e.message);
      goto(from);
    }
  }

  // Add a sequence of moves from a node (reusing existing children), then go to the last one.
  async function addLine(from, ucis) {
    let n = from;
    try {
      for (const u of ucis) {
        let c = n.children.find((x) => x.uci === u);
        if (!c) {
          await ensureFen(n);
          const r = await post("/api/move", { fen: n.fen, uci: u });
          c = n.children.find((x) => x.uci === u) || mkNode(n, { uci: u, san: r.san, fen: r.fen, pos: posOf(r) });
          if (!n.children.includes(c)) { n.children.push(c); markDirty(); }
        }
        n = c;
      }
    } catch (e) {
      toast(e.message);
    }
    if (alive) await goto(n);
  }

  function markDirty() {
    dirty = true;
    $("an-savemsg").textContent = A.id ? "Unsaved changes." : "Not saved yet.";
  }

  function mvHtml(n, showNum) {
    const p = n.ply - 1, no = Math.floor(p / 2) + 1;
    const num = p % 2 === 0 ? `${no}.` : showNum ? `${no}…` : "";
    const cls = /^(inaccuracy|mistake|blunder)\b/.exec(n.comment || "");
    const sym = cls ? `<span class="an-sym c-${cls[1]}">${CLASS_SYM[cls[1]]}</span>` : "";
    return `<span class="an-mv${n === cur ? " cur" : ""}" data-id="${n.id}">${num ? `<span class="an-num">${num}</span>` : ""}${san(n.san || n.uci)}${sym}</span>`;
  }

  // Standard notation: main move, then its alternatives in parentheses, then the main line continues.
  function seq(parent, first, depth) {
    const out = [];
    let showNum = true, p = parent, n = first;
    while (n) {
      out.push(mvHtml(n, showNum));
      showNum = false;
      // "blunder: Left material hanging" already shows as ??, so only the reason is written out.
      const text = (n.comment || "").replace(/^(inaccuracy|mistake|blunder)\b:?\s*/, "");
      if (text) { out.push(`<span class="an-cmt">${esc(text)}</span>`); showNum = true; }
      if (n === p.children[0] && p.children.length > 1) {
        for (const v of p.children.slice(1)) out.push(`<span class="an-var an-d${Math.min(depth + 1, 3)}">(${seq(p, v, depth + 1)})</span>`);
        showNum = true;
      }
      p = n;
      n = n.children[0];
    }
    return out.join(" ");
  }

  function renderMoves() {
    const box = $("an-moves");
    box.innerHTML = tree.children.length ? seq(tree, tree.children[0], 0) : `<span class="small">No moves yet. Play one on the board.</span>`;
    const el = box.querySelector(".an-mv.cur");
    if (el) {
      const b = box.getBoundingClientRect(), r = el.getBoundingClientRect();
      if (r.top < b.top) box.scrollTop += r.top - b.top - 8;
      else if (r.bottom > b.bottom) box.scrollTop += r.bottom - b.bottom + 8;
    } else if (cur === tree) box.scrollTop = 0;
  }

  function renderNode() {
    const p = cur.pos;
    let where = cur === tree ? "Start position" : `After ${moveLabel(cur)}`;
    if (p && p.over) where += `. Game over, ${p.result}`;
    else if (p && p.check) where += ", check";
    $("an-where").textContent = where;
    const c = $("an-comment");
    if (document.activeElement !== c) c.value = cur.comment || "";
    c.disabled = cur === tree;
    $("an-del").disabled = cur === tree;
    $("an-why").disabled = cur === tree || !ctx.openTeacher;
    $("an-main").disabled = cur === tree || isMain(cur);
  }

  // ------------------------------------------------------------------ engine
  // The bar plus its reading in words ("White 62%"), so it can't be mistaken for a progress bar.
  function setEval(wp) {
    const v = wp == null ? 50 : Math.round(wp * 100);
    $("an-eval").style.width = `${v}%`;
    const text = wp == null ? "" : v === 50 ? "Even" : v > 50 ? `White ${v}%` : `Black ${100 - v}%`;
    $("an-evalval").textContent = text;
    $("an-evalbar").setAttribute("aria-valuenow", String(v));
    $("an-evalbar").setAttribute("aria-valuetext", text || "No evaluation");
  }

  function showHint() {
    clearTimeout(hintTimer);
    const body = $("an-engbody");
    if (!engineOn) {
      body.innerHTML = `<p class="small">The engine is off.</p>`;
      board.setArrows([]);
      setEval(null);
      return;
    }
    const fen = cur.fen;
    if (hintCache.has(fen)) return renderHint(hintCache.get(fen));
    body.innerHTML = `<p class="small">Stockfish is thinking…</p>`;
    hintTimer = setTimeout(runHint, 300);
  }

  async function runHint() {
    if (hintBusy || !alive || !engineOn) return; // the finishing request re-checks the current node
    const fen = cur && cur.fen;
    if (!fen || hintCache.has(fen)) return;
    hintBusy = true;
    let err = null;
    try {
      hintCache.set(fen, await post("/api/hint", { fen, depth: HINT_DEPTH }));
    } catch (e) {
      err = e;
    }
    hintBusy = false;
    if (!alive || !engineOn || !cur) return;
    if (cur.fen === fen) {
      if (err) $("an-engbody").innerHTML = `<p class="small">Stockfish isn't available: ${esc(err.message)}</p>`;
      else renderHint(hintCache.get(fen));
    } else if (cur.fen && !hintCache.has(cur.fen)) runHint();
  }

  function pvHtml(line, startPly, i) {
    return line.slice(0, PV_SHOWN).map((s, k) => {
      const p = startPly + k, no = Math.floor(p / 2) + 1;
      const num = p % 2 === 0 ? `${no}.` : k === 0 ? `${no}…` : "";
      return `<span class="an-pvm" data-i="${i}" data-k="${k}">${num ? `<span class="an-num">${num}</span>` : ""}${san(s)}</span>`;
    }).join(" ") + (line.length > PV_SHOWN ? " …" : "");
  }

  function renderHint(h) {
    const body = $("an-engbody");
    const turn = cur.pos.turn;
    if (!h.best || !h.best.length) {
      body.innerHTML = `<p class="small">${cur.pos.over ? `Game over: ${esc(cur.pos.result)}.` : "No engine lines here."}</p>`;
      board.setArrows([]);
      return;
    }
    const best = h.best[0];
    setEval(best.wp_white);
    const lines = h.best.map((b, i) => `<div class="an-eline">
        <button class="an-score" data-i="${i}" data-k="0" title="Play ${esc(b.san)}">${esc(whiteScore(b.score, turn))}</button>
        <div class="an-pv">${pvHtml(b.line || [b.san], cur.ply, i)}</div></div>`).join("");
    const pw = (h.pawn || [])[0];
    let sentence = "";
    const arrows = [{ uci: best.uci, color: BEST }];
    if (pw) {
      const head = `Pawn's instinct: ${san(pw.san)} (${pct(pw.prob)})`;
      if (pw.uci === best.uci) sentence = `${head}, the same as Stockfish.`;
      else {
        arrows.push({ uci: pw.uci, color: pw.verdict === "good" ? YOURS : BAD, opacity: 0.7 });
        const loss = pw.loss > 0.004 ? ` (−${pct(pw.loss)} win chance)` : "";
        sentence = pw.verdict === "good" ? `${head}, fine here${loss}.` : pw.verdict === "dubious" ? `${head}, dubious${loss}.` : `${head}, a mistake${loss}.`;
      }
    }
    body.innerHTML = `<div class="an-wp small">White's win chance ${pct(best.wp_white)}</div>
      <div class="an-elines">${lines}</div>
      ${sentence ? `<p class="an-pawn">${sentence}</p>` : ""}
      <p class="small an-tight">Click a score to play its move, or a later move to add the line up to there.</p>`;
    board.setArrows(arrows);
  }

  $("an-engbody").addEventListener("click", (e) => {
    const t = e.target.closest("[data-i]");
    if (!t) return;
    const h = hintCache.get(cur.fen);
    const b = h && h.best[+t.dataset.i];
    if (!b) return;
    const ucis = (b.line_uci && b.line_uci.length ? b.line_uci : [b.uci]).slice(0, +t.dataset.k + 1);
    addLine(cur, ucis);
  });

  // ------------------------------------------------------------------ save and train
  async function save() {
    const name = $("an-name").value.trim() || A.name || "Analysis";
    const btn = $("an-save");
    btn.disabled = true;
    try {
      const r = await post("/api/analyses", { id: A.id || undefined, name, root_fen: tree.fen || A.root_fen, tree: strip(tree), side: A.side, game_id: A.game_id || undefined });
      A.id = r.id;
      A.name = name;
      dirty = false;
      if (alive) {
        history.replaceState(null, "", `#/analysis/${r.id}`);
        $("an-savemsg").textContent = "Saved.";
        renderSaved();
      }
      return r.id;
    } finally {
      btn.disabled = false;
    }
  }

  function trainPath() {
    return pathTo(lineEnd(cur));
  }

  function renderTrain() {
    const path = trainPath();
    const side = $("an-lside").value;
    const mine = path.filter((n) => ((n.ply - 1) % 2 === 0 ? "w" : "b") === side).length;
    const fmt = (n, i, first) => { const p = n.ply - 1; return (p % 2 === 0 ? `${Math.floor(p / 2) + 1}.` : first ? `${Math.floor(p / 2) + 1}…` : "") + san(n.san || n.uci); };
    const shown = path.length > 12
      ? `${path.slice(0, 4).map((n, i) => fmt(n, i, i === 0)).join(" ")} … ${path.slice(-4).map((n, i) => fmt(n, i, i === 0)).join(" ")}`
      : path.map((n, i) => fmt(n, i, i === 0)).join(" ");
    $("an-linepreview").innerHTML = path.length
      ? `${shown}<br>${path.length} moves, ${mine} for you to find.`
      : "Play or pick some moves first: the line runs from the start to the end of the current line.";
    const div = path.find((n) => n.parent.children[0] !== n);
    const ln = $("an-lname");
    if (!ln.dataset.touched) ln.value = `${$("an-name").value.trim() || A.name}${path.length ? `: ${div ? moveLabel(div) : "main line"}` : ""}`;
    $("an-train").disabled = !path.length;
  }

  function renderLines() {
    const ls = (A && A.lines) || [];
    $("an-lines").innerHTML = ls.length
      ? `<p class="small an-tight">Lines from this analysis:</p><ul class="an-list">${ls.map((l) => `<li><a href="#/line/${l.id}">${esc(l.name)}</a> <span class="small">as ${l.side === "w" ? "White" : "Black"}, ${l.moves.split(" ").length} moves${l.reps ? `, trained ${l.reps}×` : ""}</span></li>`).join("")}</ul>`
      : "";
  }

  async function train() {
    const path = trainPath();
    if (!path.length) return;
    const btn = $("an-train"), msg = $("an-trainmsg");
    btn.disabled = true;
    msg.innerHTML = "";
    try {
      if (!A.id || dirty) await save();
      const r = await post("/api/lines", {
        name: $("an-lname").value.trim() || A.name,
        side: $("an-lside").value,
        start_fen: tree.fen || A.root_fen,
        moves: path.map((n) => n.uci),
        source: "analysis",
        analysis_id: A.id,
      });
      if (!alive) return;
      msg.innerHTML = `<div class="feedback ok">Saved as an exercise. <a href="#/line/${r.id}">Train it now</a></div>`;
      toast("Line saved for training.");
      const a = await api(`/api/analyses/${A.id}`);
      A.lines = a.lines || [];
      if (alive) renderLines();
    } catch (e) {
      msg.innerHTML = `<div class="feedback no">${esc(e.message)}</div>`;
    } finally {
      btn.disabled = false;
    }
  }

  // ------------------------------------------------------------------ saved analyses
  async function renderSaved() {
    const el = $("an-saved");
    let rows = [];
    try { rows = await api("/api/analyses"); } catch { /* list is optional */ }
    if (!alive) return;
    el.innerHTML = `<h2>Saved analyses</h2>` + (rows.length
      ? `<table><tbody>${rows.map((r) => `<tr><td><a href="#/analysis/${r.id}">${esc(r.name)}</a>${A && A.id === r.id ? ` <span class="tag">open</span>` : ""}</td>
          <td class="small an-nowrap">${date(r.updated_at || r.created_at)}</td>
          <td class="r"><button class="ghost" data-del="${r.id}" aria-label="Delete ${esc(r.name)}">Delete</button></td></tr>`).join("")}</tbody></table>`
      : `<p class="empty">Nothing saved yet.</p>`);
  }

  $("an-saved").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-del]");
    if (!b) return;
    const id = +b.dataset.del;
    if (!await ctx.askInline(b, "Delete this analysis? Lines you train from it stay.")) return;
    try {
      await api(`/api/analyses/${id}`, { method: "DELETE" });
      if (A && A.id === id) { A.id = null; A.lines = []; renderLines(); history.replaceState(null, "", "#/analysis"); markDirty(); }
      renderSaved();
    } catch (err) { toast(err.message); }
  });

  // ------------------------------------------------------------------ controls
  const back = () => cur.parent && goto(cur.parent);
  const fwd = () => cur.children[0] && goto(cur.children[0]);
  $("an-first").onclick = () => goto(tree);
  $("an-prev").onclick = back;
  $("an-next").onclick = fwd;
  $("an-last").onclick = () => goto(lineEnd(cur));
  $("an-flip").onclick = () => board.flip();
  $("an-moves").addEventListener("click", (e) => {
    const t = e.target.closest("[data-id]");
    if (t && byId.has(+t.dataset.id)) goto(byId.get(+t.dataset.id));
  });
  $("an-del").onclick = () => {
    if (cur === tree) return;
    const p = cur.parent;
    p.children.splice(p.children.indexOf(cur), 1);
    const drop = (n) => { byId.delete(n.id); n.children.forEach(drop); };
    drop(cur);
    markDirty();
    goto(p);
  };
  $("an-main").onclick = () => {
    for (const n of pathTo(cur)) {
      const sib = n.parent.children, i = sib.indexOf(n);
      if (i > 0) { sib.splice(i, 1); sib.unshift(n); }
    }
    markDirty();
    renderMoves();
    renderNode();
    renderTrain();
  };
  const comment = $("an-comment");
  const saveComment = () => {
    if (cur === tree || comment.value.trim() === (cur.comment || "")) return;
    cur.comment = comment.value.trim();
    markDirty();
    renderMoves();
  };
  comment.addEventListener("change", saveComment);
  comment.addEventListener("keydown", (e) => { if (e.key === "Enter") { saveComment(); comment.blur(); } });
  $("an-engine").onchange = (e) => {
    engineOn = e.target.checked;
    localStorage.setItem("an-engine", engineOn ? "on" : "off");
    showHint();
  };
  $("an-save").onclick = () => save().catch((e) => { $("an-savemsg").textContent = e.message; });
  $("an-name").addEventListener("input", () => { if (A) renderTrain(); });
  $("an-lname").addEventListener("input", (e) => { e.target.dataset.touched = "1"; });
  $("an-lside").onchange = () => renderTrain();
  $("an-train").onclick = train;
  $("an-loadbtn").onclick = () => { const t = $("an-text").value.trim(); if (t) loadText(t); };
  $("an-new").onclick = () => { load({ root_fen: START, tree: [], name: "Analysis", side: A ? A.side : "w" }); history.replaceState(null, "", "#/analysis"); };

  const key = (e) => {
    const t = e.target;
    if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
    if (e.ctrlKey || e.metaKey || e.altKey || !cur || document.querySelector("dialog[open]")) return;
    if (e.key === "ArrowLeft") back();
    else if (e.key === "ArrowRight") fwd();
    else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
      const siblings = cur.parent?.children || [];
      const next = siblings.indexOf(cur) + (e.key === "ArrowDown" ? 1 : -1);
      if (siblings[next]) goto(siblings[next]);
    }
    else if (e.key === "Home") goto(tree);
    else if (e.key === "End") goto(lineEnd(cur));
    else if (e.key === "f" || e.key === "F") board.flip();
    else return;
    e.preventDefault();
  };
  window.addEventListener("keydown", key);
  const cleanup = () => {
    alive = false;
    clearTimeout(hintTimer);
    window.removeEventListener("keydown", key);
  };

  // ------------------------------------------------------------------ entry
  renderSaved();
  // Load without blocking the return, so the router gets the cleanup function straight away.
  (async () => { try {
    if (parts && parts[0]) {
      const a = await api(`/api/analyses/${encodeURIComponent(parts[0])}`);
      await load(a, { id: a.id, lines: a.lines || [] });
    } else if (params && params.game) {
      const d = await api(`/api/analysis/from-game/${encodeURIComponent(params.game)}`);
      await load(d, { startAt: "mistake" });
    } else if (params && params.fen) {
      await load(await post("/api/pgn/parse", { text: params.fen }));
      if (params.chat && alive && ctx.openTeacher) ctx.openTeacher({ chat: params.chat });
    } else {
      if (!alive) return;
      $("an-load").open = true;
      await load({ root_fen: START, tree: [], name: "Analysis", side: "w" });
    }
  } catch (e) {
    if (!alive) return; // the user left the page while it was loading
    $("an-load").open = true;
    $("an-loadmsg").textContent = `Couldn't open that: ${e.message}`;
    if (!tree && alive) await load({ root_fen: START, tree: [], name: "Analysis", side: "w" });
  } })();
  return cleanup;
}
