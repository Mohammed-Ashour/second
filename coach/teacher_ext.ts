// pi extension for Pawn Coach's teacher: tools that call back into the app's Stockfish.
// The app starts pi with COACH_URL, COACH_TOKEN and COACH_CHAT set.
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";

async function call(body: Record<string, unknown>, signal?: AbortSignal): Promise<string> {
  const r = await fetch(`${process.env.COACH_URL}/api/teacher/tool`, {
    method: "POST",
    headers: { "content-type": "application/json", "x-coach-token": process.env.COACH_TOKEN ?? "" },
    body: JSON.stringify({ chat: process.env.COACH_CHAT, ...body }),
    signal,
  });
  return r.ok ? ((await r.json()) as { text: string }).text : `The app's tool failed: HTTP ${r.status}`;
}

const start = {
  fen: Type.Optional(Type.String({ description: "Start from this position (FEN) instead of the current board" })),
  back: Type.Optional(
    Type.Integer({ minimum: 1, description: "Start this many half-moves before the current position, in the game so far (1 = before the last move)" }),
  ),
};

export default function (pi: ExtensionAPI) {
  pi.registerTool({
    name: "stockfish",
    label: "Stockfish",
    description:
      "Check a line with Stockfish. Give moves in SAN; by default they start from the position on the board (the latest " +
      "position you were shown). Use `back` to start from an earlier position of the game, or `fen` for any other position. " +
      "An empty move list analyses the starting position itself. Returns whether every move is legal, the board after the " +
      "line, the evaluation, Stockfish's best continuations and any loose pieces. Call it before you claim anything concrete " +
      "about a move or variation that isn't already in the Stockfish data you were given.",
    parameters: Type.Object({
      moves: Type.Array(Type.String(), { description: "SAN moves, e.g. [\"Nxe5\", \"dxe5\", \"Qd5\"]" }),
      ...start,
    }),
    async execute(_id, params, signal) {
      const text = await call({ moves: params.moves ?? [], fen: params.fen, back: params.back }, signal);
      return { content: [{ type: "text", text }], details: {} };
    },
  });
  pi.registerTool({
    name: "show_board",
    label: "Show a board",
    description:
      "Show the player a small board they can step through: a line (SAN moves) from the current board, from an earlier " +
      "position (`back`) or from any `fen`. An empty move list shows the position itself. Returns a marker like " +
      "[diagram 1]: put it on its own line in your answer where the board should appear. Use it for the lines that matter most.",
    parameters: Type.Object({
      moves: Type.Array(Type.String(), { description: "SAN moves to step through, e.g. [\"Nxe5\", \"dxe5\", \"Qd5\"]" }),
      caption: Type.String({ description: "A short caption, e.g. \"What 18...Nxe5 keeps\"" }),
      ...start,
    }),
    async execute(_id, params, signal) {
      const text = await call({ moves: params.moves ?? [], fen: params.fen, back: params.back, caption: params.caption ?? "", show: true }, signal);
      return { content: [{ type: "text", text }], details: {} };
    },
  });
}
