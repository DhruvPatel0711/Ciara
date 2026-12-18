---
version: alpha
name: Ciara Sierra
description: Futuristic, minimal analyst workspace. Quiet neutrals, thin lines, three colours with fixed jobs (Indigo acts, Teal is data, Ember asks for attention). Light first, with a dark mode.
colors:
  primary: "#4338CA"
  primary-dark: "#8B87FF"
  on-primary: "#FFFFFF"
  on-primary-dark: "#0E1014"
  primary-muted: "#EEF0FF"
  primary-muted-dark: "#1E1B3A"
  secondary: "#0F9D8A"
  secondary-text: "#0B7A6B"
  secondary-dark: "#2DD4BF"
  secondary-muted: "#E6F5F2"
  secondary-muted-dark: "#0F2624"
  tertiary: "#F06A3C"
  tertiary-text: "#B23A08"
  tertiary-dark: "#FF8A5B"
  tertiary-muted: "#FDEEE8"
  tertiary-muted-dark: "#2A1A14"
  neutral: "#F0F1F3"
  neutral-dark: "#0E1014"
  surface: "#FFFFFF"
  surface-dark: "#161920"
  surface-muted: "#EFF1F5"
  surface-muted-dark: "#1C2029"
  ink: "#14161C"
  ink-dark: "#E8EAF0"
  ink-secondary: "#5A6070"
  ink-secondary-dark: "#9BA1AE"
  line: "#E3E6EC"
  line-dark: "#262A33"
  line-control: "#7D8394"
  line-control-dark: "#7D8394"
typography:
  wordmark:
    fontFamily: system-ui
    fontSize: 17px
    fontWeight: 600
    letterSpacing: 0.04em
  heading:
    fontFamily: system-ui
    fontSize: 20px
    fontWeight: 600
    lineHeight: 1.4
  subheading:
    fontFamily: system-ui
    fontSize: 14px
    fontWeight: 600
    lineHeight: 1.43
  answer:
    fontFamily: system-ui
    fontSize: 17px
    fontWeight: 400
    lineHeight: 1.41
  body:
    fontFamily: system-ui
    fontSize: 14px
    fontWeight: 400
    lineHeight: 1.43
  meta:
    fontFamily: system-ui
    fontSize: 12px
    fontWeight: 400
    lineHeight: 1.5
  number:
    fontFamily: ui-monospace
    fontSize: 14px
    fontWeight: 400
    fontFeature: '"tnum" 1'
  code:
    fontFamily: ui-monospace
    fontSize: 12px
    fontWeight: 400
    lineHeight: 1.5
rounded:
  inner: 4px
  element: 8px
  container: 12px
  full: 9999px
spacing:
  "1": 4px
  "2": 8px
  "3": 12px
  "4": 16px
  "5": 20px
  "6": 24px
  "8": 32px
components:
  page:
    backgroundColor: "{colors.neutral}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
  page-dark:
    backgroundColor: "{colors.neutral-dark}"
    textColor: "{colors.ink-dark}"
  pane:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    padding: 16px
  pane-dark:
    backgroundColor: "{colors.surface-dark}"
    textColor: "{colors.ink-dark}"
  text-secondary:
    backgroundColor: "{colors.neutral}"
    textColor: "{colors.ink-secondary}"
    typography: "{typography.meta}"
  text-secondary-dark:
    backgroundColor: "{colors.neutral-dark}"
    textColor: "{colors.ink-secondary-dark}"
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    rounded: "{rounded.inner}"
    padding: 8px 16px
  button-primary-dark:
    backgroundColor: "{colors.primary-dark}"
    textColor: "{colors.on-primary-dark}"
    rounded: "{rounded.inner}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.inner}"
    padding: 4px 12px
  button-secondary-dark:
    backgroundColor: "{colors.surface-dark}"
    textColor: "{colors.ink-dark}"
  control-border:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.line-control}"
  control-border-dark:
    backgroundColor: "{colors.surface-dark}"
    textColor: "{colors.line-control-dark}"
  divider:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.line}"
  divider-dark:
    backgroundColor: "{colors.surface-dark}"
    textColor: "{colors.line-dark}"
  selected:
    backgroundColor: "{colors.primary-muted}"
    textColor: "{colors.primary}"
  selected-dark:
    backgroundColor: "{colors.primary-muted-dark}"
    textColor: "{colors.primary-dark}"
  link:
    backgroundColor: "{colors.neutral}"
    textColor: "{colors.primary}"
  link-dark:
    backgroundColor: "{colors.neutral-dark}"
    textColor: "{colors.primary-dark}"
  status-ok:
    backgroundColor: "{colors.secondary-muted}"
    textColor: "{colors.secondary-text}"
    rounded: "{rounded.full}"
  status-ok-dark:
    backgroundColor: "{colors.secondary-muted-dark}"
    textColor: "{colors.secondary-dark}"
  status-ok-fill:
    backgroundColor: "{colors.secondary}"
    textColor: "{colors.ink}"
  status-ok-on-page:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.secondary-text}"
  attention:
    backgroundColor: "{colors.tertiary-muted}"
    textColor: "{colors.tertiary-text}"
    rounded: "{rounded.element}"
    padding: 12px 16px
  attention-dark:
    backgroundColor: "{colors.tertiary-muted-dark}"
    textColor: "{colors.tertiary-dark}"
  attention-fill:
    backgroundColor: "{colors.tertiary}"
    textColor: "{colors.ink}"
  attention-on-page:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.tertiary-text}"
  answer:
    backgroundColor: "{colors.surface-muted}"
    textColor: "{colors.ink}"
    typography: "{typography.answer}"
    rounded: "{rounded.element}"
    padding: 12px 16px
  answer-dark:
    backgroundColor: "{colors.surface-muted-dark}"
    textColor: "{colors.ink-dark}"
  number-cell:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.number}"
  sql-block:
    backgroundColor: "{colors.surface-muted}"
    textColor: "{colors.ink}"
    typography: "{typography.code}"
    rounded: "{rounded.inner}"
    padding: 12px
  wordmark:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.wordmark}"
  section-heading:
    backgroundColor: "{colors.neutral}"
    textColor: "{colors.ink}"
    typography: "{typography.heading}"
  subsection-heading:
    backgroundColor: "{colors.neutral}"
    textColor: "{colors.ink}"
    typography: "{typography.subheading}"
---

# Ciara Sierra

## Overview

Ciara is a local analyst for one person: a messy CSV goes in, and checked numbers, charts and an evidence-linked
report come out. The look is a soft grey canvas with white, borderless, large-cornered cards; the figure leads, and
numbers in tables are set in a mono face so columns line up. The name points to a mountain range, so the palette has three colours,
each with one job. The layout is a centre (work) with a floating nav and, in Chat, a right pane (data card).

Light mode comes first. Dark mode uses the same roles with the `-dark` values. The choice is saved in
localStorage (`ciara-theme`); with no saved choice the OS preference decides. Astryx sets `data-theme` on `<html>`,
and `index.html` sets it again before first paint, so dark never flashes light.

Implementation: these tokens are the Astryx theme `theme/ciara.ts`, built to `src/theme/ciara.css` and `ciara.js`.
`src/index.css` uses only Astryx token names (`--color-*`, `--spacing-*`, `--radius-*`, `--font-size-*`).

## Colors

- **Ridge Indigo (`primary`)**: actions, links, focus ring, selected state, and thinking orbs. It is the only action
  colour. A filled button takes white text in light mode (7.9:1) and `#0E1014` in dark mode (6.4:1).
- **Pine Teal (`secondary`)**: data and success: chart series one, the ok state, approved joins. Text uses
  `secondary-text` (`#0B7A6B`, 4.9:1 on paper). A teal fill takes ink text, never white (white is 3.4:1).
- **Sierra Ember (`tertiary`)**: attention: warnings, errors, `CLAIM_EVIDENCE_MISMATCH`, and waiting for approval.
  Text uses `tertiary-text` (`#B23A08`, 4.9:1 on paper). An ember fill takes ink text, never white (3.1:1).
- **Neutrals**: `neutral` is the page (paper), `surface` the panes and cards, `surface-muted` the answer box, code and
  hover. `ink` is body text and `ink-secondary` is metadata (5.9:1). Neutrals do not count as colours.
- **Lines**: `line` (`#E3E6EC`) is a decorative 1 px divider. `line-control` (`#7D8394`, 3.0:1 or more) is the edge of
  every control (button, input, select, upload zone), to meet the 3:1 non-text rule. `designmd lint` flags the
  `control-border` and `divider` pairs against 4.5:1 because it treats them as text; they are lines (3:1 and
  decorative), and those four warnings are expected.

Status is never shown by colour alone: pair it with an icon or words (✓ / ✕ / ●, "ok", "blocked"). Charts use Teal,
Indigo, Ember in that order, then their tints.

Astryx mapping: `--color-accent` and `--color-info` are Indigo, `--color-success` is Teal, `--color-warning` and
`--color-error` are both Ember. The `*-muted` tokens are the tinted backgrounds, with `--color-on-*-muted` as their text.

### Palettes
Settings has 8 palettes; the choice is saved as `ciara-palette`, on `<html data-palette>`. Each is a hand-picked pair in
`src/palettes.ts`: **Main** for actions and **Data** for charts and the ok state. No two palettes may look alike:
`src/palettes.test.ts` measures the distance between every pair of them in both modes. Sierra keeps its golden-angle pair
because exports draw with its green (`#49A82F`).
The page, cards, muted surfaces and lines are tinted by Main: a pale wash in light mode (cards stay white) and a deep,
dark version in dark mode. Never a strong colour behind text or a chart. Each swatch moves only as far as AA needs (text
4.5:1, borders 3:1). Ember is the same in every palette, so status never changes meaning, and no pair uses its hue.
File icons turn Main's hue by a fixed step per file type, so eight types stay apart in every palette.

## Typography

One system sans stack (`system-ui`, Segoe UI, Roboto) and one mono stack (`ui-monospace`, Cascadia Mono, Consolas).
No web fonts: Ciara is local-first and loads nothing from the network. The scale is Astryx's 14 px base at ratio 1.2:
12 meta, 14 body and tables, 17 answer and wordmark, 20 section headings. Same-level headings use the same size on
every screen. Numbers in tables (`.n`), SQL and codes use the mono face with tabular numerals; numbers keep en-IN
grouping and ₹.

## Layout

A 4 px grid: spacing tokens 4, 8, 12, 16, 20, 24, 32 (`--spacing-1` to `--spacing-8`). Panes pad 16 px, the centre
pane 24 px. The top has no strip: the mark (a C made from the donut) and the word Ciara start a path that
names the screen and the open file in plain text. Only the logo is a link: it goes to Chat. The Board has its own file picker
(all files, or one). The nav is a floating bar at the bottom of every screen. The chat composer stays above it from 64rem, unless
the window is under 48rem tall; there, and on narrower windows, the chat ends above the menu instead, so the menu never covers the box. Files shows the list as a grid of large type icons. The analysis tools ask one plain
question at a time, with the likely answer already picked; rare settings sit under More options. A Board tile leads with its highest row, then, for a metric that adds up, a ring of its parts (a share strip above 6 groups),
then the chart beside the ranked rows. "Other" and empty cells come last and never lead. Every tile names the file it follows,
and every tile and at-a-glance card can send its question to Chat. Meters and strips are drawn from engine values; the UI never states a number it
worked out itself.

## Elevation & Depth

Depth comes from the neutral steps (page, surface, muted); cards have no border. Controls keep their 3:1 edge. Shadows are
for things that float over content: popovers, dialogs, the chart tooltip and the docked composer.

## Shapes

Radius 4 px for small controls, 10 px for buttons and rows, 18 px for cards, full for chips, strips and tags. Lines are 1 px; the selected state and
the planner note may use a 2 px Indigo edge. Motion: 200 ms or less, ease-out, colour and opacity only; all of it
stops under `prefers-reduced-motion`. Exceptions (U7, widened in X3): every number counts up when it
appears and runs on from its old value when it changes, in 600 ms (160 ms when the pointer drives it), and ends on the exact
text; a screen reader hears only the final value. Dates, times, codes and axis labels stay still. The Decrypted Text wordmark is
a one-time entrance of 600 ms, and the Star Border on the Ask button is an ambient colour loop that stops while the button is disabled.
Exception (V2): the nav's active pill slides by `transform`, 200 ms ease-out.
Exception (V5): the chat's data card opens in the Astryx Drawer, which slides in from the end edge by its own
`transform`; the global reduced-motion rule stops it, so it lands open.
Exception (W3, pacing): an answer takes visible time. The Busy "working" state stays at least 800 ms; plan steps fade
in one after another (opacity, 200 ms each, 250 ms apart); the answer sentence fades in word by word (opacity only),
the whole reveal capped at 2.5 s however long the sentence. Screen readers hear the sentence once, when the reveal
ends. Under reduced motion none of it runs: no minimum wait, steps and sentence appear final at once. Pacing is
presentational only; the engine's numbers and timing are unchanged.

## Components

- **The X3 set** (`src/viz.tsx`, `Overview.tsx`, `YourWork.tsx`, `PromptBox.tsx`, `BlobSwitch.tsx`, styles in `viz.css` under `.viz`):
  21 components from the user's references. `docs/ui/x3-placement.md` says where each one lives and which engine field feeds it.
  Shared rules: one item lit by hover or focus, one kept by a click, arrow keys inside, Escape lets go, a kept item gets an
  outline and weight. They may move by `transform` and `scale`, 200 ms or less. They draw widths from engine values and never
  state a number they worked out. Don't put an Astryx control inside `.viz`.
- **Scrollbars**: two kinds, both in `Scroll.tsx`. The page has the ruler; every box inside it has a quiet rounded bar with a
  striped grip. Text fields and pop-up lists use the
  browser's thin bar in the accent colour.
- **Steady layout**: pointing at something never changes the size of anything. Text that changes on hover gets a fixed place.
  `node e2e/hover.mjs` points at every control at 24 widths and lists any that moves the page.
- **Watch button**: the accent opens from a dot until it fills the button, 900 ms, ease-in-out, on the button only.
- **Theme spread**: switching the theme may take 700 ms, spreading from the switch; reduced motion swaps it at once.
- **Button**: secondary by default (surface fill, `line-control` edge). The one main action on a screen is primary
  (Indigo fill). Disabled shows `--color-text-disabled` and says what it waits for in nearby text.
- **Focus**: a 2 px Indigo outline, offset 2 px, on every focusable element (`:focus-visible`).
- **Attention box**: Ember tint with Ember text and a code plus a recovery step, for warnings and blocked exports.
- **Answer**: muted surface, 17 px, the headline number in the mono face.
- **Tables**: 1 px row lines, secondary-ink headers, right-aligned mono numbers.
- Component swaps to Astryx (Button, Card, Banner, Table and the rest) happen in U4 to U6; until then `index.css`
  styles the existing markup with the same tokens.

## Do's and Don'ts

- Do use Indigo only for things the user can act on or has selected; never for data or decoration.
- Do put ink text, not white, on Teal and Ember fills.
- Don't add a fourth colour, a glow or a shadow on panes. The one gradient is the fade under a history line in a chart.
- Do fill the highest bar and stripe the rest, in the one data colour; a chart with more than 8 bars is all solid.
- Don't write a hex value in `index.css` or a component; use the Astryx token, and change the colour in `theme/ciara.ts`.
- Don't show a status by colour alone.
