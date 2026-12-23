---
name: Second
description: A self-hosted chess coach that looks like a private study, with a walnut board and brass fittings.
colors:
  paper: "#1a1714"
  sheet: "#231f1b"
  sheet-2: "#2d2823"
  rail: "#141210"
  ink: "#efe6d8"
  body: "#ddd3c4"
  ink-2: "#cdc2b1"
  muted: "#9c9184"
  rule: "#2f2a24"
  rule-2: "#463e35"
  brass: "#e0a458"
  brass-hi: "#eebc7c"
  on-brass: "#1a1714"
  link: "#e8b06a"
  square-light: "#d6c39d"
  square-dark: "#8a6e4b"
  coord-on-light: "#5e4a31"
  coord-on-dark: "#fffdf8"
  best: "#9fd18e"
  inaccuracy: "#ebd06e"
  mistake: "#f0955e"
  blunder: "#ef7a7f"
typography:
  display:
    fontFamily: "Newsreader, Iowan Old Style, Georgia, serif"
    fontSize: "48px"
    fontWeight: 500
    lineHeight: 1.06
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Newsreader, Iowan Old Style, Georgia, serif"
    fontSize: "32px"
    fontWeight: 500
    lineHeight: 1.12
    letterSpacing: "-0.015em"
  section:
    fontFamily: "Newsreader, Iowan Old Style, Georgia, serif"
    fontSize: "23px"
    fontWeight: 500
    lineHeight: 1.25
  subsection:
    fontFamily: "Newsreader, Iowan Old Style, Georgia, serif"
    fontSize: "18px"
    fontWeight: 600
    lineHeight: 1.3
  lede:
    fontFamily: "Newsreader, Iowan Old Style, Georgia, serif"
    fontSize: "17.5px"
    fontWeight: 400
    lineHeight: 1.6
  body:
    fontFamily: "Barlow, Helvetica Neue, Arial, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.55
  ui:
    fontFamily: "Barlow, Helvetica Neue, Arial, sans-serif"
    fontSize: "15px"
    fontWeight: 500
    lineHeight: 1.3
  meta:
    fontFamily: "Barlow, Helvetica Neue, Arial, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.45
  label:
    fontFamily: "Barlow Semi Condensed, Barlow, sans-serif"
    fontSize: "12px"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "0.08em"
  numeric:
    fontFamily: "Newsreader, Iowan Old Style, Georgia, serif"
    fontSize: "26px"
    fontWeight: 500
    lineHeight: 1.2
    fontFeature: "tnum, lnum"
rounded:
  sm: "4px"
  control: "6px"
  md: "8px"
  lg: "12px"
spacing:
  "1": "4px"
  "2": "8px"
  "3": "12px"
  "4": "16px"
  "5": "20px"
  "6": "24px"
  "7": "32px"
  "8": "48px"
  "9": "64px"
components:
  button-primary:
    backgroundColor: "{colors.brass}"
    textColor: "{colors.on-brass}"
    typography: "{typography.ui}"
    rounded: "{rounded.control}"
    padding: "6px 13px"
  button-primary-hover:
    backgroundColor: "{colors.brass-hi}"
  button-secondary:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    typography: "{typography.ui}"
    rounded: "{rounded.control}"
    padding: "6px 13px"
  button-secondary-hover:
    backgroundColor: "{colors.sheet-2}"
  button-quiet:
    textColor: "{colors.link}"
    typography: "{typography.ui}"
    padding: "6px 8px"
  rail-item:
    textColor: "{colors.ink-2}"
    typography: "{typography.ui}"
    rounded: "{rounded.control}"
    padding: "7px 12px"
    height: "36px"
---

# Design System: Second

## Overview

**Creative North Star: "The Private Study"**

Second is a chess second's room: dark walnut paper, a wooden board on the desk, brass on whatever you can press, and a book serif for the words. It is an Operate surface. People come for a ten-minute session and the board is the work, so the chrome stays quiet, predictable and the same on every screen. Personality comes from the material (walnut, brass, Newsreader, the knight mark) and from the bots, not from decoration.

This is a refinement of the incumbent look, not a replacement. The palette, fonts, knight and board are kept; the structure is fixed: one solid brass action per screen, a 4px spacing scale, fixed type roles, a calm rail, and one page-header pattern.

**Key Characteristics:**
- Brass means "you can press this", or "this is where you are". Nothing else is brass.
- Annotation colours (?!, ?, ??, best) are the only loud colours, and they always come with their symbol.
- The board comes first: other elements size around it, never the reverse.
- Flat, tonal layering. Shadows only on the board and on floating layers.

## Colors

Warm, low-glare neutrals with a single brass accent. Every theme sets the same tokens on `html[data-theme]` (style.css, bottom). Light and dark options must both exist.

### Primary
- **Brass** (`--accent`, #e0a458 in Study): links, focus rings, the solid primary button, active states. `--accent-hi` is its hover. `--primary`/`--primary-hi` feed the solid button and default to the accent; a theme overrides them only when `--on-accent` on `--accent` falls under 4.5:1 (Latte uses #4357cc).
- **Brass tint** (`--accent-tint`, `--accent-tint-hi`): the selected fill. Current rail item, current bottom tab pill, pressed toggles.

### Neutral
- **Paper** (`--paper`): the page. **Sheet / Sheet 2** (`--sheet`, `--sheet-2`): raised panels, inputs, hover. **Rail** (`--rail`): the side rail and bottom nav, a step darker (or, in light themes, a step deeper) than paper.
- **Ink** (`--ink`) headings and numbers, **Body** (`--body`) running text, **Ink 2** (`--ink-2`) secondary text, **Muted** (`--muted`) captions and labels. All clear 4.5:1 on paper and rail.
- **Rules** (`--rule`, `--rule-2`): hairlines and control borders.

### Annotation and state
- `--best` (good / win), `--inacc` (?!), `--mist` (?), `--blun` (?? / loss / destructive). Use them only for these meanings.

### Themes
- **Study** (default, dark): walnut paper, brass, walnut and maple board.
- **Study Light**: cream paper, dark ink, deeper brass (#8d5114) so links stay readable.
- **Mocha**, **Frappé**: Catppuccin darks with a lavender accent and lavender-grey board.
- **Everforest**: warm green-grey dark, sage accent.
- **Latte**: Catppuccin light, periwinkle accent; its solid button uses the deeper #4357cc.

**The One Brass Rule.** Each screen has at most one solid brass button: the obvious next step. Everything else is secondary, quiet or a toggle.

## Typography

**Display, headings and prose:** Newsreader (bundled variable font), the voice of a chess book.
**Controls, numbers in tables, labels:** Barlow and Barlow Semi Condensed (bundled). No other families; fonts must work offline.

### Hierarchy
Each role is a CSS custom property holding a full `font` shorthand (`--type-*`) and a matching class (`.t-*`). Use the role, not a one-off size.
- **Display** (`--type-display`, `.t-display`): the Home lead only.
- **Title** (`--type-title`, `.t-title`): the page `h1`, 32px everywhere (28-32px on phones via route styles).
- **Section** (`--type-section`, `.t-section`): `h2`.
- **Subsection** (`--type-subsection`, `.t-subsection`): `h3`, and side-panel headings that must be `h2` for outline order.
- **Lede** (`--type-lede`, `.t-lede`, `.sub`): the one-line page subtitle and intro prose, max 64ch.
- **Body** (`--type-body`, `.t-body`): default text, 15px Barlow.
- **UI** (`--type-ui`): buttons and nav items.
- **Meta** (`--type-meta`, `.t-meta`, `.small`): captions, timestamps, help text.
- **Label** (`--type-label`, `.t-label`): small caps condensed labels (rail sections, table and panel labels), uppercase, tracking `--label-tracking`.
- **Numeric** (`--type-numeric`, `.t-numeric`): stat figures, tabular lining numerals.

**The Heading Order Rule.** Headings never skip a level. A side panel under an `h1` uses `<h2 class="t-subsection">` when it should look like an `h3`.

## Layout

- **Spacing:** a 4px scale, `--space-1` to `--space-9` (4, 8, 12, 16, 20, 24, 32, 48, 64). Tight inside a group (1-3), generous between groups (6-8), more space above a heading than below it.
- **Shell:** a 220px sticky rail (70px when collapsed) and a main column (max 1340px; board pages up to 1840px). Under 1000px the rail is replaced by a fixed bottom nav and a top bar with the knight and a Settings icon.
- **Page header:** a toolbar row (`#tools`, always `--control-h` tall, actions right-aligned: Save, Ask the teacher, Focus), then section tabs (`#tabs`) and the filter sentence (`#filters`) when the route has them, then the page header. The page header is `<header class="page-head"><div><h1/><p class="sub"/></div><div class="page-actions">…</div></header>`; `.drill-head`, `.rep-head` and `.game-title` share its layout. A bare `h1` + `p.sub` is the same pattern without actions.
- **Board pages:** a two-column grid, board left (`--board-width`, computed from viewport height minus a per-page `--allowance`), panel right, with a draggable divider.

## Elevation & Depth

Flat with tonal layering: paper, sheet, sheet 2. Shadows exist only where something physically sits above the page.

**Shadow Vocabulary**
- **Board** (`--board-frame`: `0 0 0 5px var(--frame), 0 14px 32px var(--board-shadow)`): the board and its frame.
- **Floating** (`0 8px 24px var(--board-shadow)` to `0 20px 50px`): toasts, popovers, dialogs, the teacher panel.

## Shapes

- Radii: `--radius-sm` 4px (tags), `--radius` 6px (buttons, inputs, rail items), `--radius-md` 8px (cards, callouts), `--radius-lg` 12px (panels), pills for the bottom-nav icon and badges.
- Borders are full 1px hairlines (`--rule`, `--rule-2`).

**The No Stripe Rule.** No bar down one side of a box (one-sided border, inset shadow or pseudo-element), for any colour or state. Callouts use a full border plus a tint in their colour (`.feedback` sets `--tone`); selection uses the brass tint.

## Components

### Buttons
One system in style.css. A `<button>` with no class is **secondary**; add classes for the rest. Put `.btn` on an `<a>` to give a link the same shape.
- **Primary** (`.primary`): solid `--primary`, `--on-accent` text, 600 weight. One per screen.
- **Secondary** (default): `--sheet` fill, `--rule-2` border; hover `--sheet-2` and a `--muted` border.
- **Quiet** (`.ghost`): link colour, no box, underline on hover. For tertiary actions beside a primary.
- **Icon-only** (`.icon-btn`): 36px square, muted icon, no box until hover. Always set `aria-label`.
- **Danger** (`.danger`): blunder-tinted, for Delete and Remove.
- **Toggle** (`aria-pressed="true"`): filter chips and segmented choices (Games results, explorer colour, review lines) take the brass tint and a brass border, never the solid brass.
- **Size:** `.big` for the single primary on a lead screen.
- **States:** hover, active, disabled (45% opacity, no hover change), and the shared focus ring (`--focus-ring`, `--focus-offset`).

### Navigation
- **Rail items** (`nav a`, `.rail-link`): 36px rows, 20px stroked icons (workspace.js `icon()`), `--type-ui`. Current page: `--accent-tint` fill, ink text, brass icon, `aria-current="page"`.
- **Rail section labels** (`.nav-group`): `--type-label`, uppercase, muted.
- **Rail footer** (`.rail-foot`): the 7-day practice strip (`.rail-week`, data from `/api/drills/stats` `week`), analysis status (`#status`: "All N games analysed", or progress), then Settings.
- **Badge** (`.badge`): due count, brass-tint pill.
- **Bottom nav** (`#bottom-nav`, under 1000px): five tabs, icon in a 56x30 pill (`.bn-ic`); the current tab's pill takes `--accent-tint-hi` with a brass icon. Train carries the due count (`#due-badge-m`, solid primary pill).

### Board
- Squares `--sq-light` / `--sq-dark`, last move `--last`, selection `--sel`, legal targets `--target`, check glow `--check`.
- Coordinates sit in the square corners in the opposite square's hue, pushed to at least 4.5:1: `--coord-on-light`, `--coord-on-dark` per theme.
- Arrows: `--arrow-green` (best), `--arrow-red` (your mistake), `--arrow-blue` (your move), `--arrow-gold`.

### Callouts and feedback
`.feedback` (`.ok`, `.no`, `.check`), `.habit-note`, `.rep-warn`, `.rep-conflicts`: full 1px border at about 40-45% of their tone plus a 6-8% tint.

## Do's and Don'ts

### Do:
- **Do** use `--space-*` and `--type-*` (or the `.t-*` classes) for new UI instead of raw pixel values.
- **Do** keep one solid brass button per screen and demote the rest to secondary or `.ghost`.
- **Do** pair every annotation colour with its symbol (?!, ?, ??) so meaning never rests on colour alone.
- **Do** give every animation a `prefers-reduced-motion` override (style.css also has a global backstop).
- **Do** check new colours in Study and Study Light at least; text at 4.5:1, large text at 3:1.

### Don't:
- **Don't** add side stripes, inset edge bars or `0 8px 8px 0` callouts.
- **Don't** use solid brass for selected state; selection is the brass tint.
- **Don't** introduce new font families or hues for decoration. Descriptive tags should stay neutral.
- **Don't** let page chrome push the board below the fold on board pages.
- **Known detector false positives:** the live-state dots (`.tc-status`, `.bot-typing`, `.bd-busy`, all with reduced-motion overrides), the check glow on the king's square, and the checkerboard behind the bot-picture cropper.
