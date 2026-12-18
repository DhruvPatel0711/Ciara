import { expect, test } from 'vitest'
import { toModel, values } from './Chart'

const b64 = (a: Float64Array) => btoa(String.fromCharCode(...new Uint8Array(a.buffer)))

test('values decodes Plotly binary arrays and passes plain arrays through', () => {
  expect(values({ dtype: 'f8', bdata: b64(new Float64Array([6916971.85, 0.5])) })).toEqual([6916971.85, 0.5])
  expect(values(['North', 'West'])).toEqual(['North', 'West'])
  expect(values({ dtype: 'zz', bdata: 'AA==' })).toEqual([])  // unknown encoding: draw nothing rather than wrong numbers
})

test('toModel reads a bar figure: one row per category with its formatted label', () => {
  const m = toModel([{ type: 'bar', x: ['North', 'West'], y: { dtype: 'f8', bdata: b64(new Float64Array([10, 7.5])) }, text: ['₹10', '₹7.5'] }])
  expect(m).toEqual({ kind: 'bar', rows: [{ x: 'North', y: 10, label: '₹10' }, { x: 'West', y: 7.5, label: '₹7.5' }] })
})

test('toModel reads a box figure: quartiles per group, fences default to the quartiles', () => {
  const m = toModel([{ type: 'box', x: ['card', 'cash'], q1: [5, 4], median: [8, 6], q3: [12, 9], lowerfence: [5, 4], upperfence: [12, 9], mean: [9, 6.5] }])
  expect(m).toEqual({ kind: 'box', rows: [{ x: 'card', q1: 5, median: 8, q3: 12, lo: 5, hi: 12, mean: 9 }, { x: 'cash', q1: 4, median: 6, q3: 9, lo: 4, hi: 9, mean: 6.5 }] })
})

test('toModel reads a forecast: actual and forecast lines on one month axis, the closed band path split into lo and hi', () => {
  const m = toModel([
    { type: 'scatter', name: 'Actual', x: ['2026-01', '2026-02'], y: [100, 110] },
    { type: 'scatter', name: 'Forecast', x: ['2026-03', '2026-04'], y: [120, 125] },
    { type: 'scatter', name: '95% range', fill: 'toself', x: ['2026-03', '2026-04', '2026-04', '2026-03'], y: [130, 140, 110, 112] },
  ])
  expect(m).toEqual({ kind: 'line', names: { actual: 'Actual', forecast: 'Forecast', band: '95% range' }, rows: [
    { x: '2026-01', actual: 100 }, { x: '2026-02', actual: 110 },
    { x: '2026-03', forecast: 120, band: [112, 130] }, { x: '2026-04', forecast: 125, band: [110, 140] },
  ] })
})
