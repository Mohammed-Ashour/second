// pi extension for Pawn Coach's teacher: one tool that asks the app's Stockfish about a line.
// The app starts pi with COACH_URL, COACH_TOKEN and COACH_CHAT set; the tool calls back into the app.
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";

export default function (pi: ExtensionAPI) {
  pi.registerTool({
    name: "stockfish",
    label: "Stockfish",
    description:
      "Check a line with Stockfish. Give moves in SAN starting from the position on the board (the latest position you were shown); " +
      "an empty list analyses that position itself. Returns whether every move is legal, the board after the line, " +
      "the evaluation, Stockfish's best continuations and any loose pieces. Call it before you claim anything concrete " +
      "about a move or variation that isn't already in the Stockfish data you were given.",
    parameters: Type.Object({
      moves: Type.Array(Type.String(), { description: "SAN moves from the current board position, e.g. [\"Nxe5\", \"dxe5\", \"Qd5\"]" }),
    }),
    async execute(_id, params, signal) {
      const r = await fetch(`${process.env.COACH_URL}/api/teacher/tool`, {
        method: "POST",
        headers: { "content-type": "application/json", "x-coach-token": process.env.COACH_TOKEN ?? "" },
        body: JSON.stringify({ chat: process.env.COACH_CHAT, moves: params.moves ?? [] }),
        signal,
      });
      const text = r.ok ? ((await r.json()) as { text: string }).text : `The engine check failed: HTTP ${r.status}`;
      return { content: [{ type: "text", text }], details: {} };
    },
  });
}
