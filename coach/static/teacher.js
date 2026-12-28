// The teacher panel: a chat about the position on the current page.
// Pages register a provider with setTeacher(() => ({ context, label, showMove })); the panel asks it for the
// position whenever you send a question, so the chat follows the board. Answers stream from /api/teacher/ask.

import { Board } from "./board.js";

let T = null; // the panel, once built

// opts.question: start a new chat and ask it straight away (the "Why?" buttons).
// opts.point: the { context, ... } that question is about, when the page may show something else by the time it is sent.
// opts.chat: open that past chat (the Teacher chats page).
export function openTeacher(ctx, opts = {}) {
  if (!T) T = build(ctx);
  T.open(opts);
  return T;
}

export function refreshTeacher() {
  if (T && T.isOpen()) T.refreshAbout();
}

function build({ api, esc, san, toast, saveDialog, getProvider }) {
  const el = document.createElement("aside");
  el.id = "teacher";
  el.setAttribute("aria-label", "Teacher");
  el.innerHTML = `
    <button id="tc-grip" aria-label="Expand or shrink teacher panel" aria-expanded="false"></button>
    <div class="tc-head">
      <b>Teacher</b>
      <select id="tc-model" title="Which model answers. You can switch in the middle of a chat."></select>
      <button class="ghost tc-icon" id="tc-hist" title="Past chats">History</button>
      <button class="ghost tc-icon" id="tc-new" title="Start a new chat">New</button>
      <button class="ghost tc-icon" id="tc-close" title="Close (Esc)" aria-label="Close">✕</button>
    </div>
    <div class="tc-about" id="tc-about"></div>
    <div class="tc-hist" id="tc-histlist" hidden></div>
    <div class="tc-msgs" id="tc-msgs"></div>
    <div class="tc-quick" id="tc-quick"></div>
    <label class="tc-strict small" title="After each answer, the app replays every line in it with Stockfish. With this on, an answer with an illegal or unplaceable line goes back to the model to be fixed before you see it (slower, and that answer costs about twice as much).">
      <input type="checkbox" id="tc-strict"> Check every line with Stockfish</label>
    <form class="tc-input" id="tc-form">
      <textarea id="tc-q" rows="2" placeholder="Ask about this position… (Enter to send, Shift+Enter for a new line)"></textarea>
      <button id="tc-send">Ask</button>
    </form>
    <div class="tc-foot small" id="tc-foot"></div>`;
  document.body.appendChild(el);
  const $ = (id) => el.querySelector(`#${id}`);
  const grip = $("tc-grip");
  let startingY = 0, startingHeight = 0, dragged = false;
  function resizeSheet(height) {
    const fraction = Math.max(35, Math.min(95, height));
    el.style.setProperty("--sheet-height", `${fraction}dvh`);
    grip.setAttribute("aria-expanded", String(fraction > 70));
  }
  grip.onpointerdown = event => {
    startingY = event.clientY;
    startingHeight = el.getBoundingClientRect().height;
    dragged = false;
    grip.setPointerCapture(event.pointerId);
  };
  grip.onpointermove = event => {
    if (!grip.hasPointerCapture(event.pointerId)) return;
    const delta = startingY - event.clientY;
    if (Math.abs(delta) > 4) dragged = true;
    if (dragged) resizeSheet(100 * (startingHeight + delta) / window.innerHeight);
  };
  grip.onclick = event => {
    if (!dragged || !event.detail) resizeSheet(grip.getAttribute("aria-expanded") === "true" ? 55 : 92);
  };
  window.addEventListener("keydown", event => {
    if (event.key === "Escape" && el.classList.contains("open") && !document.querySelector("dialog[open]")) close();
  });

  let status = null;
  const answers = new Map(); // answer element id -> { content, fen, q }
  let answerSeq = 0;
  let chatId = sessionStorage.getItem("teacher-chat") || null;
  let busy = false;
  let abort = null;

  const QUICK = [
    "Why was the last move good or bad?",
    "What's the plan here for both sides?",
    "What should I play here, and why?",
    "What are the threats right now?",
    "What should I remember from this position?",
  ];

  // ---------------------------------------------------------------- rendering
  function md(text, checks) {
    const map = new Map((checks || []).map((c) => [c.san, c]));
    const inline = (s) => {
      let h = esc(s)
        .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
        .replace(/(^|[^*])\*([^*\s][^*]*?)\*(?!\*)/g, "$1<i>$2</i>")
        .replace(/`([^`]+)`/g, "<code>$1</code>");
      // Moves: piece moves, captures, castling; bare pawn moves only after a move number.
      h = h.replace(/(\d+\.(?:\.\.)?\s?|\d+…\s?)?((?:[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8](?:=[QRBN])?|[a-h][1-8]=[QRBN]|O-O-O|O-O)[+#]?)|(\d+\.(?:\.\.)?\s?|\d+…\s?)([a-h][1-8][+#]?)(?![\w])/g,
        (all, n1, m1, n2, m2) => {
          const num = n1 || n2 || "", mv = m1 || m2, c = map.get(mv.replace(/[+#]$/, ""));
          if (!c) return all;
          const st = c.status || (c.ok ? "ok" : "unchecked");
          const cls = st === "ok" ? "ok" : st === "illegal" ? "bad" : "warn";
          const title = st === "ok" ? (c.line ? "Checked by Stockfish. Click to replay the line" : "Checked by Stockfish")
            : st === "illegal" ? "Illegal in the line it's part of" : "Couldn't be checked: treat with care";
          return `${num}<span class="tmove ${cls}"${c.uci ? ` data-uci="${c.uci}"` : ""} data-san="${esc(c.san)}" title="${title}">${san(mv)}</span>`;
        });
      return h;
    };
    const out = [];
    let list = null;
    const src = String(text || "").replace(/\[diagram (\d+)\]/gi, "\n[[D:$1]]\n");
    for (const raw of src.split("\n")) {
      const line = raw.trimEnd();
      const dg = /^\s*\[\[D:(\d+)\]\]\s*$/.exec(line);
      if (dg) {
        if (list) { out.push(`<ul>${list.join("")}</ul>`); list = null; }
        out.push(`<div class="tc-diag" data-d="${dg[1]}"></div>`);
        continue;
      }
      const li = /^\s*(?:[-*•]|\d+[.)])\s+(.*)$/.exec(line);
      if (li && !/^\s*\d+\.\.\./.test(line) && !/^\s*\d+\.[KQRBNa-h]/.test(line.trim())) {
        if (!list) { list = []; }
        list.push(`<li>${inline(li[1])}</li>`);
        continue;
      }
      if (list) { out.push(`<ul>${list.join("")}</ul>`); list = null; }
      const hd = /^#{1,4}\s+(.*)$/.exec(line);
      if (hd) out.push(`<h4>${inline(hd[1])}</h4>`);
      else if (line.trim()) out.push(`<p>${inline(line)}</p>`);
    }
    if (list) out.push(`<ul>${list.join("")}</ul>`);
    return out.join("");
  }

  const cost = (c) => (c ? `$${c < 0.01 ? c.toFixed(4) : c.toFixed(3)}` : "");
  const short = (m) => String(m || "").split("/").pop();

  function msgHtml(m) {
    if (m.role === "user") return `<div class="tc-msg user"><div>${esc(m.content)}</div></div>`;
    const id = `tca${++answerSeq}`;
    const diagrams = m.diagrams || [];
    answers.set(id, { content: m.content, fen: m.fen, q: m.q || "", diagrams, checks: m.checks || [] });
    const used = new Set([...String(m.content || "").matchAll(/\[diagram (\d+)\]/gi)].map((x) => +x[1]));
    const extra = diagrams.filter((d) => !used.has(d.n)).map((d) => `<div class="tc-diag" data-d="${d.n}"></div>`).join("");
    const checks = m.checks || [];
    const bad = checks.filter((c) => (c.status || (c.ok ? "ok" : "unchecked")) !== "ok").length;
    const note = !checks.length ? "" : bad ? ` · ${bad} move${bad === 1 ? "" : "s"} <span class="tmove warn">couldn't be checked</span>`
      : ` · ✓ every move checked by Stockfish`;
    return `<div class="tc-msg bot" id="${id}"><div class="tc-body">${md(m.content, m.checks)}${extra}</div>
      <div class="tc-meta small">${m.fen && saveDialog ? `<button type="button" class="ghost tc-save" title="Save this position with this explanation">★ Save</button> ` : ""}${esc(short(m.model))}${m.cost ? ` · ${cost(m.cost)}` : ""}${m.revised ? (m.unverified ? ` · corrected, but <span class="tmove warn">${m.failed || "some"} line${m.failed === 1 ? "" : "s"} still failed the Stockfish check</span>: treat ${m.failed === 1 ? "it" : "them"} with care` : " · corrected after the Stockfish check") : ""}${note}</div></div>`;
  }

  // ---------------------------------------------------------------- small boards in answers
  // A line to step through: { fens (start included), sans, ucis, caption }. Starts at `at` (default: the end).
  function viewer(el, line, at) {
    const side = (provider()?.context.user_color) || "w";
    const startNo = (f) => { const p = f.split(" "); return { no: +p[5] || 1, black: p[1] === "b" }; };
    el.classList.add("ready");
    el.innerHTML = `${line.caption ? `<div class="tc-dcap">${esc(line.caption)}</div>` : ""}
      <div class="tc-dboard"></div>
      <div class="tc-dline small"></div>
      <div class="row tc-dnav"><button type="button" data-k="first" title="Start">«</button><button type="button" data-k="prev" title="Back">‹</button>
        <button type="button" data-k="next" title="Forward">›</button><button type="button" data-k="last" title="End">»</button>
        <a class="small" data-k="an" href="#">Open in analysis board</a></div>`;
    const b = new Board(el.querySelector(".tc-dboard"), { orientation: side, coords: false, material: false });
    let i = at ?? line.sans.length;
    const show = () => {
      b.set({ fen: line.fens[i], legal: [], movable: null, last: i ? line.ucis[i - 1] : null, arrows: [] });
      const s0 = startNo(line.fens[0]);
      let ply = s0.black ? 1 : 0;
      el.querySelector(".tc-dline").innerHTML = line.sans.map((x, k) => {
        const p = ply + k, no = s0.no + Math.floor(p / 2);
        const num = p % 2 === 0 ? `${no}.` : k === 0 ? `${no}…` : "";
        return `${num}<span class="tc-dm${k + 1 === i ? " cur" : ""}" data-i="${k + 1}">${san(x)}</span>`;
      }).join(" ") || "<i>The position</i>";
      el.querySelector('[data-k="an"]').href = `#/analysis?fen=${encodeURIComponent(line.fens[i])}`;
    };
    el.onclick = (e) => {
      const m = e.target.closest(".tc-dm");
      const k = e.target.closest("button[data-k]")?.dataset.k;
      if (m) i = +m.dataset.i;
      else if (k === "first") i = 0;
      else if (k === "prev") i = Math.max(0, i - 1);
      else if (k === "next") i = Math.min(line.sans.length, i + 1);
      else if (k === "last") i = line.sans.length;
      else return;
      show();
    };
    show();
  }
  function mountDiagrams(root) {
    root.querySelectorAll(".tc-diag[data-d]:not(.ready)").forEach((el) => {
      const a = answers.get(el.closest(".tc-msg")?.id);
      const d = a && a.diagrams.find((x) => x.n === +el.dataset.d);
      if (d && d.fens) viewer(el, d);
      else el.remove();
    });
  }

  function scrollDown() { const box = $("tc-msgs"); box.scrollTop = box.scrollHeight; }

  function empty() {
    $("tc-msgs").innerHTML = `<div class="tc-empty small">
      <p>Ask anything about the position on the board: why a move is good or bad, what the plan is, what to remember.</p>
      <p>The board, Stockfish's lines and your move are sent with every question. Afterwards the app replays every line in the answer with Stockfish: checked moves are dotted (click one to replay its line on a small board), moves that couldn't be checked are underlined in orange, illegal ones in red. The teacher can also draw boards in its answers, and look at earlier positions of the game. With “Check every line” on, a failed answer is corrected before you see it.</p>
      <p>It follows the board: move to another position and ask again in the same chat.</p></div>`;
  }

  let quickKey = null;
  function quick() {
    const p = provider();
    const list = (p && p.quick) || QUICK;
    if (list.join("|") === quickKey) return;
    quickKey = list.join("|");
    $("tc-quick").innerHTML = list.map((q) => `<button type="button" class="ghost">${esc(q)}</button>`).join("");
    $("tc-quick").querySelectorAll("button").forEach((b) => (b.onclick = () => send(b.textContent)));
  }

  function provider() {
    const p = getProvider();
    return p ? p() : null;
  }

  function refreshAbout() {
    quick();
    const p = provider();
    $("tc-about").innerHTML = p
      ? `<span class="small">About:</span> ${p.label ? `<b>${p.label}</b>` : "the current position"}${p.context.title ? ` <span class="small">· ${esc(p.context.title)}</span>` : ""}`
      : `<span class="small">This page has no board. Open a game, a lesson, the analysis board or a puzzle to ask about a position.</span>`;
    $("tc-send").disabled = busy || !p;
    $("tc-q").disabled = !p;
  }

  function foot() {
    if (!status) return;
    const t = status.today || {};
    $("tc-foot").textContent = `Today: ${t.answers || 0} answer${t.answers === 1 ? "" : "s"}${t.cost ? `, ${cost(t.cost)}` : ""}${status.cap ? ` (limit ${status.cap})` : ""}. Through pi.`;
  }

  // ---------------------------------------------------------------- data
  async function loadStatus() {
    status = await api("/api/teacher/status");
    const sel = $("tc-model");
    if (!status.ready) {
      sel.innerHTML = `<option>not set up</option>`;
      const cmd = (status.install && status.install.wizard) || "second setup teacher";
      const what = status.code === "no_providers" ? "pi is installed, but it isn't logged in to a model provider yet." : "The teacher needs the pi agent, which isn't set up on the server yet.";
      $("tc-msgs").innerHTML = `<div class="tc-empty small tc-setup">
        <p><b>Let's connect the teacher.</b> ${esc(what)} Run this in a terminal on the machine running Second:</p>
        <p class="tc-cmd"><code>${esc(cmd)}</code> <button type="button" class="ghost" id="tc-copy">Copy</button></p>
        <p>It installs pi if needed, logs you in to a provider and picks a model. Prefer doing it by hand? See <a href="#/settings" id="tc-settings">Settings → Teacher</a>.</p>
        ${status.reason ? `<p class="small">${esc(status.reason)}</p>` : ""}</div>`;
      $("tc-copy").onclick = () => navigator.clipboard.writeText(cmd).then(() => toast("Copied."), () => toast(cmd));
      $("tc-settings").onclick = () => close();
      return;
    }
    const groups = {};
    for (const m of status.models) (groups[m.provider] ||= []).push(m);
    const want = localStorage.getItem("teacher-model") || status.model;
    sel.innerHTML = Object.entries(groups).map(([p, ms]) => `<optgroup label="${esc(p)}">${ms.map((m) => `<option value="${esc(m.id)}"${m.id === want ? " selected" : ""}>${esc(m.model)}</option>`).join("")}</optgroup>`).join("");
    if (!status.models.some((m) => m.id === want)) sel.value = status.models.some((m) => m.id === status.model) ? status.model : status.models[0].id;
    foot();
  }

  async function loadChat(id) {
    chatId = id;
    sessionStorage.setItem("teacher-chat", id);
    try {
      const c = await api(`/api/teacher/chats/${encodeURIComponent(id)}`);
      let q = "";
      $("tc-msgs").innerHTML = c.messages.length ? c.messages.map((m) => {
        if (m.role === "user") q = m.content;
        return msgHtml({ ...m, q });
      }).join("") : "";
      mountDiagrams($("tc-msgs"));
      if (!c.messages.length) empty();
      scrollDown();
    } catch {
      chatId = null;
      sessionStorage.removeItem("teacher-chat");
      empty();
    }
  }

  async function showHistory() {
    const box = $("tc-histlist");
    if (!box.hidden) { box.hidden = true; return; }
    const p = provider();
    const rows = await api(`/api/teacher/chats?fen=${encodeURIComponent(p ? p.context.fen : "")}`);
    box.innerHTML = rows.length
      ? rows.map((r) => `<div class="tc-hrow${r.id === chatId ? " on" : ""}" data-id="${esc(r.id)}"><div><b>${esc(r.title)}</b>
          <div class="small">${r.here ? "<span class=\"tag win\">this position</span> " : ""}${new Date(r.updated_at * 1000).toLocaleString()} · ${esc(short(r.model))}${r.cost ? ` · ${cost(r.cost)}` : ""}</div></div>
          <button class="ghost tc-icon" data-del="${esc(r.id)}" title="Delete">✕</button></div>`).join("")
      : `<p class="small">No chats yet.</p>`;
    box.hidden = false;
    box.querySelectorAll(".tc-hrow").forEach((r) => (r.onclick = (e) => {
      if (e.target.closest("[data-del]")) return;
      box.hidden = true;
      loadChat(r.dataset.id);
    }));
    box.querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => {
      await api(`/api/teacher/chats/${encodeURIComponent(b.dataset.del)}`, { method: "DELETE" });
      if (b.dataset.del === chatId) newChat();
      box.hidden = true;
      showHistory();
    }));
  }

  function newChat() {
    if (abort) abort.abort();
    chatId = null;
    sessionStorage.removeItem("teacher-chat");
    empty();
  }

  // ---------------------------------------------------------------- asking
  async function send(question, point) {
    const q = (question ?? $("tc-q").value).trim();
    const p = point || provider();
    if (!q || busy || !p) return;
    if (!status || !status.ready) { toast("The teacher isn't available."); return; }
    busy = true;
    $("tc-send").disabled = true;
    $("tc-q").value = "";
    $("tc-histlist").hidden = true;
    const box = $("tc-msgs");
    if (box.querySelector(".tc-empty")) box.innerHTML = "";
    box.insertAdjacentHTML("beforeend", msgHtml({ role: "user", content: q }));
    box.insertAdjacentHTML("beforeend", `<div class="tc-msg bot live"><div class="tc-status small">Starting…</div><div class="tc-body"></div></div>`);
    const live = box.lastElementChild;
    scrollDown();
    let text = "";
    const model = $("tc-model").value;
    localStorage.setItem("teacher-model", model);
    abort = new AbortController();
    try {
      const r = await fetch("/api/teacher/ask", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ chat: chatId, question: q, model, context: p.context, strict: $("tc-strict").checked }),
        signal: abort.signal,
      });
      if (!r.ok) {
        let msg = r.statusText;
        try { msg = (await r.json()).detail || msg; } catch { /* not JSON */ }
        throw new Error(msg);
      }
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const chunk = buf.slice(0, i);
          buf = buf.slice(i + 2);
          if (!chunk.startsWith("data: ")) continue;
          const e = JSON.parse(chunk.slice(6));
          if (e.t === "chat") { chatId = e.chat; sessionStorage.setItem("teacher-chat", chatId); }
          else if (e.t === "status" || e.t === "tool") live.querySelector(".tc-status").textContent = e.text;
          else if (e.t === "delta") { text += e.text; live.querySelector(".tc-body").innerHTML = md(text); live.querySelector(".tc-status").textContent = ""; scrollDown(); }
          else if (e.t === "block_end") text += "\n\n";
          else if (e.t === "revise") {
            // The first answer failed the Stockfish check: the corrected one streams in its place.
            text = "";
            live.querySelector(".tc-body").innerHTML = "";
            live.querySelector(".tc-status").textContent = e.text;
          }
          else if (e.t === "error") live.insertAdjacentHTML("beforeend", `<p class="tc-err small">${esc(e.text)}</p>`);
          else if (e.t === "done") {
            if (e.text) {
              live.outerHTML = msgHtml({ role: "assistant", content: e.text, checks: e.checks, model: e.model, cost: e.cost, revised: e.revised, unverified: e.unverified, failed: e.failed, diagrams: e.diagrams, fen: p.context.fen, q });
              mountDiagrams($("tc-msgs"));
            } else {
              live.classList.remove("live");
              live.querySelector(".tc-status").textContent = "";
            }
            if (status) { status.today = e.today; foot(); }
          }
        }
      }
    } catch (err) {
      if (err.name !== "AbortError") live.insertAdjacentHTML("beforeend", `<p class="tc-err small">${esc(err.message)}</p>`);
      const st = live.querySelector(".tc-status");
      if (st) st.textContent = "";
    } finally {
      busy = false;
      abort = null;
      refreshAbout();
      scrollDown();
    }
  }

  // ---------------------------------------------------------------- events
  $("tc-strict").checked = localStorage.getItem("teacher-strict") !== "off";
  $("tc-strict").onchange = () => localStorage.setItem("teacher-strict", $("tc-strict").checked ? "on" : "off");
  $("tc-form").onsubmit = (e) => { e.preventDefault(); send(); };
  $("tc-q").addEventListener("keydown", (e) => {
    e.stopPropagation(); // keep the board's arrow-key shortcuts out of the text box
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
    if (e.key === "Escape") close();
  });
  $("tc-close").onclick = () => close();
  $("tc-new").onclick = () => newChat();
  $("tc-hist").onclick = () => showHistory();
  $("tc-msgs").addEventListener("click", (e) => {
    const sv = e.target.closest(".tc-save");
    if (sv) {
      const a = answers.get(sv.closest(".tc-msg").id);
      const p = provider();
      const side = p && p.context.fen === a.fen ? p.context.user_color : null;
      saveDialog({ title: a.q.slice(0, 200), fen: a.fen, note: a.content, kind: "explanation", side, source: "a teacher answer" });
      return;
    }
    const m = e.target.closest(".tmove.ok");
    if (!m) return;
    const p = provider();
    if (m.dataset.uci && p && p.showMove) p.showMove(m.dataset.uci);
    const a = answers.get(m.closest(".tc-msg")?.id);
    const c = a && a.checks.find((x) => x.san === m.dataset.san);
    if (!c || !c.line) return;
    const block = m.closest("p, li, h4") || m;
    const open = block.nextElementSibling;
    if (open && open.classList.contains("tc-diag") && open.dataset.san === c.san) { open.remove(); return; }
    const host = m.closest(".tc-body");
    host.querySelectorAll(".tc-diag.tc-pop").forEach((x) => x.remove());
    const el = document.createElement("div");
    el.className = "tc-diag tc-pop";
    el.dataset.san = c.san;
    (block.closest("ul") || block).after(el);
    viewer(el, { ...c.line, caption: "" }, c.i);
  });

  let timer = null;
  function open({ question, chat, point } = {}) {
    if (chat) { chatId = chat; sessionStorage.setItem("teacher-chat", chat); }
    el.classList.add("open");
    document.body.classList.add("teacher-open");
    refreshAbout();
    clearInterval(timer);
    timer = setInterval(refreshAbout, 1000); // the board can change under the panel
    let ready;
    if (!status || !status.ready) ready = loadStatus().then(() => (!status.ready ? null : chatId && !question ? loadChat(chatId) : empty())); // not set up: keep the setup note
    else ready = api("/api/teacher/status").then((s) => { status = s; foot(); }).catch(() => {}).then(() => (chat ? loadChat(chat) : null));
    ready.then(() => {
      if (!question) return;
      if (busy) { toast("The teacher is still answering. Ask again when it's done."); return; }
      newChat();
      send(question, point);
    }).catch((e) => toast(e.message));
    if (matchMedia("(min-width: 1001px)").matches) $("tc-q").focus({ preventScroll: true });
  }
  function close() {
    el.classList.remove("open");
    document.body.classList.remove("teacher-open");
    clearInterval(timer);
    document.getElementById("teacher-btn")?.focus({ preventScroll: true });
  }
  quick();
  return { open, close, refreshAbout, isOpen: () => el.classList.contains("open") };
}
