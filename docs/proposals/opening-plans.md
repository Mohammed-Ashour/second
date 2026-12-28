# Opening plans proposal

Explored December 28, 2026 against Second v0.3.1. The application feature is not implemented. v0.3.1 itself was deployed separately and `second doctor` reports Ready.

## Recommendation

Use one plan mode on the lesson board. Start with authored plans; allow an AI draft for an imported chapter when requested. A direct teacher shortcut remains useful for follow-up questions but does not provide reusable plan graphics on its own.

Open [the interactive prototype](opening-plan.html). Select steps, switch to Black's counterplay, return to Variations, or choose New PGN import. The Teacher connected toggle demonstrates the offline state. No model calls occur in the prototype.

The visual thesis is the existing walnut board and brass Study interface, with the board carrying the explanation. The content sequence is the chapter goal, a small set of strategic steps, opponent counterplay and a clear return to the lesson. Interaction uses a selected-step highlight, a short text transition and a reversible switch between line and plan views; reduced-motion preferences are respected.

## What the Opus reviews found

- The strategic material already exists in built-in `summary`, `ideas` and chapter notes, but the general ideas are in a collapsed block away from the board.
- The teacher already offers a plan question and replayable `show_board` diagrams. Its checker and viewer expect concrete move lines, not White-only or Black-only manoeuvres.
- Imported PGN comments survive. Study authors' arrows and circles are stripped today; statistics-based repertoires generally have no plan prose.
- Lesson state includes both chapter/ply and a personal exploration path. A plan must restore all of them, rather than calling a reset that loses the variation.
- Plans need a chapter and anchor, not just a position. The same position can appear in different chapters with different teaching goals.
- Checking the legality or evaluation of a sample continuation does not certify the explanation as strategically correct.

## Suggested delivery order

1. Plan-mode shell, differentiated schematic graphics and two reviewed pilot chapters: Italian for White and a Caro-Kann chapter for Black. Preserve the current lesson state and keep plan hints out of recall.
2. Offline notes fallback for imports and preservation of author arrows/circles with explicit source labels. Do not infer strategy from move-frequency data.
3. Structured AI drafts for the open chapter, with validation, preview/Keep, usage limits, source labels and content-based reuse. No automatic batch generation on import.
4. More authored plans, optional checked example lines and explicit plan sharing/export.

## Italian example

The main-line anchor is the real chapter position after 10.Nbd2. The piece placement was reconstructed from the lesson moves using python-chess.

- **Keep the centre solid:** d3 and Re1 support e4, the king is castled and f1 is available.
- **Bring the knight to g3:** d2 → f1 → g3 over several turns, watching f5 and h5. Black's intervening moves are not predicted.
- **Prepare d4:** the central break is a goal, not an instruction to play it regardless of the opponent's move.
- **Counterplay:** Black may develop with …Be6/…Re8 and seek …d5. Reassess when the centre changes.

The mockup uses static pieces, dashed routes and square rings. It does not claim that a pictured route is an immediately legal continuation or an engine-certified plan. Generated-plan content in the import view is an illustrative draft state.

## Validation performed

The deployed server reports Second 0.3.1 and an active service. The standalone HTML was previewed at 728px and 390px widths without console errors. Browser interaction checks cover step changes, side changes, restoration of the lesson view, import fallback, teacher-offline state and illustrative draft/Keep actions. These checks cover the proposal only, not a production integration.

See [AgDR-0009](../agdr/AgDR-0009-opening-plans.md) for the proposed data and integration decision.
