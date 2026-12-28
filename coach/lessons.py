"""Opening lessons: short, sound repertoires for White and for Black, with the idea behind each key move.

Each lesson has chapters; a chapter is one main line in SAN plus notes keyed by move label
("3.Bc4", "3...Bc5"). Every line is checked for legality by the tests and was checked with Stockfish
(no move for the lesson's side gives up more than a few percent). Adding a chapter to your repertoire
creates a saved line, so it trains move by move and joins the spaced-repetition queue.

The lessons are chosen for club players: principled development and plans, not long theory.
"""

from __future__ import annotations

import json
import sqlite3
from functools import lru_cache

import chess

LESSONS: list[dict] = [
    # ------------------------------------------------------------------ White
    {
        "id": "italian",
        "side": "w",
        "tags": ["Open game", "Low theory"],
        "title": "Italian Game",
        "summary": "1.e4 e5 2.Nf3 Nc6 3.Bc4: fast development, castle, then build the centre with c3 and d3 or d4. Calm, plan-based and hard to go wrong in.",
        "ideas": [
            "Develop knights before bishops, castle early, and connect your rooks.",
            "The bishop on c4 eyes f7, the weakest square in Black's camp before castling.",
            "The slow plan c3, d3, Re1, Nbd2-f1-g3 keeps everything protected and prepares d4 later.",
            "Don't move the same piece twice in the opening without a reason.",
        ],
        "chapters": [
            {
                "title": "Main line: 3...Bc5 and the slow plan",
                "moves": "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 d6 O-O O-O Re1 a6 Bb3 Ba7 h3 h6 Nbd2",
                "notes": {
                    "1.e4": "Take the centre and open lines for your queen and light-squared bishop.",
                    "2.Nf3": "Develop with a threat: the knight attacks e5.",
                    "3.Bc4": "The Italian bishop: it points at f7.",
                    "1...e5": "Black matches your centre. Nf3 attacks e5 and prepares to bring the bishop to c4.",
                    "2...Nc6": "The knight defends e5. Bc4 now puts pressure on f7.",
                    "3...Bc5": "The bishop eyes f2 but leaves e4 alone. You have time for c3 to prepare d4.",
                    "4.c3": "Prepares d4 and gives the bishop a retreat to c2 or b3.",
                    "5.d3": "The quiet version: protect e4 first. You can still play d4 later.",
                    "6.O-O": "King safety first. Now the rook can come to e1.",
                    "7.Re1": "Supports e4 and prepares d4.",
                    "8.Bb3": "Step back before ...b5 or ...Na5 can gain time against the bishop.",
                    "9.h3": "Stops ...Bg4 pinning your knight to the queen.",
                    "10.Nbd2": "The knight heads to f1 and g3, where it watches f5 and h5. Then think about d4.",
                },
            },
            {
                "title": "Two Knights: 3...Nf6",
                "moves": "e4 e5 Nf3 Nc6 Bc4 Nf6 d3 Be7 O-O O-O Re1 d6 c3 Na5 Bb5 a6 Ba4 b5 Bc2",
                "notes": {
                    "3...Nf6": "The knight attacks e4. Play d3 to protect it before you spend a tempo on c3.",
                    "4.d3": "Protect e4 calmly. 4.Ng5 is the sharp try, but it gives Black easy play if you don't know it well.",
                    "7.c3": "Same plan as the main line: c3, then d4 when you're ready.",
                    "8.Bb5": "When ...Na5 hits your bishop, keep it: Bb5 then Ba4 and Bc2.",
                    "10.Bc2": "The bishop is safe on c2 and still aims at the kingside. Next comes Nbd2-f1.",
                },
            },
            {
                "title": "Black plays 2...d6 (Philidor)",
                "moves": "e4 e5 Nf3 d6 d4 exd4 Nxd4 Nf6 Nc3 Be7 Be2 O-O O-O Re8 Bf4",
                "notes": {
                    "2...d6": "Passive: Black protects e5 with a pawn and blocks the f8 bishop.",
                    "3.d4": "Against a passive setup, take the centre at once.",
                    "4.Nxd4": "Your knight is strong in the centre and you have more space.",
                    "5.Nc3": "Protect e4 and develop.",
                    "8.Bf4": "Every piece is developed. Aim for Qd2 and Rad1 against the d6 pawn.",
                },
            },
            {
                "title": "Black plays 2...Nf6 (Petrov)",
                "moves": "e4 e5 Nf3 Nf6 Nxe5 d6 Nf3 Nxe4 d4 d5 Bd3 Bd6 O-O O-O c4",
                "notes": {
                    "2...Nf6": "Black attacks e4 instead of defending e5. Take on e5 before developing your bishop.",
                    "3.Nxe5": "Take the pawn. Black must not take back straight away.",
                    "3...d6": "Correct. If 3...Nxe4?? 4.Qe2! and after 4...Nf6?? 5.Nc6+ wins the queen with a discovered attack.",
                    "4.Nf3": "Retreat; the knight can't stay on e5.",
                    "6.Bd3": "Develop with a threat to the e4 knight.",
                    "8.c4": "Attack the d5 pawn that holds Black's knight on e4.",
                },
            },
        ],
    },
    {
        "id": "e4-others",
        "side": "w",
        "tags": ["Low theory"],
        "title": "1.e4 against everything else",
        "summary": "Simple, sound answers to the Scandinavian, French, Caro-Kann, Sicilian and Pirc, so 1.e4 never leaves you guessing.",
        "ideas": [
            "When Black attacks e4 with ...d5, either take (Scandinavian) or push past with e5 (French, Caro-Kann).",
            "A pawn on e5 gains space and kicks the f6 knight; support it with d4, c3 and Nf3.",
            "Against the Sicilian, 2.c3 prepares d4 so you can take back with a pawn and keep a big centre.",
        ],
        "chapters": [
            {
                "title": "Scandinavian: 1...d5",
                "moves": "e4 d5 exd5 Qxd5 Nc3 Qa5 d4 Nf6 Nf3 c6 Bc4 Bf5 Bd2 e6 Qe2",
                "notes": {
                    "2.exd5": "Always take. Moving past it or protecting e4 gives Black a free centre.",
                    "3.Nc3": "Develop with tempo: the queen has to move again.",
                    "4.d4": "Take the centre while Black's queen is out early.",
                    "7.Bd2": "Unpins the c3 knight; ideas like Nd5 now hit the queen.",
                    "8.Qe2": "Connect and prepare O-O-O or Ne5 with a quick attack.",
                },
            },
            {
                "title": "French: 1...e6, the Advance",
                "moves": "e4 e6 d4 d5 e5 c5 c3 Nc6 Nf3 Qb6 a3",
                "notes": {
                    "1...e6": "Black prepares ...d5. Take space with d4, then meet ...d5 with e5 to close the centre.",
                    "2.d4": "The two pawns control the centre. When Black challenges e4 with ...d5, advance it to e5.",
                    "3.e5": "Gain space and take f6 away from Black's knight.",
                    "4.c3": "Black attacks d4 with ...c5; c3 holds it with a pawn.",
                    "5.Nf3": "Another defender of d4 and e5.",
                    "6.a3": "Prepares b4 to gain space on the queenside and keeps d4 protected. Then Bd3, O-O and play on the kingside.",
                },
            },
            {
                "title": "Caro-Kann: 1...c6, the Advance",
                "moves": "e4 c6 d4 d5 e5 Bf5 Nf3 e6 Be2 c5 Be3",
                "notes": {
                    "1...c6": "Black prepares ...d5 while keeping the c8 bishop free. Play d4 and expect ...Bf5 after you advance e5.",
                    "3.e5": "Space, like against the French. Black's bishop gets out first, but your centre is stable.",
                    "4.Nf3": "Develop and castle quickly; no need to chase the bishop yet.",
                    "5.Be2": "Calm and safe. Castling comes next.",
                    "6.Be3": "Protect d4 against ...c5 and keep pieces developing. Next O-O and c3 or Nbd2.",
                },
            },
            {
                "title": "Sicilian: 1...c5, the Alapin 2.c3",
                "moves": "e4 c5 c3 d5 exd5 Qxd5 d4 Nf6 Nf3 e6 Be2 Nc6 O-O",
                "notes": {
                    "2.c3": "Prepares d4 so you can answer ...cxd4 with cxd4 and a full centre. No long Sicilian theory needed.",
                    "3.exd5": "Take; Black's queen comes out early.",
                    "4.d4": "Build the centre. Black's queen in the middle can be hit later by Nc3, gaining time.",
                    "7.O-O": "Castle and play c4, Nc3 or Be3 next. You have the freer game.",
                },
            },
            {
                "title": "Pirc and Modern: 1...d6 or 1...g6",
                "moves": "e4 d6 d4 Nf6 Nc3 g6 Be3 Bg7 Qd2 c6 f3",
                "notes": {
                    "2.d4": "Black gives you the centre; take it with two pawns.",
                    "4.Be3": "The plan is Be3, Qd2, f3 and O-O-O.",
                    "5.Qd2": "Prepares Bh6 to trade Black's best piece, the g7 bishop.",
                    "6.f3": "Protects e4 and keeps Black's knights off g4. Then O-O-O and a pawn storm with g4 and h4.",
                },
            },
        ],
    },
    {
        "id": "nf3-london",
        "side": "w",
        "tags": ["System", "Solid", "Low theory"],
        "title": "1.Nf3 and the London setup",
        "summary": "You open 1.Nf3 a lot. This turns it into one easy system (d4, Bf4, e3, c3, Bd3, Nbd2) that works against almost anything, and takes the free pawn when Black plays 1...e5.",
        "ideas": [
            "Same setup against almost everything: d4, Bf4, e3, c3, Bd3, Nbd2, O-O.",
            "Get the dark-squared bishop out to f4 before playing e3, or it gets locked in.",
            "If Black puts a pawn on e5 for free, take it: 1.Nf3 e5? 2.Nxe5.",
        ],
        "chapters": [
            {
                "title": "Against 1...d5",
                "moves": "Nf3 d5 d4 Nf6 Bf4 e6 e3 c5 c3 Nc6 Nbd2 Bd6 Bg3 O-O Bd3",
                "notes": {
                    "2.d4": "Claim the centre; now it's a London.",
                    "3.Bf4": "The bishop comes out before e3.",
                    "4.e3": "Supports d4 and opens the f1 bishop.",
                    "5.c3": "Black hits d4 with ...c5; c3 keeps a solid pawn chain.",
                    "7.Bg3": "Against ...Bd6, keep your bishop with Bg3 rather than trading it for nothing.",
                    "8.Bd3": "Everything is developed. Castle next, then think about Ne5 and f4.",
                },
            },
            {
                "title": "Against 1...e5: take it",
                "moves": "Nf3 e5 Nxe5 Nc6 Nxc6 dxc6 d3 Bc5 e3",
                "notes": {
                    "2.Nxe5": "The pawn is simply free. Don't let Black off with a quiet move like d3 or d4.",
                    "3.Nxc6": "Trade the knight before ...Qe7 or ...d6 drives it away with tempo.",
                    "4.d3": "Keep things solid: Black has quick development for the pawn, so don't open lines.",
                    "5.e3": "Blunts the c5 bishop's pressure on f2. Develop the f1 bishop and castle. You're a clean pawn up.",
                },
            },
            {
                "title": "Against 1...Nf6",
                "moves": "Nf3 Nf6 d4 g6 Bf4 Bg7 e3 O-O Be2 d6 h3",
                "notes": {
                    "2.d4": "Same plan: centre first.",
                    "3.Bf4": "The London bishop again.",
                    "5.Be2": "Against the fianchetto, a modest Be2 is fine: castle and play c3 or c4.",
                    "6.h3": "Gives the f4 bishop a retreat to h2 against ...Nh5 or ...e5 ideas.",
                },
            },
            {
                "title": "Against 1...Nc6",
                "moves": "Nf3 Nc6 d4 d5 Bf4 Nf6 e3 e6 Bd3 Be7 Nbd2 O-O c3",
                "notes": {
                    "2.d4": "Take the centre; the c6 knight blocks Black's c-pawn.",
                    "5.Bd3": "Best square: aims at h7.",
                    "7.c3": "The full London setup. Castle next; Ne5 and Qf3 or Qc2 are natural plans.",
                },
            },
        ],
    },
    {
        "id": "colle",
        "side": "w",
        "tags": ["System", "Solid", "Low theory"],
        "title": "Colle System",
        "summary": "1.d4, Nf3, e3, Bd3, c3, Nbd2 and castle: the same quiet setup every game, then one plan, the e4 break, that opens the centre when your pieces are ready.",
        "ideas": [
            "The setup is d4, Nf3, e3, Bd3, c3, Nbd2, O-O. Play it in roughly that order whatever Black does.",
            "The plan is e3-e4. Prepare it with Nbd2, Qe2 or Re1. When it lands, your pieces spring to life.",
            "The d3 bishop is your attacking piece, aimed at h7. Keep it unless Black offers a good trade.",
            "If Black develops the c8 bishop early (...Bf5, ...Bg4), the quiet Colle has less bite: hit b7 with Qb3 or switch to c4.",
        ],
        "chapters": [
            {
                "title": "Main line: the e4 break",
                "moves": "d4 d5 Nf3 Nf6 e3 e6 Bd3 c5 c3 Nc6 Nbd2 Bd6 O-O O-O dxc5 Bxc5 e4 Qc7 Qe2",
                "notes": {
                    "1.d4": "The Colle starts like any queen's pawn opening.",
                    "1...d5": "Black controls e4 with a pawn. Develop Nf3 and build up to the e4 break with e3 and Bd3.",
                    "3.e3": "The Colle move: solid, opens the f1 bishop. The c1 bishop stays home for now.",
                    "4.Bd3": "The bishop's best square: it aims at h7.",
                    "5.c3": "Answer ...c5 with c3 so d4 stays protected by a pawn.",
                    "6.Nbd2": "Supports the e4 push. That's why the knight goes to d2, not c3.",
                    "7.O-O": "King safe; now the centre can open.",
                    "8.dxc5": "Clear d4 first, so that after e4 your pieces have open lines.",
                    "9.e4": "The key break. If ...dxe4, Nxe4 trades Black's best defender and your pieces flood in.",
                    "10.Qe2": "Protects e4 and connects your rooks. Next Re1 or e5, kicking the f6 knight away from the king.",
                },
            },
            {
                "title": "Black plays 3...Bf5",
                "moves": "d4 d5 Nf3 Nf6 e3 Bf5 Bd3 e6 Bxf5 exf5 Qd3 Qc8 c4",
                "notes": {
                    "3...Bf5": "Black brings the bishop out before ...e6, the best way to meet the Colle.",
                    "4.Bd3": "Challenge it: Black's bishop was the piece that would have stopped your attack.",
                    "5.Bxf5": "Take, leaving Black with doubled f-pawns.",
                    "6.Qd3": "Hits f5. Next Qb5+ would also hit b7, so Black has to cover both.",
                    "7.c4": "Open the position against Black's loose pawns. Nc3 and O-O follow.",
                },
            },
            {
                "title": "Black plays 3...Bg4",
                "moves": "d4 d5 Nf3 Nf6 e3 Bg4 c4 e6 Nc3 Nbd7 Qb3",
                "notes": {
                    "3...Bg4": "The bishop pins your knight and has left b7 undefended.",
                    "4.c4": "Against an early bishop, switch to a Queen's Gambit style with c4.",
                    "6.Qb3": "Hits b7, which the bishop no longer defends. Black has to spend time on it.",
                },
            },
            {
                "title": "Against a King's Indian setup",
                "moves": "d4 Nf6 Nf3 g6 e3 Bg7 Bd3 O-O O-O d6 c3 Nbd7 Nbd2 e5 e4",
                "notes": {
                    "1...Nf6": "Black keeps the d-pawn flexible. Play Nf3 and watch for ...g6 instead of assuming ...d5.",
                    "2...g6": "Black fianchettoes: the d3 bishop has less to aim at, so plan for the centre.",
                    "4.Bd3": "Same setup. It still supports e4.",
                    "6.c3": "A solid centre that blunts the g7 bishop.",
                    "8.e4": "Push e4 even after ...e5. Now you have a share of the centre and easy development.",
                },
            },
        ],
    },
    # ------------------------------------------------------------------ Black
    {
        "id": "e5-vs-e4",
        "side": "b",
        "tags": ["Open game", "Solid"],
        "title": "1...e5 against 1.e4",
        "summary": "The classical reply you already play. Develop, castle and contest the centre against the Italian, Ruy Lopez, Scotch, Four Knights and King's Gambit.",
        "ideas": [
            "Answer Nf3 with ...Nc6, protecting e5 and developing at the same time.",
            "Get your king's bishop out (to c5, b4 or e7) and castle before starting anything.",
            "The freeing break is ...d5: when you can play it safely, you're fully equal.",
            "Don't play ...g6 in these open positions; it weakens f6 and h6 and loses time.",
        ],
        "chapters": [
            {
                "title": "Italian: 3.Bc4 Bc5 with the slow c3 and d3",
                "moves": "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 d6 O-O O-O Re1 a6 Bb3 Ba7",
                "notes": {
                    "1.e4": "White opens the bishop’s diagonal and controls d5. Answer with ...e5 to contest d4.",
                    "2...Nc6": "Develop and protect e5.",
                    "3...Bc5": "Mirror White: the bishop aims at f2.",
                    "4...Nf6": "Develop and hit e4.",
                    "5...d6": "Solid: protects e5 and opens your c8 bishop.",
                    "6...O-O": "Castle before anything sharp happens.",
                    "7...a6": "Gives the c5 bishop a retreat to a7, so d4 or b4 won't win time against it.",
                    "8...Ba7": "Safe on a7 and still aims at f2. Plans: ...Be6, ...Re8 and ...h6.",
                },
            },
            {
                "title": "Italian with 5.d4",
                "moves": "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d4 exd4 cxd4 Bb4+ Bd2 Bxd2+ Nbxd2 d5 exd5 Nxd5",
                "notes": {
                    "5...exd4": "Take: White wants a big centre, so challenge it straight away.",
                    "6...Bb4+": "Check, so you don't lose time to d5.",
                    "7...Bxd2+": "Trade and then strike in the centre.",
                    "8...d5": "The key move: break up White's centre before it rolls forward.",
                    "9...Nxd5": "Your knight is strong on d5 and White has an isolated d-pawn. Castle next.",
                },
            },
            {
                "title": "Ruy Lopez: 3.Bb5",
                "moves": "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6 c3 O-O h3 Bb7",
                "notes": {
                    "3...a6": "Ask the bishop. If 4.Bxc6 dxc6 5.Nxe5?, 5...Qd4! wins the pawn back with a good game.",
                    "4...Nf6": "Develop and hit e4.",
                    "5...Be7": "Solid: prepares castling and keeps e5 safe.",
                    "6...b5": "Now Re1 protects e4, so Nxe5 is a real threat. Push the bishop away first.",
                    "7...d6": "Locks in e5 for good; then castle.",
                    "8...O-O": "Your king is safe.",
                    "9...Bb7": "The bishop joins the pressure on e4. Next ...Re8 and ...Bf8, or ...Na5 and ...c5 on the queenside.",
                },
            },
            {
                "title": "Scotch: 3.d4",
                "moves": "e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Bc5 Be3 Qf6 c3 Nge7 Bc4 Ne5",
                "notes": {
                    "3...exd4": "You have to take: the e5 pawn is attacked twice.",
                    "4...Bc5": "Develop with a threat to the d4 knight.",
                    "5...Qf6": "Adds a third attacker on d4 and eyes f2.",
                    "6...Nge7": "Not ...Nf6, which blocks your queen.",
                    "7...Ne5": "Hits the c4 bishop and heads for g4 or d3. Castle next.",
                },
            },
            {
                "title": "Four Knights: 2.Nc3",
                "moves": "e4 e5 Nc3 Nf6 Nf3 Nc6 Bb5 Bb4 O-O O-O d3 d6",
                "notes": {
                    "2...Nf6": "Develop and hit e4.",
                    "3...Nc6": "Protect e5 and develop. Avoid ...g6 here: in an open position it loses time and weakens your king.",
                    "4...Bb4": "Copying White is fine here: it pins the c3 knight and you can castle.",
                    "6...d6": "Solid and symmetrical. Watch for Bg5 pins; ...Bxc3 and ...Qe7 are typical answers.",
                },
            },
            {
                "title": "King's Gambit: 2.f4",
                "moves": "e4 e5 f4 exf4 Nf3 d5 exd5 Nf6 Bc4 Nxd5 O-O Be7",
                "notes": {
                    "2...exf4": "Take the gambit pawn; it's safe if you develop fast.",
                    "3...d5": "Strike back in the centre instead of trying to hold the pawn with ...g5.",
                    "4...Nf6": "Develop with tempo; you'll take back on d5 with the knight.",
                    "6...Be7": "Castle next. Your extra f4 pawn is a bonus; development comes first.",
                },
            },
        ],
    },
    {
        "id": "nf6-vs-d4",
        "side": "b",
        "tags": ["Closed game", "Solid"],
        "title": "1...Nf6 and ...d5 against 1.d4",
        "summary": "You already answer 1.d4 with 1...Nf6. Follow it with ...e6 and ...d5 for a solid Queen's Gambit Declined setup, and a simple plan against the London.",
        "ideas": [
            "Set up with ...Nf6, ...e6, ...d5, ...Be7 and castle. The move order rarely matters.",
            "Your light-squared bishop is the problem piece in the QGD; ...b6 and ...Bb7 solve it.",
            "Against the London, strike with ...c5 and develop ...Nc6, ...Bd6 to trade White's good bishop.",
        ],
        "chapters": [
            {
                "title": "Queen's Gambit Declined: 2.c4",
                "moves": "d4 Nf6 c4 e6 Nc3 d5 Bg5 Be7 e3 O-O Nf3 h6 Bh4 b6",
                "notes": {
                    "1.d4": "White controls e5. Develop ...Nf6 to stop an immediate e4 and keep your central pawns flexible.",
                    "2...e6": "Prepares ...d5 and opens the f8 bishop.",
                    "3...d5": "The classical centre.",
                    "4...Be7": "Unpins the knight; you're ready to castle.",
                    "5...O-O": "King safety first.",
                    "6...h6": "Ask the bishop whether it wants to trade.",
                    "7...b6": "Prepares ...Bb7, so your light-squared bishop gets a good diagonal.",
                },
            },
            {
                "title": "Against the London: 2.Bf4",
                "moves": "d4 Nf6 Bf4 d5 e3 c5 c3 Nc6 Nd2 e6 Ngf3 Bd6 Bg3 O-O Bd3 Qe7",
                "notes": {
                    "2...d5": "Take your share of the centre.",
                    "3...c5": "The active answer: pressure on d4.",
                    "4...Nc6": "More pressure on d4.",
                    "6...Bd6": "Offer to trade off White's best piece, the f4 bishop.",
                    "7...O-O": "Castle first.",
                    "8...Qe7": "Prepares ...e5, the freeing break: once it's in, every Black piece has a good square.",
                },
            },
            {
                "title": "2.Nf3 and 3.c4",
                "moves": "d4 Nf6 Nf3 e6 c4 d5 Nc3 Be7 Bf4 O-O e3 c5",
                "notes": {
                    "3.c4": "White wants to expand with Nc3 and e4. Occupy d5 now, supported by your e6 pawn.",
                    "2...e6": "Same setup, whatever White's move order.",
                    "4...Be7": "Develop and castle.",
                    "5...O-O": "King safety first.",
                    "6...c5": "With the king safe, hit the centre. Then ...Nc6 and develop the c8 bishop.",
                },
            },
        ],
    },
    {
        "id": "vs-colle",
        "side": "b",
        "tags": ["Closed game", "Solid"],
        "title": "Against the Colle System",
        "summary": "White plays d4, Nf3, e3 and Bd3, then breaks with e4. The antidote: get your light-squared bishop out before you play ...e6, or meet the e4 break with ...c5 and good piece play.",
        "ideas": [
            "The Colle's attacking piece is the d3 bishop. Trade it off with ...Bf5, or get your bishop out before ...e6.",
            "Once your bishop is out, ...e6 and ...c6 give a rock-solid position with no bad pieces.",
            "If you've already played ...e6, use ...c5 and ...Nc6, and meet White's e4 with ...Qc7 and ...Bd6.",
        ],
        "chapters": [
            {
                "title": "Bishop out first: 3...Bf5",
                "moves": "d4 Nf6 Nf3 d5 e3 Bf5 Bd3 e6 Bxf5 exf5 Qd3 Qc8 c4 c6",
                "notes": {
                    "2...d5": "Same start as your 1.d4 setup.",
                    "3...Bf5": "The key move: the bishop goes out before ...e6 locks it in.",
                    "4...e6": "Now ...e6 is fine: your bishop is outside the pawn chain.",
                    "5...exf5": "Doubled pawns, but they control e4, White's key square.",
                    "6...Qc8": "Protects f5 and b7 at once.",
                    "7...c6": "Rock solid. Develop with ...Nbd7, ...Bd6 or ...Be7, and castle.",
                },
            },
            {
                "title": "White switches to 4.c4",
                "moves": "d4 Nf6 Nf3 d5 e3 Bf5 c4 e6 Nc3 c6 Qb3 Qb6",
                "notes": {
                    "4...e6": "Same idea: the bishop is already out, so the pawn chain is no problem.",
                    "5...c6": "The Slav-style triangle. d5 is solid.",
                    "6...Qb6": "Meet Qb3 with Qb6. If White trades on b6, take back with the a-pawn and use the open a-file.",
                },
            },
            {
                "title": "The classical Colle with ...e6 and ...c5",
                "moves": "d4 Nf6 Nf3 e6 e3 c5 Bd3 d5 c3 Nc6 Nbd2 Bd6 O-O O-O dxc5 Bxc5 e4 Qc7 Qe2 Bd6",
                "notes": {
                    "3...c5": "With ...e6 played, hit the centre with ...c5 at once.",
                    "5...Nc6": "More pressure on d4.",
                    "6...Bd6": "Active: it eyes h2 and controls e5.",
                    "9...Qc7": "White pushed e4. Your queen eyes e5 and h2.",
                    "10...Bd6": "Back to d6, so after e5 or exd5 your pieces aim at the kingside. ...Ng4 and ...e5 ideas follow.",
                },
            },
        ],
    },
    {
        "id": "pirc",
        "side": "b",
        "tags": ["Hypermodern", "Fianchetto", "Sharp"],
        "title": "Pirc Defence: 1...d6",
        "summary": "You play 1...d6 against 1.e4 often. Here's how to play it properly: ...Nf6, ...g6, ...Bg7, castle, then hit back at the centre with ...c6 and ...b5, or ...e5.",
        "ideas": [
            "You let White build a centre, then attack it with pawns: ...e5 or ...c5, or ...c6 and ...b5.",
            "The g7 bishop is your best piece. Don't trade it lightly.",
            "Against Be3, Qd2 and O-O-O, attack on the queenside quickly with ...c6 and ...b5.",
        ],
        "chapters": [
            {
                "title": "Classical: 4.Nf3",
                "moves": "e4 d6 d4 Nf6 Nc3 g6 Nf3 Bg7 Be2 O-O O-O c6 a4 Nbd7",
                "notes": {
                    "4.Nf3": "White reinforces d4 rather than pushing f4. Finish the fianchetto with ...Bg7 and castle.",
                    "2...Nf6": "Develop and attack e4, so White's pawn on e4 needs protecting.",
                    "3...g6": "The fianchetto: the bishop on g7 aims at d4 and the long diagonal.",
                    "5...O-O": "Castle before playing in the centre.",
                    "6...c6": "Prepares ...b5 or ...Qc7 and ...e5.",
                    "7...Nbd7": "Support the ...e5 break. White's a4 stopped ...b5.",
                },
            },
            {
                "title": "The 150 Attack: 4.Be3 and Qd2",
                "moves": "e4 d6 d4 Nf6 Nc3 g6 Be3 c6 Qd2 b5 f3 Nbd7",
                "notes": {
                    "4...c6": "White plans Bh6, O-O-O and a kingside attack. Start the queenside play at once.",
                    "5...b5": "Gain space and get ready for ...b4, kicking the c3 knight.",
                    "6...Nbd7": "Develop and prepare ...e5. Delay castling kingside until you know where White's king goes.",
                },
            },
        ],
    },
    {
        "id": "sicilian",
        "side": "b",
        "tags": ["Sharp", "Theory-heavy"],
        "title": "Sicilian: Najdorf and White's sidelines",
        "summary": "The fighting answer to 1.e4: an unbalanced game with winning chances for Black. The main line is the Najdorf (2.Nf3 d6 and 5...a6), with simple answers to White's sidelines.",
        "ideas": [
            "You trade your c-pawn for White's d-pawn: two centre pawns against one, and the half-open c-file for your rooks.",
            "In the Najdorf, ...e5 grabs space. The price is the d5 hole, so keep pieces aimed at d5 (...Be6, ...Nbd7-f6).",
            "When White castles long, race: ...b5, ...Rc8 and ...b4 against the king. Don't wait.",
            "Against the sidelines (2.c3, the 2.d4 c3 gambit, 3.Bb5+, 2.Nc3 and f4) just develop calmly; you're fine.",
        ],
        "chapters": [
            {
                "title": "Najdorf: 6.Be3, the English Attack",
                "moves": "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be3 e5 Nb3 Be6 f3 Be7 Qd2 O-O O-O-O Nbd7",
                "notes": {
                    "1...c5": "Fight for d4 from the side, without copying White.",
                    "2...d6": "Covers e5 and opens the c8 bishop. It also gets you ready for ...Nf6 without e5 kicking it.",
                    "3...cxd4": "The deal of the Sicilian: a wing pawn for a centre pawn.",
                    "4...Nf6": "Hit e4, so White has to spend a move on Nc3.",
                    "5...a6": "The Najdorf. Keeps White's pieces off b5 and prepares ...e5 or ...b5.",
                    "6...e5": "Kick the knight and take space. d5 is now a hole, so you must keep control of it.",
                    "7...Be6": "Covers d5 and prepares ...d5 itself, which would free your whole position.",
                    "9...O-O": "White is going to castle long, so get your king safe first.",
                    "10...Nbd7": "The plan: ...b5, ...Rc8 and ...b4 at White's king, or ...d5 when it works. White's attack is g4-g5, so be quick.",
                },
            },
            {
                "title": "Najdorf: 6.Be2, the quiet line",
                "moves": "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be2 e5 Nb3 Be7 O-O O-O Be3 Be6",
                "notes": {
                    "6...e5": "Against a quiet setup, take space at once.",
                    "7...Be7": "Develop and castle. No rush here.",
                    "8...O-O": "King safe.",
                    "9...Be6": "Next ...Nbd7, ...Qc7 and ...Rc8. Aim for ...d5: once it's in, the d5 hole is gone and your position is great.",
                },
            },
            {
                "title": "Najdorf: 6.Bg5, the sharp line",
                "moves": "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Bg5 e6 f4 Be7 Qf3 Qc7 O-O-O Nbd7",
                "notes": {
                    "6...e6": "Against the pin, ...e6 is the solid answer: it covers d5 and opens the way for ...Be7.",
                    "7...Be7": "Unpin the knight.",
                    "8...Qc7": "The queen goes to the c-file, where your counterplay will be.",
                    "9...Nbd7": "Then ...b5 and ...Bb7. Keep the king in the centre for now: castling into White's pawn storm is dangerous.",
                },
            },
            {
                "title": "Moscow: 3.Bb5+",
                "moves": "e4 c5 Nf3 d6 Bb5+ Bd7 Bxd7+ Qxd7 O-O Nc6 c3 Nf6 Re1 e6 d4 cxd4 cxd4 d5 e5 Ne4",
                "notes": {
                    "3...Bd7": "Block the check and offer a trade.",
                    "4...Qxd7": "Take back with the queen so the b8 knight can still go to c6.",
                    "5...Nc6": "Develop and watch d4.",
                    "7...e6": "Prepares ...d5.",
                    "9...d5": "Strike in the centre. It looks like a French, but your usual bad bishop is already traded off.",
                    "10...Ne4": "A great outpost that White can't easily kick. Next ...Be7 and castle.",
                },
            },
            {
                "title": "Alapin: 2.c3",
                "moves": "e4 c5 c3 d5 exd5 Qxd5 d4 Nf6 Nf3 e6 Be2 Nc6 O-O cxd4 cxd4 Be7 Nc3 Qd6",
                "notes": {
                    "2...d5": "White's c3 wants to build a big centre with d4. Hit e4 at once.",
                    "3...Qxd5": "The queen is safe in the centre: c3 took the knight's square, so it can't come at you yet.",
                    "4...Nf6": "Develop. ...e6 and ...Nc6 follow.",
                    "7...cxd4": "Now White has an isolated d-pawn.",
                    "8...Be7": "Develop and castle next.",
                    "9...Qd6": "Out of the knight's reach. Next ...O-O and ...Rd8: blockade the d-pawn and attack it.",
                },
            },
            {
                "title": "Smith-Morra Gambit: 2.d4 cxd4 3.c3",
                "moves": "e4 c5 d4 cxd4 c3 dxc3 Nxc3 Nc6 Nf3 d6 Bc4 e6 O-O Nf6 Qe2 Be7 Rd1 e5",
                "notes": {
                    "2.d4": "Exchange your c-pawn for a central pawn. If White offers c3 next, expect quick development in return.",
                    "3...dxc3": "Take the pawn. White gets quick development for it, so the rest is about developing safely.",
                    "4...Nc6": "Develop and cover d4 and e5.",
                    "5...d6": "Close the d-file before White's rook gets there.",
                    "6...e6": "Shuts the c4 bishop out of f7.",
                    "7...Nf6": "Develop; ...Be7 and ...O-O next.",
                    "9...e5": "Takes away e5 and d4 from White's pieces. Then ...O-O and you're simply a pawn up.",
                },
            },
            {
                "title": "Closed and Grand Prix: 2.Nc3 and f4",
                "moves": "e4 c5 Nc3 d6 f4 Nc6 Nf3 g6 Bc4 Bg7 O-O e6 d3 Nge7",
                "notes": {
                    "2...d6": "Flexible: you can still go back into an Open Sicilian if White plays d4.",
                    "4...g6": "The g7 bishop is strong against these f4 setups.",
                    "6...e6": "Blunts the c4 bishop and covers d5 and f5.",
                    "7...Nge7": "Then ...O-O and ...d5. If White pushes f5, ...d5 or ...exf5 is your answer.",
                },
            },
        ],
    },
    {
        "id": "sicilian-e6",
        "side": "b",
        "tags": ["Flexible", "Low theory"],
        "title": "Sicilian: Kan and Taimanov (2...e6)",
        "summary": "2...e6 keeps your setup flexible: ...a6 and ...Qc7 (Kan), or ...Nc6 and ...Qc7 (Taimanov). Fewer forcing lines to learn than the Najdorf, and the same queenside counterplay.",
        "ideas": [
            "...e6 controls d5 for good, so you never get the Najdorf's d5 hole.",
            "The queen goes to c7, watching e5 and the c-file. ...b5 and ...Bb7 hit e4.",
            "Against c4 (the Maroczy setup), switch to a hedgehog: ...d6, ...b6, ...Be7, castle, then wait for ...b5 or ...d5.",
            "The 2.c3, 2.d4 c3 and 2.Nc3 sidelines are in the Najdorf lesson; the same ideas work here.",
        ],
        "chapters": [
            {
                "title": "Kan: 5.Bd3",
                "moves": "e4 c5 Nf3 e6 d4 cxd4 Nxd4 a6 Bd3 Nf6 O-O Qc7 Qe2 d6 c4 g6 Nc3 Bg7",
                "notes": {
                    "2...e6": "The flexible move: covers d5 and opens the f8 bishop.",
                    "3...cxd4": "Trade a wing pawn for a centre pawn.",
                    "4...a6": "The Kan. Keeps the knight off b5 and gets ready for ...b5.",
                    "5...Nf6": "Develop with pressure on e4.",
                    "6...Qc7": "The Kan queen: covers e5 and watches the c-file.",
                    "7...d6": "Stops e5 for good.",
                    "8...g6": "Against c4, fianchetto: the g7 bishop hits the long diagonal where White's pawns are weak.",
                    "9...Bg7": "Then ...O-O and ...Nc6 or ...Nbd7. You're solid and ready for ...b5.",
                },
            },
            {
                "title": "Kan: 5.Nc3",
                "moves": "e4 c5 Nf3 e6 d4 cxd4 Nxd4 a6 Nc3 Qc7 Bd3 Nf6 O-O Bc5 Nb3 Be7 f4 d6",
                "notes": {
                    "5...Qc7": "Queen out first, so Bf4 or e5 never comes with tempo.",
                    "6...Nf6": "Develop.",
                    "7...Bc5": "Develop actively and chase the d4 knight back.",
                    "8...Be7": "The bishop steps back; the knight on b3 is worse than it was on d4.",
                    "9...d6": "Stops e5 and makes a Scheveningen centre. Next ...Nbd7, ...b6, ...Bb7 and castle.",
                },
            },
            {
                "title": "Kan: 5.c4, the Maroczy setup",
                "moves": "e4 c5 Nf3 e6 d4 cxd4 Nxd4 a6 c4 Nf6 Nc3 Bb4 Bd3 Nc6 Nxc6 dxc6 O-O e5",
                "notes": {
                    "5...Nf6": "Hit e4.",
                    "6...Bb4": "Pin the defender of e4. It's awkward for White.",
                    "7...Nc6": "Develop and challenge the d4 knight.",
                    "8...dxc6": "Take back towards the centre: the d-file opens and your queen can trade.",
                    "9...e5": "Stops e5 and fixes White's centre. Next ...Bc5, ...O-O and ...Qe7: a comfortable game.",
                },
            },
            {
                "title": "Taimanov: 6.Be3 and long castling",
                "moves": "e4 c5 Nf3 e6 d4 cxd4 Nxd4 Nc6 Nc3 Qc7 Be3 a6 Qd2 Nf6 O-O-O Bb4 f3 Ne5",
                "notes": {
                    "4...Nc6": "The Taimanov: the knight comes first and challenges d4.",
                    "5...Qc7": "Covers e5 and the c-file.",
                    "6...a6": "Keeps White's knights off b5.",
                    "7...Nf6": "Develop.",
                    "8...Bb4": "Pin the c3 knight, which defends e4 and White's king.",
                    "9...Ne5": "Heading for c4 to hit the queen and the e3 bishop. Next ...b5 and the race is on.",
                },
            },
            {
                "title": "Taimanov: 5.Nb5, the hedgehog",
                "moves": "e4 c5 Nf3 e6 d4 cxd4 Nxd4 Nc6 Nb5 d6 c4 Nf6 N1c3 a6 Na3 Be7 Be2 O-O O-O b6",
                "notes": {
                    "5...d6": "Stops Nd6+ for good.",
                    "6...Nf6": "Develop with pressure on e4.",
                    "7...a6": "Sends the b5 knight to a3, a poor square.",
                    "8...Be7": "Develop and castle.",
                    "9...O-O": "King safe.",
                    "10...b6": "The hedgehog: ...Bb7, ...Qc7, ...Rac8 and wait. When White overreaches, break with ...b5 or ...d5.",
                },
            },
            {
                "title": "King's Indian Attack: 3.d3",
                "moves": "e4 c5 Nf3 e6 d3 Nc6 g3 d5 Nbd2 Nf6 Bg2 Be7 O-O O-O Re1 Qc7 e5 Nd7",
                "notes": {
                    "3...Nc6": "Develop. White is in no hurry, so neither are you.",
                    "4...d5": "Take the centre while White doesn't fight for it.",
                    "5...Nf6": "Develop.",
                    "6...Be7": "Develop and castle.",
                    "7...O-O": "King safe.",
                    "8...Qc7": "Hits e5 before White can push there with tempo.",
                    "9...Nd7": "Pressure on e5. Your plan is ...b5-b4 on the queenside; White attacks your king, so be quick.",
                },
            },
        ],
    },
    {
        "id": "sicilian-dragon",
        "side": "b",
        "tags": ["Sharp", "Fianchetto", "Theory-heavy"],
        "title": "Sicilian: Accelerated Dragon and Dragon",
        "summary": "Put your bishop on g7, aimed down the long diagonal at White's queenside. The Accelerated Dragon (2...Nc6 and 4...g6) can play ...d5 in one go; the Dragon (2...d6 and 5...g6) is the sharpest line in the Sicilian.",
        "ideas": [
            "The g7 bishop is your best piece. Don't trade it lightly, and don't block it.",
            "In the Accelerated Dragon, ...d5 in one move frees your game. Look for it every move.",
            "Against the Maroczy bind (c4), don't try to break at once: trade a pair of knights, put the queen on a5 and the rooks on c8, then play ...b5 or ...f5.",
            "Against long castling, attack with ...Rc8, ...Ne5-c4 and the exchange sacrifice ...Rxc3.",
        ],
        "chapters": [
            {
                "title": "Accelerated Dragon: 5.Nc3",
                "moves": "e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 g6 Nc3 Bg7 Be3 Nf6 Bc4 O-O Bb3 d6 f3 Bd7 Qd2 Nxd4 Bxd4 b5",
                "notes": {
                    "2...Nc6": "Develop and watch d4.",
                    "3...cxd4": "The usual Sicilian trade.",
                    "4...g6": "The Accelerated Dragon: the bishop goes to g7 before ...d6.",
                    "5...Bg7": "Your best piece, aiming at d4 and beyond.",
                    "6...Nf6": "Develop, ready to castle.",
                    "7...O-O": "Castle now: if White goes for the Yugoslav, you still haven't played ...d6, so ...d5 stays possible.",
                    "8...d6": "With the bishop on b3, ...d5 doesn't work yet, so go back to Dragon lines.",
                    "9...Bd7": "Prepares ...Rc8 and ...Qa5.",
                    "10...Nxd4": "Trade knights to bring White's bishop to d4.",
                    "11...b5": "The point: ...b5-b4 and ...a5-a4 hit the c3 knight and the b3 bishop.",
                },
            },
            {
                "title": "The Maroczy bind: 5.c4",
                "moves": "e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 g6 c4 Nf6 Nc3 d6 Be2 Nxd4 Qxd4 Bg7 Be3 O-O Qd2 Be6 O-O Qa5 Rac1 Rfc8 b3 a6",
                "notes": {
                    "5...Nf6": "Hit e4.",
                    "6...d6": "Calm: White's pawns on c4 and e4 stop ...d5, so set up first.",
                    "7...Nxd4": "Trade a pair of knights. You have less space, so trades help you.",
                    "8...Bg7": "The bishop hits the queen on d4.",
                    "9...O-O": "King safe.",
                    "10...Be6": "Hits the c4 pawn.",
                    "11...Qa5": "The queen eyes a2, c3 and the queenside.",
                    "12...Rfc8": "Rooks on the c-file, aimed at c4.",
                    "13...a6": "Prepares ...b5 to break the bind.",
                },
            },
            {
                "title": "Rossolimo: 3.Bb5",
                "moves": "e4 c5 Nf3 Nc6 Bb5 g6 O-O Bg7 Re1 Nf6 c3 O-O d4 cxd4 cxd4 d5 e5 Ne4",
                "notes": {
                    "3...g6": "Same plan as always: the bishop goes to g7.",
                    "4...Bg7": "Your bishop covers the long diagonal.",
                    "5...Nf6": "Hit e4.",
                    "6...O-O": "King safe.",
                    "7...cxd4": "Trade before White builds a big centre.",
                    "8...d5": "Hit the centre at once.",
                    "9...Ne4": "A strong outpost. Next ...Bg4 or ...Bf5, and your g7 bishop waits for the centre to open.",
                },
            },
            {
                "title": "Dragon: Yugoslav Attack with 9.Bc4",
                "moves": "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 g6 Be3 Bg7 f3 O-O Qd2 Nc6 Bc4 Bd7 O-O-O Rc8 Bb3 Nxd4 Bxd4 b5",
                "notes": {
                    "5...g6": "The Dragon: the pawns on d6, e7, f7, g6 and h7 look like the dragon constellation.",
                    "6...Bg7": "Your best piece.",
                    "7...O-O": "Castle; the race starts soon.",
                    "8...Nc6": "Develop and challenge d4.",
                    "9...Bd7": "Prepares ...Rc8.",
                    "10...Rc8": "The rook takes the c-file, aiming at c3 and the king behind it.",
                    "11...Nxd4": "Trade knights to bring White's bishop to d4.",
                    "12...b5": "Attack at once: ...a5-a4 and ...b4 hit the b3 bishop and the c3 knight. Keep ...Rxc3, the exchange sacrifice, in mind: it wrecks White's king cover.",
                },
            },
            {
                "title": "Dragon: Yugoslav Attack with 9.O-O-O",
                "moves": "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 g6 Be3 Bg7 f3 O-O Qd2 Nc6 O-O-O d5 exd5 Nxd5 Nxc6 bxc6 Bd4 Bxd4 Qxd4 Qb6",
                "notes": {
                    "9...d5": "The modern answer: hit the centre before White's attack gets going.",
                    "10...Nxd5": "Take back; the queen on d2 now faces your queen on the d-file.",
                    "11...bxc6": "The b-file opens for your rook.",
                    "12...Bxd4": "Trade the bishops.",
                    "13...Qb6": "Offer the queen trade. Without queens White has no attack, and your open b-file gives you an easy game.",
                },
            },
        ],
    },
    {
        "id": "sicilian-open",
        "side": "b",
        "tags": ["Sharp", "Theory-heavy"],
        "title": "Sicilian: Sveshnikov, Classical and Scheveningen",
        "summary": "The other big Open Sicilians: the Sveshnikov (...e5 with the knights on c6 and f6), the Classical (...d6 and ...Nc6) and the Scheveningen (...d6 and ...e6).",
        "ideas": [
            "Sveshnikov: you accept a hole on d5 and a weak d6 pawn for active pieces and the two bishops. ...f5 is your key break.",
            "Classical: ...Nc6 and ...d6. Against Bg5 and long castling, ...a6, ...Bd7 and ...b5, and attack fast.",
            "Scheveningen: the small centre with ...d6 and ...e6 is hard to break. Against g4, hit back in the centre with ...d5 or ...e5.",
        ],
        "chapters": [
            {
                "title": "Sveshnikov: 9.Bxf6",
                "moves": "e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 Nf6 Nc3 e5 Ndb5 d6 Bg5 a6 Na3 b5 Bxf6 gxf6 Nd5 f5",
                "notes": {
                    "4...Nf6": "Hit e4 first, so White must play Nc3.",
                    "5...e5": "The Sveshnikov: kick the knight and take the centre.",
                    "6...d6": "Stops Nd6+.",
                    "7...a6": "Chase the knight to a3, where it's offside.",
                    "8...b5": "Takes c4 from the a3 knight and threatens ...b4.",
                    "9...gxf6": "Your pawns are broken, but you get the two bishops and the open g-file.",
                    "10...f5": "The key break: hit e4 and open the long diagonal for your bishops.",
                },
            },
            {
                "title": "Sveshnikov: 9.Nd5",
                "moves": "e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 Nf6 Nc3 e5 Ndb5 d6 Bg5 a6 Na3 b5 Nd5 Be7 Bxf6 Bxf6 c3 O-O Nc2 Bg5",
                "notes": {
                    "9...Be7": "Develop calmly and cover the f6 knight.",
                    "10...Bxf6": "Take back with the bishop: no broken pawns this time.",
                    "11...O-O": "King safe.",
                    "12...Bg5": "Your bad bishop becomes a good one outside the pawn chain. Next ...a5, ...Rb8 and ...b4, or ...f5.",
                },
            },
            {
                "title": "Classical: 6.Bg5, the Richter-Rauzer",
                "moves": "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 Nc6 Bg5 e6 Qd2 a6 O-O-O Bd7 f4 b5",
                "notes": {
                    "5...Nc6": "The Classical: develop and challenge d4.",
                    "6...e6": "Covers d5 and stops Bxf6 from wrecking your pawns.",
                    "7...a6": "Prepares ...b5.",
                    "8...Bd7": "Develop and support ...b5.",
                    "9...b5": "Attack at once. Next ...b4, ...Qa5 or ...Qb6. Your king can stay in the centre for now.",
                },
            },
            {
                "title": "Classical: 6.Bc4, the Sozin",
                "moves": "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 Nc6 Bc4 Qb6 Nb3 e6 O-O Be7 Be3 Qc7 f4 a6",
                "notes": {
                    "6...Qb6": "Hits the d4 knight and b2, so the knight has to leave the centre.",
                    "7...e6": "Blunts the c4 bishop.",
                    "8...Be7": "Develop.",
                    "9...Qc7": "The queen steps back, watching e5.",
                    "10...a6": "Next ...b5 hits the bishop. Castle when it's safe.",
                },
            },
            {
                "title": "Scheveningen: 6.Be2",
                "moves": "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 e6 Be2 Be7 O-O O-O f4 Nc6 Be3 a6 a4 Qc7",
                "notes": {
                    "5...e6": "The Scheveningen: a small, solid centre on d6 and e6.",
                    "6...Be7": "Develop.",
                    "7...O-O": "King safe.",
                    "8...Nc6": "Develop and challenge d4.",
                    "9...a6": "Keeps the knight off b5.",
                    "10...Qc7": "Then ...Re8 and ...Bf8, or ...Bd7 and ...Rac8. Wait for White to commit, then break with ...e5 or ...d5.",
                },
            },
            {
                "title": "Scheveningen: 6.g4, the Keres Attack",
                "moves": "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 e6 g4 h6 h4 Nc6 Rg1 d5",
                "notes": {
                    "6...h6": "Stops g5 kicking your knight.",
                    "7...Nc6": "Develop and challenge d4.",
                    "8...d5": "Meet an attack on the wing with a strike in the centre, while your king is still safe in the middle.",
                },
            },
        ],
    },
    {
        "id": "caro-kann",
        "side": "b",
        "tags": ["Solid", "Low theory"],
        "title": "Caro-Kann Defence: 1...c6",
        "summary": "A solid answer to 1.e4: ...c6 and ...d5, with your light-squared bishop out before ...e6. Few traps to learn, clear plans and good endgames.",
        "ideas": [
            "Bishop out first: ...Bf5 or ...Bg4, then ...e6. That's what makes it better than the French.",
            "Against the Advance, hit the chain with ...c5 and pressure e5 with your knights.",
            "In the Exchange and Panov lines, play against White's pawns: the minority attack with ...b5-b4, or blockade the isolated pawn on d5.",
        ],
        "chapters": [
            {
                "title": "Advance: 3.e5",
                "moves": "e4 c6 d4 d5 e5 Bf5 Nf3 e6 Be2 c5 Be3 cxd4 Nxd4 Ne7 O-O Nbc6",
                "notes": {
                    "1...c6": "Prepares ...d5 with a pawn behind it, so after exd5 you take back with the c-pawn.",
                    "2...d5": "Claim the centre.",
                    "3...Bf5": "Get the light bishop out before ...e6. That's the whole point of the Caro-Kann.",
                    "4...e6": "Now the pawn chain doesn't block your bishop.",
                    "5...c5": "Hit the chain at its base, d4.",
                    "7...Ne7": "f6 is taken by White's e5 pawn, so the knight goes via e7.",
                    "8...Nbc6": "Hit the d4 knight and the e5 pawn. Next, look to trade on d4 and bring the other knight to c6.",
                },
            },
            {
                "title": "Classical: 3.Nc3 dxe4",
                "moves": "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5 Ng3 Bg6 h4 h6 Nf3 Nd7 h5 Bh7 Bd3 Bxd3 Qxd3 e6 Bd2 Ngf6 O-O-O Be7",
                "notes": {
                    "3...dxe4": "Give up the centre for free, quick development.",
                    "4...Bf5": "Bishop out, hitting the knight.",
                    "5...Bg6": "Stays on the diagonal.",
                    "6...h6": "So the bishop has h7 when White plays h5.",
                    "7...Nd7": "Stops Ne5 hitting the bishop.",
                    "9...Bxd3": "Trade bishops. Afterwards you have no bad pieces left.",
                    "10...e6": "Solid. Then ...Ngf6 and ...Be7.",
                    "12...Be7": "Next castle, often queenside, and play ...Qc7 or ...c5. Your position is comfortable.",
                },
            },
            {
                "title": "Exchange: 3.exd5 cxd5 4.Bd3",
                "moves": "e4 c6 d4 d5 exd5 cxd5 Bd3 Nc6 c3 Nf6 Bf4 Bg4 Qb3 Qd7 Nd2 e6 Ngf3 Bxf3 Nxf3 Bd6",
                "notes": {
                    "3...cxd5": "Recapture with the c-pawn, so the structure is now symmetrical.",
                    "4...Nc6": "Develop with pressure on d4.",
                    "6...Bg4": "Bishop out before ...e6 again.",
                    "7...Qd7": "Calmly protects b7.",
                    "8...e6": "Now the chain is set, with your bishop outside it.",
                    "9...Bxf3": "Removes a defender of e5 and d4.",
                    "10...Bd6": "Trade off White's strong f4 bishop. Then castle and push ...b5-b4: the minority attack.",
                },
            },
            {
                "title": "Panov: 4.c4",
                "moves": "e4 c6 d4 d5 exd5 cxd5 c4 Nf6 Nc3 e6 Nf3 Be7 cxd5 Nxd5 Bd3 Nc6 O-O O-O",
                "notes": {
                    "4...Nf6": "Defends d5 and develops.",
                    "5...e6": "Solid: you'll play against an isolated d-pawn.",
                    "6...Be7": "Develop and castle.",
                    "7...Nxd5": "The knight blockades the square in front of the d-pawn.",
                    "8...Nc6": "More pressure on d4.",
                    "9...O-O": "Plan: ...Nf6, ...b6 and ...Bb7, keep a piece on d5 and trade pieces. The isolated pawn gets weaker as the board empties.",
                },
            },
            {
                "title": "Two Knights: 2.Nc3 and 3.Nf3",
                "moves": "e4 c6 Nc3 d5 Nf3 Bg4 h3 Bxf3 Qxf3 e6 d3 Nf6 Bd2 Nbd7",
                "notes": {
                    "2...d5": "Same idea as always.",
                    "3...Bg4": "Pin the knight that defends e4.",
                    "4...Bxf3": "Don't retreat: after ...Bh5, g4 chases the bishop around. Take, and play on the light squares.",
                    "5...e6": "Solid. Your pawns on c6, d5 and e6 hold the light squares.",
                    "6...Nf6": "Develop.",
                    "7...Nbd7": "Then ...Be7 or ...Bc5 and castle. White has the bishop pair but no targets.",
                },
            },
        ],
    },
    {
        "id": "bf5-system",
        "side": "b",
        "tags": ["System", "Solid", "Low theory"],
        "title": "The ...Bf5 system against 1.d4",
        "summary": "One setup against almost everything White plays after 1.d4: ...d5, ...Nf6, ...Bf5, ...e6 and ...c6, then ...Bd6 or ...Nbd7 and castle. Little to memorise: learn the setup and the plans, not move orders.",
        "ideas": [
            "Same five moves every game: ...d5, ...Nf6, ...Bf5, ...e6, ...c6. Your light-squared bishop gets out before ...e6, so you have no bad bishop.",
            "If White offers a bishop trade with Bd3, take it or let White take: either way White's best attacking piece is gone.",
            "Against c4, play ...c6 before ...Bf5 so d5 stays solid, and meet Qb3 with ...Qb6.",
            "Your breaks are ...c5 and ...e5. Play one once you've castled.",
        ],
        "chapters": [
            {
                "title": "Against the London: 2.Bf4",
                "moves": "d4 d5 Bf4 Nf6 e3 Bf5 Nf3 e6 Bd3 Bxd3 Qxd3 Bd6 Bxd6 Qxd6 O-O O-O",
                "notes": {
                    "1...d5": "Take your share of the centre.",
                    "2...Nf6": "Develop first; the bishop comes next.",
                    "3...Bf5": "The system move: out before ...e6.",
                    "4...e6": "Now the chain is set and your bishop is outside it.",
                    "5...Bxd3": "Trade off White's best attacking bishop.",
                    "6...Bd6": "Offer the other trade too. Fewer pieces, fewer tactics.",
                    "7...Qxd6": "Your queen is well placed on d6, watching e5.",
                    "8...O-O": "Castled and comfortable. Next ...Nbd7 or ...c5, and ...e5 when it works.",
                },
            },
            {
                "title": "Against the Colle: 2.Nf3 and e3",
                "moves": "d4 d5 Nf3 Nf6 e3 Bf5 Bd3 e6 Bxf5 exf5 c4 c6 Nc3 Be7 O-O dxc4 Nd2 O-O Nxc4 Nbd7",
                "notes": {
                    "2.Nf3": "White delays c4. Develop ...Nf6 and look for ...Bf5 before ...e6 shuts in your bishop.",
                    "3...Bf5": "Same setup. Against the Colle it takes away the d3 bishop's job.",
                    "4...e6": "Now ...e6, with the bishop already out.",
                    "5...exf5": "Doubled pawns, but they control e4, the square White needs for the e4 break.",
                    "6...c6": "Keeps d5 solid against c4.",
                    "7...Be7": "Not ...Bd6 here: c4-c5 would trap the bishop. On e7 it's safe.",
                    "8...dxc4": "Take on c4 now that White has castled: the knight needs two moves to win it back, and you use them to finish developing.",
                    "9...O-O": "King safe.",
                    "10...Nbd7": "Heading for b6 to hit the c4 knight. Then ...Ne4 on the square your f5 pawn controls, and ...Bd6 at White's king.",
                },
            },
            {
                "title": "Against the Queen's Gambit: 2.c4",
                "moves": "d4 d5 c4 c6 Nf3 Nf6 e3 Bf5 Nc3 e6 Be2 Nbd7 O-O Bd6",
                "notes": {
                    "2...c6": "Against c4, ...c6 first, so d5 is held by a pawn.",
                    "3...Nf6": "Develop.",
                    "4...Bf5": "The bishop comes out as usual.",
                    "5...e6": "Setup complete.",
                    "6...Nbd7": "Develop, and support ...e5 later.",
                    "7...Bd6": "Then castle. If White plays Nh4 to hunt your bishop, step back to g6; if Qb3, answer ...Qb6 or ...Qc7.",
                },
            },
            {
                "title": "Against the Trompowsky: 2.Bg5",
                "moves": "d4 d5 Bg5 h6 Bh4 c6 e3 Bf5 Nf3 Qb6 Qc1 Nd7 c4 Ngf6 Nc3 e6",
                "notes": {
                    "2...h6": "Ask the bishop at once: keep it or give it up.",
                    "3...c6": "Prepares ...Qb6 against b2 and keeps d5 solid.",
                    "4...Bf5": "Same setup.",
                    "5...Qb6": "Hit b2. It also gets the queen off d8: right now ...e6 would lose the queen to Bxd8, because the h4 bishop looks straight at it.",
                    "6...Nd7": "Develop, keeping f6 free for the other knight.",
                    "7...Ngf6": "Develop.",
                    "8...e6": "Now ...e6 is safe. Next ...Be7 and castle.",
                },
            },
        ],
    },
    {
        "id": "slav",
        "side": "b",
        "tags": ["Solid", "Closed game"],
        "title": "Slav Defence: 1...d5 2...c6",
        "summary": "The Caro-Kann's cousin against 1.d4 and 2.c4: hold d5 with ...c6 so your light-squared bishop can come out before ...e6.",
        "ideas": [
            "...c6 holds d5 without blocking the c8 bishop, unlike ...e6 in the Queen's Gambit Declined.",
            "Develop ...Bf5 (or ...Bg4) before ...e6, then ...Nbd7, ...Be7 or ...Bd6, and castle.",
            "Your pawn breaks are ...c5 and ...e5. Play one once you're developed.",
            "Watch b7 once your bishop has left c8: Qb3 is White's usual try. Often you can just offer the pawn.",
        ],
        "chapters": [
            {
                "title": "Main line: 4.Nc3 dxc4",
                "moves": "d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4 a4 Bf5 e3 e6 Bxc4 Bb4 O-O Nbd7 Qe2 O-O e4 Bg6",
                "notes": {
                    "1...d5": "Take your share of the centre.",
                    "2...c6": "The Slav: d5 is held with a pawn, and the c8 bishop's diagonal stays open.",
                    "3...Nf6": "Develop.",
                    "4...dxc4": "Take the pawn. White spends time winning it back; use that time to develop.",
                    "5...Bf5": "The bishop comes out. That's the Slav's main idea.",
                    "6...e6": "Now ...e6 is fine: your bishop is already outside.",
                    "7...Bb4": "Pin the knight, which makes White's e4 harder to play.",
                    "8...Nbd7": "Develop and get ready to castle.",
                    "9...O-O": "King safe.",
                    "10...Bg6": "The bishop steps back but stays active. Next ...Bh5 to pin, ...Qa5, or the ...e5 break.",
                },
            },
            {
                "title": "Slow Slav: 4.e3",
                "moves": "d4 d5 c4 c6 Nf3 Nf6 e3 Bf5 Nc3 e6 Nh4 Bg6 Nxg6 hxg6 Bd3 Nbd7",
                "notes": {
                    "4...Bf5": "Out before ...e6 locks it in.",
                    "5...e6": "Solid centre.",
                    "6...Bg6": "White hunts the bishop. Let it: the trade opens your h-file.",
                    "7...hxg6": "Take back towards the centre. Your rook on h8 now has an open file.",
                    "8...Nbd7": "Then ...Bd6 or ...Be7 and castle. White has the bishop pair, but you're very solid.",
                },
            },
            {
                "title": "Exchange: 3.cxd5",
                "moves": "d4 d5 c4 c6 cxd5 cxd5 Nc3 Nf6 Bf4 Nc6 e3 Bf5 Nf3 e6 Bb5 Nd7",
                "notes": {
                    "3...cxd5": "Symmetrical. White is only a move ahead; develop sensibly and you're equal.",
                    "4...Nf6": "Develop and defend d5.",
                    "5...Nc6": "Pressure on d4.",
                    "6...Bf5": "Bishop out before ...e6, as always.",
                    "7...e6": "The chain is set.",
                    "8...Nd7": "Clears the way for ...Be7 or ...Bb4. The Bb5 pin is harmless; ...Rc8 and castle next.",
                },
            },
            {
                "title": "The early Qb3: offer the b7 pawn",
                "moves": "d4 d5 c4 c6 Nc3 Nf6 e3 Bf5 cxd5 cxd5 Qb3 Nc6 Qxb7 Bd7",
                "notes": {
                    "3...Nf6": "Develop.",
                    "4...Bf5": "Bishop out, as always.",
                    "5...cxd5": "Symmetrical again.",
                    "6...Nc6": "Don't defend b7. Develop and offer it.",
                    "7...Bd7": "Threatens ...Rb8, chasing the queen around. Every move it makes gives you more time, and you're far ahead in development for the pawn.",
                },
            },
        ],
    },
]


def _label(board: chess.Board) -> str:
    n = board.fullmove_number
    return f"{n}." if board.turn == chess.WHITE else f"{n}..."


LESSON_BY_ID = {x["id"]: x for x in LESSONS}

# ------------------------------------------------------------------------------ lesson provider
# Built-in lessons above plus the repertoires you imported (coach/repertoire.py), as dicts of the same shape.
# User lessons have id "u<repertoire id>", "custom": True, "rep_id" and "source". They're read from SQLite once per
# database; anything that changes a repertoire calls invalidate(), and caches built from all_lessons() are keyed by
# cache_key().

_user_cache: dict[str, list[dict]] = {}
_generation = 0
def invalidate() -> None:
    global _generation
    _generation += 1
    _user_cache.clear()


def cache_key() -> tuple[str, int]:
    """Changes whenever the set of lessons can change: a different database or an edited repertoire."""
    from coach import db

    return str(db.DB_PATH), _generation


def user_lesson(rep: dict, chapters: list[dict]) -> dict:
    return {
        "id": f"u{rep['id']}",
        "rep_id": rep["id"],
        "custom": True,
        "source": rep["source"],
        "source_ref": rep.get("source_ref"),
        "side": rep["side"],
        "title": rep["title"],
        "summary": rep.get("summary") or "",
        "ideas": json.loads(rep.get("ideas") or "[]"),
        "tags": json.loads(rep.get("tags") or "[]"),
        "created_at": rep.get("created_at"),
        "chapters": [
            {
                "title": c["title"], "moves": c["moves"], "notes": json.loads(c.get("notes") or "{}"),
                "annotations": json.loads(c.get("annotations") or "[]"),  # the author's arrows and squares by ply
            }
            for c in chapters
        ],
    }


def user_lessons() -> list[dict]:
    from coach import db

    key = str(db.DB_PATH)
    if key in _user_cache:
        return _user_cache[key]
    gen = _generation
    out: list[dict] = []
    if db.DB_PATH.exists():  # never create a database just to list lessons
        try:
            reps = db.rows("SELECT * FROM repertoires ORDER BY id")
            chs = db.rows("SELECT * FROM rep_chapters ORDER BY rep_id, ord")
        except sqlite3.OperationalError:  # not migrated yet
            reps, chs = [], []
        by_rep: dict[int, list[dict]] = {}
        for c in chs:
            by_rep.setdefault(c["rep_id"], []).append(c)
        out = [user_lesson(r, by_rep.get(r["id"], [])) for r in reps if by_rep.get(r["id"])]
    if gen == _generation:
        _user_cache[key] = out
    return out


def all_lessons() -> list[dict]:
    return [*LESSONS, *user_lessons()]


def get_lesson(lesson_id: str) -> dict | None:
    if lesson_id in LESSON_BY_ID:
        return LESSON_BY_ID[lesson_id]
    if not lesson_id.startswith("u"):
        return None
    return next((x for x in user_lessons() if x["id"] == lesson_id), None)


@lru_cache(maxsize=2048)
def line_plies(moves: str, notes: tuple[tuple[str, str], ...]) -> tuple[dict, ...]:
    """Validated plies for a line of SAN moves from the start, with notes keyed by label ("3.Bc4", "3...Bc5")."""
    by_label = dict(notes)
    b = chess.Board()
    out = []
    for san in moves.split():
        label = _label(b) + san
        mv = b.parse_san(san)  # raises if the line is wrong
        out.append(
            {
                "fen": b.fen(),
                "epd": b.epd(),
                "uci": mv.uci(),
                "san": b.san(mv),
                "turn": "w" if b.turn == chess.WHITE else "b",
                "label": label,
                "note": by_label.get(label, ""),
                "legal": [m.uci() for m in b.legal_moves],
            }
        )
        b.push(mv)
    return tuple(out)


def plies_of(chapter: dict) -> tuple[dict, ...]:
    return line_plies(chapter["moves"], tuple(sorted(chapter["notes"].items())))


def chapter_plies(lesson_id: str, idx: int) -> tuple[dict, ...]:
    """Validated plies for a chapter: fen before, uci, san, note, turn, label. Cached by content, so an edited or
    re-imported repertoire never sees stale moves."""
    lesson = get_lesson(lesson_id)
    if lesson is None:
        raise KeyError(lesson_id)
    return plies_of(lesson["chapters"][idx])


def final_fen(lesson_id: str, idx: int) -> str:
    plies = chapter_plies(lesson_id, idx)
    b = chess.Board(plies[-1]["fen"])
    b.push_uci(plies[-1]["uci"])
    return b.fen()


@lru_cache(maxsize=8)
def _variation_catalog(side: str, key: tuple[str, int]) -> tuple[dict, ...]:
    catalog = []
    for lesson in all_lessons():
        if lesson["side"] != side:
            continue
        for index, chapter in enumerate(lesson["chapters"]):
            plies = plies_of(chapter)
            catalog.append({
                "lesson": lesson["id"], "opening": lesson["title"], "chapter": index, "title": chapter["title"],
                "moves": [ply["uci"] for ply in plies], "notation": [ply["san"] for ply in plies],
                "notes": [ply["note"] for ply in plies],
            })
    return tuple(catalog)


def variation_catalog(side: str) -> list[dict]:
    return list(_variation_catalog(side, cache_key()))
