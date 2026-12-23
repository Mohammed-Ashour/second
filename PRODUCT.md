# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Club and improving online chess players (roughly 800–2000 rated) who play on Lichess or Chess.com and want to stop repeating the same mistakes. They run Second on their own computer or home server and open it in a browser, often for a short daily session (about 10 minutes), sometimes on a phone over the home network. *(Inferred from the README and guide; not yet confirmed by the owner.)*

## Product Purpose
Second is a self-hosted chess coach. It imports the user's games, analyses them with Stockfish, and turns their own recurring mistakes into puzzles that come back on a spaced schedule. It also offers opening repertoire practice, board-vision drills, an analysis board, an optional LLM "teacher" chat, and games against five chatty bot characters (about 1300–3400) or bots the user designs. Success: the user comes back daily and makes fewer of the same mistakes.

## Positioning
Puzzles built from *your own* games, not a generic puzzle pool; runs locally with your data on your machine; free and open source (MIT).

## Operating Context
A desktop browser at a desk is the main scene; phones over the LAN are secondary. Sessions are short and repeated. The board is the centre of almost every screen; long reading happens in teacher chats and game reviews.

## Capabilities and Constraints
- Vanilla JS + CSS served by FastAPI (no framework, no build step). Static files live in `coach/static/`.
- Routes: Home, Puzzles, Openings, Board vision, Play (bots), Analysis board, Saved, Teacher chats, Games, Patterns, Progress, Settings.
- Themes exist (Study dark default, Study light, Mocha, Frappé, Everforest, Latte); a redesign must keep a light and a dark option.
- Annotation colours (?!, ?, ??) carry meaning and must stay distinct.
- Bundled fonts only (works offline): currently Newsreader and Barlow.

## Brand Commitments
- Name: **Second** (a chess "second" helps a player prepare). Logo: knight mark (`docs/brand/logo.svg`).
- Voice: plain, short, friendly sentences; no jargon without explanation.
- Bot characters: Private, Psyduk (yellow duck), Rico, Kowalski, Skipper, with SVG portraits in `coach/static/bots/`.

## Evidence on Hand
Real user data on the owner's server (192 analysed games); screenshots in `docs/screenshots/`; README GIFs in `docs/media/`. No testimonials or usage numbers: do not invent any.

## Product Principles
1. The board comes first; everything else supports the position on it.
2. Your own games are the material; show the link back to the game a puzzle came from.
3. Short daily habit over long sessions: one obvious next step on every screen.
4. Local and private: nothing should feel like a cloud service upsell.

## Accessibility & Inclusion
Keyboard play and readable contrast in both light and dark; no meaning carried by colour alone (annotation symbols accompany colours).
