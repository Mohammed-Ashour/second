// Bots on the Play page: the character picker, the chat panel and the game events that make a bot speak.
// The server picks the moves (/api/play with level "bot:<id>") and writes the lines (/api/bots/say); this module
// only renders them and decides when a line is due. Lines never block a move: requests are fire-and-forget.

const QUEEN_OR_ROOK = /[qrQR]/;
export const IDLE_CHANCE = 0.12;
const BLUNDER = 0.15;

// Where a bot's picture is: the server's portrait_url (/api/bots says where each one is), else a portrait or emblem
// that ships with the app. An uploaded picture ("upload:<ext>:<version>") is only reachable through portrait_url.
export function portraitSrc(bot) {
  if (bot.portrait_url) return bot.portrait_url;
  const p = String(bot.portrait || "");
  return p && !p.startsWith("upload:") ? `/static/bots/${p}` : "";
}

// A portrait over an initial on the bot's colour: when the picture is missing the image is dropped and the initial
// shows. Bots you made may have no portrait (just the initial), an emblem ("emblems/anchor.svg") or a picture you
// uploaded.
export function avatar(bot, esc, size = 40) {
  const p = String(bot.portrait || "");
  const kind = p.startsWith("emblems/") ? " emblem" : p.startsWith("upload:") ? " upload" : "";
  const src = portraitSrc(bot);
  return `<span class="bot-av${kind}" style="--bot:${esc(bot.color)};--size:${size}px" aria-hidden="true"><span>${esc((bot.name || "?").slice(0, 1))}</span>` +
    (src ? `<img src="${esc(src)}" alt="" width="${size}" height="${size}">` : "") + `</span>`;
}

// Missing portraits: error events don't bubble, so listen in the capture phase on the container.
export function dropBrokenPortraits(el) {
  el.addEventListener("error", (e) => { if (e.target.matches?.(".bot-av img")) e.target.remove(); }, true);
}

// Your record against a bot, from /api/bots ("record": {wins, draws, losses, games, last, streak}).
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
export function recordTitle(rec) {
  if (!rec?.games) return "You haven't finished a game against this bot yet.";
  const { wins, draws, losses, streak } = rec;
  const run = streak?.n >= 2 ? `; ${streak.kind === "draw" ? `the last ${streak.n} were draws` : `you ${streak.kind === "win" ? "won" : "lost"} the last ${streak.n}`}` : "";
  return `${plural(wins, "win", "wins")}, ${plural(draws, "draw", "draws")}, ${plural(losses, "loss", "losses")}${run}`;
}
export function recordShort(rec) {
  return rec?.games ? `You: ${rec.wins}W ${rec.draws}D ${rec.losses}L` : "Not played yet";
}
export function recordLine(rec, name) {
  return rec?.games ? `You're ${rec.wins}–${rec.draws}–${rec.losses} against ${name}` : `Your first game against ${name}`;
}
const recordSpan = (b, esc) => (b.record
  ? `<span class="bot-rec${b.record.games ? "" : " none"}" title="${esc(recordTitle(b.record))}">${esc(recordShort(b.record))}</span>` : "");

export function card(b, selected, esc) {
  return `<button type="button" class="bot-card" data-bot="${esc(b.id)}" aria-pressed="${b.id === selected}" style="--bot:${esc(b.color)}">
      ${avatar(b, esc, 44)}
      <span class="bot-meta"><span class="bot-name"><b>${esc(b.name)}</b><span class="bot-rating" title="Approximate rating">${b.rating}</span></span>
        <span class="bot-title">${esc(b.title)}</span><span class="bot-tag">${esc(b.tagline)}</span>${recordSpan(b, esc)}</span>
    </button>`;
}

// The built-ins, then your bots (each with a small menu: edit, export, delete), then the dashed "Create a bot" card.
export function picker(bots, selected, esc) {
  const items = bots.map((b) => (b.custom
    ? `<div class="bot-slot">${card(b, selected, esc)}<button type="button" class="bot-more" data-more="${esc(b.id)}" aria-haspopup="true" aria-expanded="false" aria-label="More for ${esc(b.name)}" title="Edit, export or delete">⋯</button></div>`
    : card(b, selected, esc)));
  items.push(`<a class="bot-new" href="#/bot/new"><span class="bot-new-plus" aria-hidden="true">+</span><span class="bot-meta"><b>Create a bot</b><span class="bot-tag">Describe a character: it plays your way and talks while it plays.</span></span></a>`);
  return `<div class="bot-grid" role="group" aria-label="Choose a bot">${items.join("")}</div>`;
}

// The menu on one of your bots. Delete takes two steps (no browser dialog): "Delete for good" or "Keep it".
export function cardMenu(btn, bot, { api, esc, toast, onDeleted }) {
  const slot = btn.closest(".bot-slot");
  const open = slot.querySelector(".share-pop");
  if (open) { open._close(); return; }
  const pop = document.createElement("div");
  pop.className = "share-pop bot-pop";
  pop.setAttribute("role", "group");
  pop.setAttribute("aria-label", `${bot.name}: edit, export or delete`);
  pop.innerHTML = `<a class="share-item" href="#/bot/${encodeURIComponent(bot.id)}">Edit</a>
    <a class="share-item" href="/api/bots/${encodeURIComponent(bot.id)}/export?download=1" download>Export as a file</a>
    <button type="button" class="share-item bot-del">Delete…</button>`;
  slot.appendChild(pop);
  if (slot.getBoundingClientRect().bottom + pop.offsetHeight + 12 > innerHeight && slot.getBoundingClientRect().top > pop.offsetHeight + 12) pop.classList.add("up");
  btn.setAttribute("aria-expanded", "true");
  const close = (focus = true) => {
    pop.remove();
    btn.setAttribute("aria-expanded", "false");
    document.removeEventListener("pointerdown", outside, true);
    document.removeEventListener("keydown", onEsc, true);
    if (focus) btn.focus();
  };
  pop._close = close;
  const outside = (e) => { if (!slot.contains(e.target)) close(false); };
  const onEsc = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); } };
  document.addEventListener("pointerdown", outside, true);
  document.addEventListener("keydown", onEsc, true);
  pop.querySelectorAll("a").forEach((a) => (a.onclick = () => setTimeout(() => close(false), 0)));
  pop.querySelector(".bot-del").onclick = () => {
    pop.innerHTML = `<p class="small">Delete ${esc(bot.name)}? Games you played against it stay.</p>
      <div class="row bot-pop-row"><button type="button" class="danger">Delete for good</button><button type="button" class="ghost">Keep it</button></div>`;
    const [del, keep] = pop.querySelectorAll("button");
    keep.onclick = () => close();
    del.onclick = async () => {
      del.disabled = true;
      try {
        await api(`/api/bots/${encodeURIComponent(bot.id)}`, { method: "DELETE" });
        close(false);
        toast(`${bot.name} deleted.`);
        onDeleted(bot.id);
      } catch (e) { del.disabled = false; toast(e.message); }
    };
    keep.focus();
  };
  pop.querySelector(".share-item").focus();
}

export function chatPanel(bot, esc) {
  return `<section class="bot-chat" style="--bot:${esc(bot.color)}" aria-label="Chat with ${esc(bot.name)}">
    <header class="bot-chat-head">${avatar(bot, esc, 40)}<div><b>${esc(bot.name)}</b><span class="small">${esc(bot.title)}${bot.title ? " · " : ""}about ${bot.rating}</span>
      <span class="small bot-chat-rec" id="bc-record"></span></div>
      <span class="bot-offline small" id="bc-offline" hidden>offline lines</span></header>
    <div class="bot-msgs" id="bc-msgs" aria-live="polite"></div>
    <div class="bot-typing small" id="bc-typing" hidden></div>
    <form class="bot-input" id="bc-form"><input id="bc-in" maxlength="500" autocomplete="off" aria-label="Message to ${esc(bot.name)}" placeholder="Say something to ${esc(bot.name)}…">
      <button class="primary" id="bc-send">Send</button></form>
  </section>`;
}

export function bubbles(chat, esc) {
  if (!chat.length) return `<p class="small bot-empty">Start a game and say hello.</p>`;
  return chat.map((m) => `<div class="bot-msg ${m.who === "you" ? "you" : "bot"}">${esc(m.text)}</div>`).join("");
}

// Win probability for `color` ("w" or "b") from a /api/play state: Stockfish's when there is one, else Pawn's.
export const wpFor = (s, color) => {
  const w = s.sf_wp_white ?? s.pawn_wp_white ?? 0.5;
  return color === "w" ? w : 1 - w;
};

function pieceAt(fen, square) {
  const rows = fen.split(" ")[0].split("/");
  const file = square.charCodeAt(0) - 97, rank = +square[1];
  let col = 0;
  for (const ch of rows[8 - rank] || "") {
    if (/\d/.test(ch)) col += +ch;
    else if (col++ === file) return ch;
  }
  return null;
}

// What a pair of moves (yours, then the bot's) was worth talking about. Returns [{event, urgent}] in priority order;
// urgent events skip the rate limit.
export function moveEvents(before, mine, theirs, userColor, rng = Math.random) {
  const botColor = userColor === "w" ? "b" : "w";
  const out = [];
  const youSan = mine.san[mine.san.length - 1] || "";
  const youBefore = wpFor(before, userColor), youAfter = wpFor(mine, userColor);
  const youDelta = youAfter - youBefore;
  if (youDelta <= -BLUNDER) out.push({ event: "user_blunder", urgent: true });
  if (theirs) {
    const botSan = theirs.san[theirs.san.length - 1] || "";
    const botDelta = wpFor(theirs, botColor) - wpFor(mine, botColor);
    const to = (theirs.moves[theirs.moves.length - 1] || "").slice(2, 4);
    if (botDelta <= -BLUNDER) out.push({ event: "bot_blunder", urgent: true });
    if (botSan.includes("x") && to && QUEEN_OR_ROOK.test(pieceAt(mine.fen, to) || "")) out.push({ event: "capture" });
    if (botSan.includes("+")) out.push({ event: "check_given" });
    if (youSan.includes("+")) out.push({ event: "check_received" });
    if (botDelta >= BLUNDER) out.push({ event: "bot_good" });
    const flips = (youBefore < 0.5) !== (youAfter < 0.5);
    if (Math.abs(youDelta) <= 0.02 && (/[x+]/.test(youSan) || flips)) out.push({ event: "user_good" });
    if (!/[x+#]/.test(botSan) && !/[x+#]/.test(youSan) && rng() < IDLE_CHANCE) out.push({ event: "idle" });
  } else if (youSan.includes("+")) out.push({ event: "check_received" });
  return out;
}

export function endEvent(result, userColor, resigned) {
  if (resigned) return "resign";
  if (result === "1/2-1/2") return "draw";
  const botWon = (result === "1-0") === (userColor === "b");
  return botWon ? "win" : "loss";
}
