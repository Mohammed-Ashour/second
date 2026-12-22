// Bots on the Play page: the character picker, the chat panel and the game events that make a bot speak.
// The server picks the moves (/api/play with level "bot:<id>") and writes the lines (/api/bots/say); this module
// only renders them and decides when a line is due. Lines never block a move: requests are fire-and-forget.

const QUEEN_OR_ROOK = /[qrQR]/;
export const IDLE_CHANCE = 0.12;
const BLUNDER = 0.15;

// A portrait over an initial on the bot's colour: when the SVG is missing the image is dropped and the initial shows.
export function avatar(bot, esc, size = 40) {
  return `<span class="bot-av" style="--bot:${esc(bot.color)};--size:${size}px" aria-hidden="true"><span>${esc(bot.name.slice(0, 1))}</span>` +
    `<img src="/static/bots/${esc(bot.portrait)}" alt="" width="${size}" height="${size}"></span>`;
}

// Missing portraits: error events don't bubble, so listen in the capture phase on the container.
export function dropBrokenPortraits(el) {
  el.addEventListener("error", (e) => { if (e.target.matches?.(".bot-av img")) e.target.remove(); }, true);
}

export function picker(bots, selected, esc) {
  if (!bots.length) return `<p class="small">No bots found. Check coach/data/bots.json.</p>`;
  return `<div class="bot-grid" role="group" aria-label="Choose a bot">${bots.map((b) => `
    <button type="button" class="bot-card" data-bot="${esc(b.id)}" aria-pressed="${b.id === selected}" style="--bot:${esc(b.color)}">
      ${avatar(b, esc, 44)}
      <span class="bot-meta"><span class="bot-name"><b>${esc(b.name)}</b><span class="bot-rating" title="Approximate rating">${b.rating}</span></span>
        <span class="bot-title">${esc(b.title)}</span><span class="bot-tag">${esc(b.tagline)}</span></span>
    </button>`).join("")}</div>`;
}

export function chatPanel(bot, esc) {
  return `<section class="bot-chat" style="--bot:${esc(bot.color)}" aria-label="Chat with ${esc(bot.name)}">
    <header class="bot-chat-head">${avatar(bot, esc, 40)}<div><b>${esc(bot.name)}</b><span class="small">${esc(bot.title)}${bot.title ? " · " : ""}about ${bot.rating}</span></div>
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
