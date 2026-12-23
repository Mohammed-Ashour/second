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

// The engines (Pawn, Stockfish) sit in the picker next to the bots: a drawn mark instead of a portrait.
const ENGINE_MARKS = {
  pawn: `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 3.2a3.3 3.3 0 0 0-2 5.95c-1.1.6-1.8 1.5-1.8 2.6h7.6c0-1.1-.7-2-1.8-2.6A3.3 3.3 0 0 0 12 3.2ZM9.4 12.9c-.1 2.3-1.1 4.1-2.6 5.4h10.4c-1.5-1.3-2.5-3.1-2.6-5.4ZM5.6 19.4h12.8V21H5.6Z"/></svg>`,
  sf: `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="M3 12c2.6-4.2 7.6-5.6 11.6-3L20 5.5v13L14.6 15C10.6 17.6 5.6 16.2 3 12Z"/><path d="M7.5 11.2v.1"/></svg>`,
};
export function engineAvatar(key, size = 40) {
  return `<span class="bot-av engine-av" style="--bot:var(--accent);--size:${size}px" aria-hidden="true">${ENGINE_MARKS[key] || ""}</span>`;
}
export function engineCard(e, selected, esc) {
  const rec = e.record ? `<span class="bot-rec${e.record.games ? "" : " none"}" title="${esc(recordTitle(e.record))}">${esc(recordShort(e.record))}</span>` : "";
  return `<button type="button" class="bot-card engine" data-opp="${esc(e.key)}" aria-pressed="${!!selected}" style="--bot:var(--accent)">
      ${engineAvatar(e.key, 44)}
      <span class="bot-meta"><span class="bot-name"><b>${esc(e.name)}</b><span class="bot-rating">${esc(e.rating)}</span></span>
        <span class="bot-title">${esc(e.title)}</span><span class="bot-tag">${esc(e.about)}</span>${rec}</span>
    </button>`;
}

// The built-ins, then your bots (each with a small menu: edit, export, delete), then the dashed "Create a bot" card,
// then anything else the page adds (the engines on the Play page).
export function picker(bots, selected, esc, extra = "") {
  const items = bots.map((b) => (b.custom
    ? `<div class="bot-slot">${card(b, selected, esc)}<button type="button" class="bot-more" data-more="${esc(b.id)}" aria-haspopup="true" aria-expanded="false" aria-label="More for ${esc(b.name)}" title="Edit, export or delete">⋯</button></div>`
    : card(b, selected, esc)));
  items.push(`<a class="bot-new" href="#/bot/new"><span class="bot-new-plus" aria-hidden="true">+</span><span class="bot-meta"><b>Create a bot</b><span class="bot-tag">Describe a character: it plays your way and talks while it plays.</span></span></a>`);
  return `<div class="bot-grid" role="group" aria-label="Choose a bot">${items.join("")}${extra}</div>`;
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
  // Fixed to the viewport, so a picker that scrolls sideways (and so clips its overflow) can't cut the menu off.
  const place = () => {
    const at = btn.getBoundingClientRect();
    pop.style.left = `${Math.max(8, Math.min(at.right - pop.offsetWidth, innerWidth - pop.offsetWidth - 8))}px`;
    pop.style.top = `${at.bottom + 4 + pop.offsetHeight + 8 > innerHeight && at.top > pop.offsetHeight + 12 ? at.top - pop.offsetHeight - 4 : at.bottom + 4}px`;
  };
  Object.assign(pop.style, { position: "fixed", right: "auto", bottom: "auto" });
  place();
  btn.setAttribute("aria-expanded", "true");
  const onScroll = (e) => { if (!pop.contains(e.target)) place(); }; // follow the card when the strip or page scrolls
  const close = (focus = true) => {
    pop.remove();
    btn.setAttribute("aria-expanded", "false");
    document.removeEventListener("pointerdown", outside, true);
    document.removeEventListener("keydown", onEsc, true);
    document.removeEventListener("scroll", onScroll, true);
    if (focus) btn.focus();
  };
  document.addEventListener("scroll", onScroll, true);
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
