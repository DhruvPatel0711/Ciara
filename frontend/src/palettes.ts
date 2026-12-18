// Colour palettes from one golden-ratio rule (HSB):
//   Main   = the brand hue H (actions, links, focus, orbs)
//   Accent = H − 137.5° (the golden angle), brightness 95%   → data colour (charts, ok state)
//   Light  = Main, saturation × 0.382 (cut by 61.8%), brightness 81% → actions in dark mode
//   Dark   = Main, brightness × 0.382                          → action tint in dark mode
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

// Neutrals (fixed, from the U2 theme) and Sierra Ember.
export const PAPER = { light: ['#F0F1F3', '#FFFFFF', '#EFF1F5'], dark: ['#0E1014', '#161920', '#1C2029'] }
export const INK = { light: '#14161C', dark: '#0E1014' }
// Chart neutrals from the theme: text, secondary text (context series such as "Actual") and gridlines.
export const CHART_INK = {
  light: { text: '#14161C', muted: '#5A6070', grid: '#E3E6EC' },
  dark: { text: '#E8EAF0', muted: '#9BA1AE', grid: '#262A33' },
}

/** OKLCH lightness and chroma, as the dataviz palette validator measures them. */
export function oklch(c: string): { l: number; c: number } {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const v = parseInt(c.slice(i, i + 2), 16) / 255
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
  })
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  const A = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s, B = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
  return { l: 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, c: Math.hypot(A, B) }
}
const EMBER = {
  light: { fill: '#F06A3C', text: '#C2410C', muted: '#FDEEE8' },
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
  swatches: { main: string; accent: string; light: string; dark: string }  // the rule's raw output
  light: { accent: Role; data: Role; attention: Role; chart: string }
  dark: { accent: Role; data: Role; attention: Role; chart: string }  // chart: the data colour for marks (dataviz band and chroma)
}

export function makePalette(id: string, name: string, main: Hsb): Palette {
  const accent = { h: main.h - GOLDEN_ANGLE, s: main.s, b: 0.95 }
  const tint = (c: Hsb) => hex({ h: c.h, s: c.s * CUT * CUT, b: 1 })  // very light background tint
  const light = (c: Hsb) => ({ h: c.h, s: c.s * CUT, b: 0.81 })
  const dark = (c: Hsb) => ({ h: c.h, s: c.s, b: c.b * CUT * CUT })  // ×0.382², dark enough to hold light text

  const lightRole = (c: Hsb, whiteText: boolean): Role => {
    const muted = tint(c)
    const text = fit(c, (x) => ok(x, [...PAPER.light, muted], 4.5), 'darker')
    // fill holds white text (actions) or ink text (data); either way it must stand 3:1 off white as a border
    const fill = whiteText ? text : fit(c, (x) => contrast(x, INK.light) >= 4.5 && contrast(x, '#FFFFFF') >= 3, 'darker')
    return { fill, text, muted }
  }
  const darkRole = (c: Hsb): Role => {
    const muted = hex(dark(c))
    const text = fit(light(c), (x) => ok(x, [...PAPER.dark, muted], 4.5), 'lighter')
    return { fill: text, text, muted }
  }
  return {
    id, name,
    swatches: { main: hex(main), accent: hex(accent), light: hex(light(main)), dark: hex({ ...main, b: main.b * CUT }) },
    light: { accent: lightRole(main, true), data: lightRole(accent, false), attention: EMBER.light, chart: lightRole(accent, false).fill },
    // the dark data role is a pale text tint; marks need full saturation, darkened into the dark lightness band (OKLCH L ≤ 0.70)
    dark: { accent: darkRole(main), data: darkRole(accent), attention: EMBER.dark,
      chart: fit({ h: accent.h, s: main.s, b: 0.8 }, (x) => oklch(x).l <= 0.7 && contrast(x, PAPER.dark[1]) >= 3, 'darker') },
  }
}

// Main hues walk the golden angle from Ridge Indigo (244.5°). Hues whose main or accent would land in the warm
// band of Ember (345°–60°) are skipped, so actions and data never look like a warning.
const S = 0.72, B = 0.79  // Ridge Indigo #4338CA
export const PALETTES: Palette[] = [
  ['sierra', 'Sierra', 244.5], ['orchid', 'Orchid', 297], ['olive', 'Olive', 74.5], ['glacier', 'Glacier', 212],
  ['cobalt', 'Cobalt', 264.5], ['fuchsia', 'Fuchsia', 317], ['meadow', 'Meadow', 94.5], ['harbour', 'Harbour', 232],
  ['amethyst', 'Amethyst', 284.5], ['lagoon', 'Lagoon', 199.5], ['rose', 'Rose', 337],
].map(([id, name, h]) => makePalette(id as string, name as string, { h: h as number, s: S, b: B }))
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
    // the theme re-declares tokens on [data-astryx-media] descendants, so override there too
    return `html[data-palette="${p.id}"] :is([data-astryx-theme="ciara"], [data-astryx-media]) { ${decl.join(' ')} }`
  }).join('\n')
}
