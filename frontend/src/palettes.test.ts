import { expect, test } from 'vitest'
import { contrast, GOLDEN_ANGLE, hex, INK, oklch, PALETTES, PAPER } from './palettes'

test('golden rule swatches: accent is the main hue minus 137.5° at brightness 95%', () => {
  expect(GOLDEN_ANGLE).toBeCloseTo(137.5, 1)
  expect(hex({ h: 0, s: 1, b: 1 })).toBe('#FF0000')
  expect(PALETTES[0].swatches.main).toBe('#4338C9')  // Ridge Indigo, rounded through HSB
  expect(PALETTES).toHaveLength(11)
})

test.each(PALETTES)('$name passes AA in both modes', (p) => {
  for (const mode of ['light', 'dark'] as const) {
    const bgs = PAPER[mode]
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
    expect(contrast(p[mode].chart, PAPER[mode][1])).toBeGreaterThanOrEqual(3)
  }
})

test('Sierra light chart colour is the one backend report.py draws with', () => {
  expect(PALETTES[0].light.chart).toBe('#49A82F')
})
