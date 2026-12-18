// Eight palettes, each a hand-picked pair (HSB): Main for actions, links and focus; Data for charts and the ok state.
// No two palettes share a main or a data hue (palettes.test.ts measures the distance). Sierra keeps the golden-angle pair
// because report.py draws exports with it.
//   Light = Main, saturation × 0.6, brightness 95% → actions in dark mode, still clearly the palette's own colour
//   Dark  = Main, brightness × 0.382               → swatch; × 0.382² is the action tint in dark mode
// Sierra Ember (attention: warnings, errors, waiting for approval) is fixed in every palette, so status never changes meaning.
// The rule's swatches are moved only as far as WCAG AA needs (text 4.5:1, borders 3:1); see palettes.test.ts.
export const PHI = (1 + Math.sqrt(5)) / 2
export const GOLDEN_ANGLE = 360 / PHI ** 2  // 137.5°
const CUT = 1 / PHI ** 2  // 0.382

type Hsb = { h: number; s: number; b: number }  // h in degrees, s and b in 0..1

export function hex({ h, s, b }: Hsb): string {
  h = ((h % 360) + 360) % 360
  const f = (n: number) => {
    const k = (n + h / 60) % 6
    return Math.round(255 * (b - b * s * Math.max(0, Math.min(k, 4 - k, 1))))
  }
  return '#' + [f(5), f(3), f(1)].map((v) => v.toString(16).padStart(2, '0')).join('').toUpperCase()
}

function luminance(c: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const v = parseInt(c.slice(i, i + 2), 16) / 255
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

export function contrast(a: string, b: string): number {
  const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p)
  return (x + 0.05) / (y + 0.05)
}

// Page, card and muted surface, tinted by the palette's own hue: a pale wash in light mode, a deep one in dark mode.
// Cards stay white in light mode so numbers read at full contrast. A near-grey main (Graphite) tints less.
export type Paper = [page: string, card: string, muted: string]
function paperOf({ h, s }: Hsb): { light: Paper; dark: Paper } {
  const k = Math.min(1, s / 0.7)
  return {
    light: [hex({ h, s: 0.075 * k, b: 0.965 }), '#FFFFFF', hex({ h, s: 0.05 * k, b: 0.97 })],
    dark: [hex({ h, s: 0.62 * k, b: 0.095 }), hex({ h, s: 0.5 * k, b: 0.15 }), hex({ h, s: 0.44 * k, b: 0.195 })],
  }
}
export const INK = { light: '#14161C', dark: '#0E1014' }
// Chart neutrals from the theme: text, secondary text (context series such as "Actual") and gridlines.
export const CHART_INK = {
  light: { text: '#14161C', muted: '#5A6070', grid: '#E3E6EC' },
  dark: { text: '#E8EAF0', muted: '#9BA1AE', grid: '#262A33' },
}

/** OKLCH lightness and chroma, as the dataviz palette validator measures them. */
export function oklch(c: string): { l: number; c: number; a: number; b: number } {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const v = parseInt(c.slice(i, i + 2), 16) / 255
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
  })
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  const A = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s, B = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
  return { l: 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, c: Math.hypot(A, B), a: A, b: B }
}
const EMBER = {
  light: { fill: '#F06A3C', text: '#B23A08', muted: '#FDEEE8' },
  dark: { fill: '#FF8A5B', text: '#FF8A5B', muted: '#2A1A14' },
}

const ok = (c: string, against: string[], min: number) => against.every((x) => contrast(c, x) >= min)

/** Darken (light mode) or lighten (dark mode) a swatch in 0.5% brightness steps until it passes; lighten drops saturation once brightness is full. */
function fit(c: Hsb, pass: (x: string) => boolean, dir: 'darker' | 'lighter'): string {
  let { s, b } = c
  for (let i = 0; i < 400 && !pass(hex({ h: c.h, s, b })); i++) {
    if (dir === 'darker') b = Math.max(0, b - 0.005)
    else if (b < 1) b = Math.min(1, b + 0.005)
    else s = Math.max(0, s - 0.005)
  }
  return hex({ h: c.h, s, b })
}

export type Role = { fill: string; text: string; muted: string }
export type Palette = {
  id: string; name: string
  paper: { light: Paper; dark: Paper }
  lines: { light: [string, string]; dark: [string, string] }  // divider, stronger divider
  swatches: { main: string; accent: string; light: string; dark: string }  // the rule's raw output
  light: { accent: Role; data: Role; attention: Role; chart: string }
  dark: { accent: Role; data: Role; attention: Role; chart: string }  // chart: the data colour for marks (dataviz band and chroma)
}

export function makePalette(id: string, name: string, main: Hsb, accent: Hsb): Palette {
  const paper = paperOf(main), k = Math.min(1, main.s / 0.7)
  const tint = (c: Hsb) => hex({ h: c.h, s: c.s * CUT * CUT, b: 1 })  // very light background tint
  const light = (c: Hsb) => ({ h: c.h, s: c.s * 0.6, b: 0.95 })
  const dark = (c: Hsb) => ({ h: c.h, s: c.s, b: c.b * CUT * CUT })  // ×0.382², dark enough to hold light text

  const lightRole = (c: Hsb, whiteText: boolean): Role => {
    const muted = tint(c)
    const text = fit(c, (x) => ok(x, [...paper.light, muted], 4.5), 'darker')
    // fill holds white text (actions) or ink text (data); either way it must stand 3:1 off white as a border
    const fill = whiteText ? text : fit(c, (x) => contrast(x, INK.light) >= 4.5 && contrast(x, '#FFFFFF') >= 3, 'darker')
    return { fill, text, muted }
  }
  const darkRole = (c: Hsb): Role => {
    const muted = hex(dark(c))
    const text = fit(light(c), (x) => ok(x, [...paper.dark, muted], 4.5), 'lighter')
    return { fill: text, text, muted }
  }
  return {
    id, name, paper,
    lines: {
      light: [hex({ h: main.h, s: 0.06 * k, b: 0.91 }), hex({ h: main.h, s: 0.1 * k, b: 0.82 })],
      dark: [hex({ h: main.h, s: 0.4 * k, b: 0.25 }), hex({ h: main.h, s: 0.34 * k, b: 0.36 })],
    },
    swatches: { main: hex(main), accent: hex(accent), light: hex(light(main)), dark: hex({ ...main, b: main.b * CUT }) },
    light: { accent: lightRole(main, true), data: lightRole(accent, false), attention: EMBER.light, chart: lightRole(accent, false).fill },
    // the dark data role is a pale text tint; marks need full saturation, darkened into the dark lightness band (OKLCH L ≤ 0.70)
    dark: { accent: darkRole(main), data: darkRole(accent), attention: EMBER.dark,
      chart: fit({ h: accent.h, s: accent.s, b: 0.8 }, (x) => oklch(x).l <= 0.7 && contrast(x, paper.dark[1]) >= 3, 'darker') },
  }
}

// Ember (about 18°) stays out of every pair, so actions and data never look like a warning.
const pair = (id: string, name: string, [h, s, b]: number[], [dh, ds, db]: number[]) => makePalette(id, name, { h, s, b }, { h: dh, s: ds, b: db })
export const PALETTES: Palette[] = [
  pair('sierra', 'Sierra', [244.5, 0.72, 0.79], [244.5 - GOLDEN_ANGLE, 0.72, 0.95]),  // indigo, leaf green
  pair('graphite', 'Graphite', [220, 0.18, 0.22], [214, 0.8, 0.95]),  // near-black, clear blue
  pair('crimson', 'Crimson', [342, 0.82, 0.72], [186, 0.85, 0.85]),  // raspberry, turquoise
  pair('lagoon', 'Lagoon', [188, 0.95, 0.46], [46, 0.9, 0.95]),  // deep teal, gold
  pair('forest', 'Forest', [146, 0.75, 0.38], [278, 0.6, 0.95]),  // bottle green, violet
  pair('plum', 'Plum', [292, 0.65, 0.5], [160, 0.8, 0.85]),  // aubergine, mint
  pair('azure', 'Azure', [208, 0.95, 0.75], [324, 0.7, 0.95]),  // sky blue, pink
  pair('olive', 'Olive', [72, 0.8, 0.4], [334, 0.75, 0.9]),  // moss, raspberry pink
]
export const DEFAULT_PALETTE = 'sierra'

const VARS = (r: { accent: Role; data: Role; attention: Role }, on: string, onAccent: string) => ({
  accent: [['--color-accent', r.accent.fill], ['--color-accent-muted', r.accent.muted], ['--color-on-accent', onAccent],
    ['--color-text-accent', r.accent.text], ['--color-icon-accent', r.accent.text], ['--focus-outline-color', r.accent.text],
    ['--color-info', r.accent.fill], ['--color-on-info', onAccent], ['--color-info-muted', r.accent.muted],
    ['--color-on-info-muted', r.accent.text], ['--color-text-info', r.accent.text], ['--color-icon-info', r.accent.text],
    ['--color-border-info', r.accent.fill]],
  data: [['--color-success', r.data.fill], ['--color-on-success', on], ['--color-success-muted', r.data.muted],
    ['--color-on-success-muted', r.data.text], ['--color-text-success', r.data.text], ['--color-icon-success', r.data.text],
    ['--color-border-success', r.data.fill]],
})

/** CSS that overrides the Astryx theme's colour tokens for every palette, keyed on <html data-palette>. */
export function paletteCss(): string {
  return PALETTES.map((p) => {
    const l = VARS(p.light, INK.light, '#FFFFFF'), d = VARS(p.dark, INK.dark, INK.dark)
    const decl = (['accent', 'data'] as const).flatMap((k) => l[k].map(([name, lv], i) => `${name}: light-dark(${lv}, ${d[k][i][1]});`))
    const surfaces = [['body', 0], ['surface', 1], ['card', 1], ['muted', 2], ['popover', 1]] as const
    decl.push(...surfaces.map(([n, i]) => `--color-background-${n}: light-dark(${p.paper.light[i]}, ${p.paper.dark[n === 'popover' ? 2 : i]});`),
      `--color-border: light-dark(${p.lines.light[0]}, ${p.lines.dark[0]});`, `--color-border-emphasized: light-dark(${p.lines.light[1]}, ${p.lines.dark[1]});`)
    // the theme re-declares tokens on [data-astryx-media] descendants, so override there too
    // Sierra also answers for a saved palette that no longer exists
    return `html${p.id === DEFAULT_PALETTE ? '' : `[data-palette="${p.id}"]`} :is([data-astryx-theme="ciara"], [data-astryx-media]) { ${decl.join(' ')} }`
  }).join('\n')
}
