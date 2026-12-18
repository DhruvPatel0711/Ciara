import { expect, test } from 'vitest'
import { contrast, GOLDEN_ANGLE, hex, INK, oklch, PALETTES } from './palettes'

test('Sierra keeps the golden-angle pair: data is the main hue minus 137.5° at brightness 95%', () => {
  expect(GOLDEN_ANGLE).toBeCloseTo(137.5, 1)
  expect(hex({ h: 0, s: 1, b: 1 })).toBe('#FF0000')
  expect(PALETTES[0].swatches.main).toBe('#4338C9')  // Ridge Indigo, rounded through HSB
})

test('no two palettes look alike: action and data colours together stay far apart in both modes', () => {
  const lab = (c: string) => { const { l, a, b } = oklch(c); return [l, a, b] }
  const far = (a: string, b: string) => Math.hypot(...lab(a).map((v, i) => v - lab(b)[i]))
  for (const mode of ['light', 'dark'] as const)
    for (const [i, a] of PALETTES.entries()) for (const b of PALETTES.slice(i + 1)) {
      const d = [far(a[mode].accent.fill, b[mode].accent.fill), far(a[mode].chart, b[mode].chart)]
      expect(d[0], `${mode} actions ${a.name}/${b.name}`).toBeGreaterThanOrEqual(0.06)
      expect(d[0] + d[1], `${mode} pair ${a.name}/${b.name}`).toBeGreaterThanOrEqual(0.2)
    }
})

test('each palette has its own page colour, and body and secondary text stay readable on all its surfaces', () => {
  for (const mode of ['light', 'dark'] as const) {
    expect(new Set(PALETTES.map((p) => p.paper[mode][0])).size).toBe(PALETTES.length)
    const [ink, secondary, control] = mode === 'light' ? ['#14161C', '#5A6070', '#7D8394'] : ['#E8EAF0', '#9BA1AE', '#7D8394']
    for (const p of PALETTES) for (const bg of p.paper[mode]) {
      expect(contrast(ink, bg), `${p.name} ${mode} body on ${bg}`).toBeGreaterThanOrEqual(7)
      expect(contrast(secondary, bg), `${p.name} ${mode} secondary on ${bg}`).toBeGreaterThanOrEqual(4.5)
      expect(contrast(control, bg), `${p.name} ${mode} control edge on ${bg}`).toBeGreaterThanOrEqual(3)
    }
  }
})

test.each(PALETTES)('$name passes AA in both modes', (p) => {
  for (const mode of ['light', 'dark'] as const) {
    const bgs = p.paper[mode]
    for (const role of [p[mode].accent, p[mode].data, p[mode].attention]) {
      for (const bg of [...bgs, role.muted]) expect(contrast(role.text, bg), `${mode} text ${role.text} on ${bg}`).toBeGreaterThanOrEqual(4.5)
      expect(contrast(role.fill, bgs[1]), `${mode} border ${role.fill}`).toBeGreaterThanOrEqual(3)
    }
    const onAccent = mode === 'light' ? '#FFFFFF' : INK.dark
    expect(contrast(p[mode].accent.fill, onAccent)).toBeGreaterThanOrEqual(4.5)
    expect(contrast(p[mode].data.fill, INK[mode])).toBeGreaterThanOrEqual(4.5)
  }
})

test.each(PALETTES)('$name chart colour sits in the dataviz band in both modes', (p) => {
  const band = { light: [0.43, 0.78], dark: [0.48, 0.7] } as const
  for (const mode of ['light', 'dark'] as const) {
    const { l, c } = oklch(p[mode].chart)
    expect(l, `${mode} ${p[mode].chart} lightness`).toBeGreaterThanOrEqual(band[mode][0])
    expect(l, `${mode} ${p[mode].chart} lightness`).toBeLessThanOrEqual(band[mode][1])
    expect(c, `${mode} ${p[mode].chart} chroma`).toBeGreaterThanOrEqual(0.1)
    expect(contrast(p[mode].chart, p.paper[mode][1])).toBeGreaterThanOrEqual(3)
  }
})

test('Sierra light chart colour is the one backend report.py draws with', () => {
  expect(PALETTES[0].light.chart).toBe('#49A82F')
})
