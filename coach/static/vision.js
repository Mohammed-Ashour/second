// Board vision trainer: learn where every square is, its colour, and how pieces move, without looking.
// Five timed drills; each run's score is saved and counts toward your daily streak.

const FILES = "abcdefgh";
const ALL = [...FILES].flatMap((f) => [1, 2, 3, 4, 5, 6, 7, 8].map((r) => f + r));
const rnd = (a) => a[Math.floor(Math.random() * a.length)];
const fileN = (sq) => FILES.indexOf(sq[0]) + 1;
const rankN = (sq) => +sq[1];
const isDark = (sq) => (fileN(sq) + rankN(sq)) % 2 === 0;
const knightTargets = (sq) => {
  const f = fileN(sq), r = rankN(sq), out = [];
  for (const [df, dr] of [[1, 2], [2, 1], [2, -1], [1, -2], [-1, -2], [-2, -1], [-2, 1], [-1, 2]]) {
    const nf = f + df, nr = r + dr;
    if (nf >= 1 && nf <= 8 && nr >= 1 && nr <= 8) out.push(FILES[nf - 1] + nr);
  }
  return out;
};
const sameDiagonal = (a, b) => a !== b && Math.abs(fileN(a) - fileN(b)) === Math.abs(rankN(a) - rankN(b));
const fenWith = (pieces) => {
  const rows = [];
  for (let r = 8; r >= 1; r--) {
    let row = "", empty = 0;
    for (const f of FILES) {
      const p = pieces[f + r];
      if (p) { if (empty) row += empty; empty = 0; row += p; } else empty++;
    }
    rows.push(row + (empty || ""));
  }
  return `${rows.join("/")} w - - 0 1`;
};
const EMPTY = "8/8/8/8/8/8/8/8 w - - 0 1";
const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

const MODES = {
  find: { title: "Find the square", hint: "A square is named; click it", secs: 30 },
  name: { title: "Name the square", hint: "A square is marked; name it", secs: 30 },
  colour: { title: "Light or dark?", hint: "No board: picture it", secs: 30 },
  knight: { title: "Knight moves", hint: "Click every square the knight attacks", secs: 60 },
  bishop: { title: "Bishop lines", hint: "Can the bishop get there in one move?", secs: 30 },
};

export async function visionView(root, params, ctx) {
  const { api, post, esc, toast, Board } = ctx;
  let mode = MODES[params.mode] ? params.mode : "find";
  let sidePref = localStorage.getItem("vision-side") || "w";
  let showPieces = localStorage.getItem("vision-pieces") === "1";
  let stats = await api("/api/vision");
  let timer = null, endAt = 0, running = false;
  let score = 0, errors = 0, side = "w", target = null, found = new Set(), typed = "";
  let busy = false;

  root.innerHTML = `<h1>Board vision</h1>
    <p class="sub">Know every square by name and colour, and see how pieces move without counting. A couple of 30-second runs a day is enough.</p>
    <div class="row vision-bar">
      <div class="vision-modes" role="group" aria-label="Drill">${Object.entries(MODES).map(([k, m]) => `<button type="button" data-mode="${k}" aria-pressed="false" title="${m.hint}">${m.title}</button>`).join("")}</div>
      <label class="small" id="v-side-wrap">Play as <select id="v-side"><option value="w">White</option><option value="b">Black</option><option value="random">Random</option></select></label>
      <label class="small" id="v-pieces-wrap"><input type="checkbox" id="v-pieces"> Show the pieces</label>
    </div>
    <div class="boardpage vision-page"><div id="v-boardcol"><div id="vboard"></div>
      <div class="blind" id="v-blind" hidden>No board in this drill.<br>Picture it, or work it out with the rules below.</div></div>
      <div class="card">
        <div class="vision-stats"><span>Score <b id="v-score">0</b></span><span>Errors <b id="v-err">0</b></span><span class="small" id="v-best"></span></div>
        <div class="timer"><i id="v-timer" style="width:100%"></i></div>
        <div class="prompt" id="v-prompt">Ready?</div>
        <div id="v-ask" class="small"></div>
        <div id="v-choices" class="choices" style="margin-top:12px"></div>
        <div id="v-result" style="margin-top:12px"></div>
        <div class="row" style="margin-top:14px"><button class="primary" id="v-start">Start</button></div>
        <p class="small" id="v-history"></p>
      </div></div>
    <div class="grid cols-2" style="margin-top:34px">
      <div class="card"><h2>How to remember the squares</h2><ul class="tips">
        <li><b>Files from the pieces:</b> at the start, rooks stand on the a- and h-files, knights on b and g, bishops on c and f, the queen on d, the king on e. Picture the piece and you know the file.</li>
        <li><b>Ranks from your side:</b> as White, rank 1 is yours and 8 is the far side. As Black it's reversed: your pieces start on 8 and 7, and the a-file is on your right.</li>
        <li><b>Landmarks:</b> learn a few squares cold and work out the rest from them: the centre (d4, e4, d5, e5), the knights' best squares (c3, f3, c6, f6), the castled kings (g1, g8) and the weak f2 and f7 squares.</li>
        <li><b>Say moves aloud</b> as you play and while you review: "knight f3", "bishop takes e5". Naming squares out loud is what makes them stick.</li>
        <li><b>Read without a board:</b> take the first 8–10 moves of a game and try to follow them in your head, then check on the board.</li>
      </ul></div>
      <div class="card"><h2>How to know a square's colour</h2><ul class="tips">
        <li><b>Light on the right:</b> the corner square on each player's right (h1 for White, a8 for Black) is light. a1 and h8 are dark.</li>
        <li><b>The counting rule:</b> number the files a=1 to h=8 and add the rank. Even is dark, odd is light. e4 is 5+4=9, odd, so light. d4 is 4+4=8, even, so dark.</li>
        <li><b>Queen on her colour:</b> the white queen starts on d1, a light square; the black queen on d8, a dark one.</li>
        <li><b>The long diagonals:</b> every square from a1 to h8 is dark, and every square from h1 to a8 is light. A bishop never changes colour, so a light-squared bishop can never reach a dark square.</li>
        <li><b>Knights always change colour</b> with every jump. That's why a knight needs an odd number of moves to reach a square of the other colour.</li>
      </ul></div>
    </div>`;

  const board = new Board(root.querySelector("#vboard"), { coords: false, material: false, onSquare: (sq) => click(sq) });
  const $ = (id) => root.querySelector(`#${id}`);
  $("v-side").value = sidePref;
  $("v-pieces").checked = showPieces;

  function showHistory() {
    const s = stats[mode];
    const best = s.best[sideKey()];
    $("v-best").textContent = best != null ? `Best ${best}` : "";
    const recent = s.recent.slice(-8).map((r) => r.score);
    $("v-history").textContent = recent.length ? `Last runs: ${recent.join(", ")}` : "";
  }
  const sideKey = () => (mode === "colour" || mode === "bishop" ? "w" : sidePref);

  function setup() {
    root.querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === mode)));
    $("v-pieces-wrap").style.display = mode === "find" || mode === "name" ? "" : "none";
    $("v-side-wrap").style.display = mode === "colour" || mode === "bishop" ? "none" : "";
    const blind = mode === "colour" || mode === "bishop";
    $("vboard").hidden = blind;
    $("v-blind").hidden = !blind;
    if (!blind) {
      board.set({ fen: mode === "knight" ? EMPTY : showPieces ? START : EMPTY, legal: [], movable: null, arrows: [], last: null, marks: {} });
    }
    $("v-prompt").textContent = "Ready?";
    $("v-ask").textContent = MODES[mode].hint + ".";
    $("v-choices").innerHTML = "";
    $("v-result").innerHTML = "";
    $("v-timer").style.width = "100%";
    $("v-score").textContent = "0";
    $("v-err").textContent = "0";
    showHistory();
  }

  function flash(marks, ms, then) {
    busy = true;
    board.set({ marks: { ...board.marks, ...marks } });
    setTimeout(() => { busy = false; then && then(); }, ms);
  }

  function next() {
    if (!running) return;
    typed = "";
    if (mode === "find") {
      let sq; do { sq = rnd(ALL); } while (sq === target);
      target = sq;
      $("v-prompt").textContent = sq;
      board.set({ marks: {} });
    } else if (mode === "name") {
      let sq; do { sq = rnd(ALL); } while (sq === target);
      target = sq;
      board.set({ marks: { [sq]: "target" } });
      const mirror = FILES[8 - fileN(sq)] + (9 - rankN(sq));
      const opts = new Set([sq]);
      for (const cand of [mirror, sq[0] + rnd("12345678".replace(sq[1], "")), rnd(FILES.replace(sq[0], "").split("")) + sq[1], rnd(ALL)]) {
        if (opts.size < 4 && cand !== sq) opts.add(cand);
      }
      while (opts.size < 4) opts.add(rnd(ALL));
      const list = [...opts].sort(() => Math.random() - 0.5);
      $("v-prompt").textContent = "?";
      $("v-choices").innerHTML = list.map((o) => `<button data-ans="${o}">${o}</button>`).join("");
      $("v-choices").querySelectorAll("[data-ans]").forEach((b) => (b.onclick = () => answerName(b.dataset.ans)));
      $("v-ask").textContent = "Click the name, or type it (e.g. e 4).";
    } else if (mode === "colour") {
      let sq; do { sq = rnd(ALL); } while (sq === target);
      target = sq;
      $("v-prompt").textContent = sq;
      $("v-choices").innerHTML = `<button data-c="light">Light (L)</button><button data-c="dark">Dark (D)</button>`;
      $("v-choices").querySelectorAll("[data-c]").forEach((b) => (b.onclick = () => answerColour(b.dataset.c)));
    } else if (mode === "knight") {
      let sq; do { sq = rnd(ALL); } while (sq === target);
      target = sq;
      found = new Set();
      board.set({ fen: fenWith({ [sq]: "N" }), marks: {} });
      $("v-prompt").textContent = `N${sq}`;
      $("v-ask").textContent = `Click all ${knightTargets(sq).length} squares this knight attacks.`;
    } else if (mode === "bishop") {
      const from = rnd(ALL);
      let to;
      if (Math.random() < 0.5) {
        const diag = ALL.filter((x) => sameDiagonal(from, x));
        to = rnd(diag);
      } else {
        do { to = rnd(ALL); } while (to === from || sameDiagonal(from, to));
      }
      target = { from, to, yes: sameDiagonal(from, to) };
      $("v-prompt").textContent = `B${from} → ${to}`;
      $("v-choices").innerHTML = `<button data-y="1">Yes (Y)</button><button data-y="0">No (N)</button>`;
      $("v-choices").querySelectorAll("[data-y]").forEach((b) => (b.onclick = () => answerBishop(b.dataset.y === "1")));
    }
  }

  function good() { score++; $("v-score").textContent = score; }
  function bad(explain) {
    errors++;
    $("v-err").textContent = errors;
    if (explain) $("v-ask").innerHTML = explain;
  }

  function click(sq) {
    if (!running || busy) return;
    if (mode === "find") {
      if (sq === target) { good(); flash({ [sq]: "good" }, 120, next); }
      else { bad(); flash({ [sq]: "bad", [target]: "hint" }, 650, next); }
    } else if (mode === "knight") {
      const t = knightTargets(target);
      if (t.includes(sq)) {
        if (found.has(sq)) return;
        found.add(sq);
        board.set({ marks: { ...board.marks, [sq]: "good" } });
        $("v-ask").textContent = `${t.length - found.size} left.`;
        if (found.size === t.length) { good(); setTimeout(next, 250); }
      } else {
        bad();
        flash({ [sq]: "bad" }, 400, () => board.set({ marks: Object.fromEntries([...found].map((x) => [x, "good"])) }));
      }
    }
  }

  function answerName(ans) {
    if (!running || busy) return;
    if (ans === target) { good(); flash({ [target]: "good" }, 150, next); }
    else { bad(`That was <b>${target}</b>, not ${esc(ans)}.`); flash({ [target]: "hint" }, 700, next); }
  }

  function answerColour(c) {
    if (!running) return;
    const dark = isDark(target);
    if ((c === "dark") === dark) { good(); next(); }
    else {
      const sum = fileN(target) + rankN(target);
      bad(`${target}: ${target[0]} is ${fileN(target)}, ${fileN(target)}+${rankN(target)} = ${sum}, ${sum % 2 ? "odd, so light" : "even, so dark"}.`);
      next();
    }
  }

  function answerBishop(yes) {
    if (!running) return;
    if (yes === target.yes) { good(); next(); }
    else {
      const t = target;
      bad(t.yes ? `Yes: ${t.from} and ${t.to} are on the same diagonal.` : isDark(t.from) !== isDark(t.to)
        ? `No: ${t.from} and ${t.to} are different colours, and a bishop never changes colour.`
        : `No: same colour, but not on one diagonal (it takes two moves).`);
      next();
    }
  }

  function tick() {
    const left = Math.max(0, endAt - Date.now());
    $("v-timer").style.width = `${(left / (MODES[mode].secs * 1000)) * 100}%`;
    if (left <= 0) finish();
  }

  async function finish() {
    running = false;
    clearInterval(timer);
    $("v-prompt").textContent = "Time";
    $("v-choices").innerHTML = "";
    board.set({ marks: {} });
    const key = sideKey();
    try {
      const r = await post("/api/vision", { mode, side: key, score, errors });
      const best = r.best_before;
      $("v-result").innerHTML = `<div class="feedback ${best == null || score > best ? "ok" : ""}"><b>${score}</b> ${mode === "knight" ? "knights done" : "right"}, ${errors} error${errors === 1 ? "" : "s"}.
        ${best == null ? "First run: that's your score to beat." : score > best ? `New best (was ${best}).` : `Your best is ${best}.`}</div>`;
      stats = await api("/api/vision");
      showHistory();
    } catch (e) { toast(e.message); }
    $("v-start").textContent = "Again";
    $("v-start").disabled = false;
    $("v-start").hidden = false;
    $("v-history").hidden = false;
  }

  function start() {
    side = sidePref === "random" ? rnd(["w", "b"]) : sidePref;
    if (mode !== "colour" && mode !== "bishop") board.setOrientation(side);
    score = 0; errors = 0; target = null;
    $("v-score").textContent = "0";
    $("v-err").textContent = "0";
    $("v-result").innerHTML = "";
    $("v-ask").textContent = mode === "find" ? `You're ${side === "w" ? "White" : "Black"}: click the square.` : MODES[mode].hint + ".";
    $("v-start").disabled = true;
    $("v-start").hidden = true;
    $("v-history").hidden = true;
    running = true;
    endAt = Date.now() + MODES[mode].secs * 1000;
    clearInterval(timer);
    timer = setInterval(tick, 200);
    next();
  }

  const key = (e) => {
    if (e.target.closest("input, textarea, select")) return;
    if (!running) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); start(); } return; }
    const k = e.key.toLowerCase();
    if (mode === "colour" && (k === "l" || k === "d")) answerColour(k === "l" ? "light" : "dark");
    else if (mode === "bishop" && (k === "y" || k === "n")) answerBishop(k === "y");
    else if (mode === "name") {
      if (FILES.includes(k)) typed = k;
      else if (typed && /[1-8]/.test(k)) { const ans = typed + k; typed = ""; answerName(ans); }
    }
  };
  window.addEventListener("keydown", key);

  root.querySelectorAll("[data-mode]").forEach((b) => (b.onclick = () => {
    running = false; clearInterval(timer);
    mode = b.dataset.mode;
    window.history.replaceState(null, "", `#/vision?mode=${mode}`);
    $("v-start").textContent = "Start"; $("v-start").disabled = false; $("v-start").hidden = false; $("v-history").hidden = false;
    setup();
  }));
  $("v-side").onchange = () => { sidePref = $("v-side").value; localStorage.setItem("vision-side", sidePref); showHistory(); };
  $("v-pieces").onchange = () => { showPieces = $("v-pieces").checked; localStorage.setItem("vision-pieces", showPieces ? "1" : "0"); if (!running) setup(); };
  $("v-start").onclick = start;
  setup();

  return () => { running = false; clearInterval(timer); window.removeEventListener("keydown", key); board.destroy(); };
}
