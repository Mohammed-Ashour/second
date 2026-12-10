"""Opening lessons: short, sound repertoires for White and for Black, with the idea behind each key move.

Each lesson has chapters; a chapter is one main line in SAN plus notes keyed by move label
("3.Bc4", "3...Bc5"). Every line is checked for legality by the tests and was checked with Stockfish
(no move for the lesson's side gives up more than a few percent). Adding a chapter to your repertoire
creates a saved line, so it trains move by move and joins the spaced-repetition queue.

The lessons are chosen for club players: principled development and plans, not long theory.
"""

from __future__ import annotations

from functools import cache

import chess

LESSONS: list[dict] = [
    # ------------------------------------------------------------------ White
    {
        "id": "italian",
        "side": "w",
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
                    "3...Nf6": "Black counterattacks e4 instead of copying you.",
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
        "title": "Sicilian Defence: 1...c5",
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
        "id": "caro-kann",
        "side": "b",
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
                    "8...Nbc6": "Hit the d4 knight and the e5 pawn. Next ...Ng6 and more pressure on e5.",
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
        "id": "slav",
        "side": "b",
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


@cache
def chapter_plies(lesson_id: str, idx: int) -> tuple[dict, ...]:
    """Validated plies for a chapter: fen before, uci, san, note, turn, label."""
    lesson = LESSON_BY_ID[lesson_id]
    ch = lesson["chapters"][idx]
    b = chess.Board()
    out = []
    for san in ch["moves"].split():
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
                "note": ch["notes"].get(label, ""),
                "legal": [m.uci() for m in b.legal_moves],
            }
        )
        b.push(mv)
    return tuple(out)


def final_fen(lesson_id: str, idx: int) -> str:
    plies = chapter_plies(lesson_id, idx)
    b = chess.Board(plies[-1]["fen"])
    b.push_uci(plies[-1]["uci"])
    return b.fen()


LESSON_BY_ID = {x["id"]: x for x in LESSONS}
