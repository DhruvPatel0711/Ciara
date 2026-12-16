import { expect, test } from 'vitest'
import { themeFigure } from './Chart'
import { PALETTES } from './palettes'

test('themeFigure recolours Sierra by role, keeps axis titles and never uses Ember', () => {
  const data = [
    { type: 'scatter', name: 'Actual', line: { color: '#5a6070' } },
    { type: 'scatter', name: 'Forecast', line: { color: '#49A82F', dash: 'dash' } },
    { type: 'scatter', name: '95% range', fillcolor: '#49A82F33' },
  ] as Plotly.Data[]
  const layout = { yaxis: { title: { text: 'Net sales (₹)' }, rangemode: 'tozero' } } as Partial<Plotly.Layout>
  const p = PALETTES[1]
  const fig = themeFigure(data, layout, p.id, 'dark')
  const json = JSON.stringify(fig)
  expect(fig.layout.yaxis).toMatchObject({ title: { text: 'Net sales (₹)' }, rangemode: 'tozero', gridcolor: '#262A33' })
  expect(json).toContain(`"fillcolor":"${p.dark.chart}33"`)
  expect(json).toContain('#9BA1AE')
  expect(json).not.toMatch(/#49A82F|#5A6070/i)
  expect(json.toUpperCase()).not.toContain(p.dark.attention.fill)
})
