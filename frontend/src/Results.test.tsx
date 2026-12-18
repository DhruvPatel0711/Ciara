import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { Run } from './api'
import { Result } from './Results'

vi.mock('plotly.js-dist-min', () => ({ default: { react: vi.fn(), purge: vi.fn() } }))
afterEach(cleanup)

const chart = { spec: { title: 'Net sales: November 2026 against earlier periods', alt_text: 'Bar chart' }, figure: { data: [], layout: {} } }

test('period change shows percent change per earlier period and the incomplete-period warning', () => {
  const run = {
    kind: 'aggregate', planner: null, run_id: 'r1', assumptions: [], chart, checks: {}, errors: [], report_url: '/api/analyses/r1/report.html',
    sentence: 'Net sales rose against October 2026.',
    warnings: [{ code: 'PERIOD_INCOMPLETE', message: 'November 2026 is not complete.' }, { code: 'NO_SEASONAL_BASELINE', message: 'No data for November 2025.' }],
    result: {
      columns: ['period', 'net_sales', 'row_count'],
      rows: [{ period: 'November 2026', key: 'current', net_sales: 1200, row_count: 10 }, { period: 'October 2026', key: 'previous', net_sales: 1000, row_count: 9 }],
      metadata: { metric: 'Net sales', metric_id: 'net_sales', pct_change: { previous: 0.2, last_year: null } },
    },
  } as unknown as Run
  render(<Result run={run} />)
  expect(screen.getByText('PERIOD_INCOMPLETE')).toBeTruthy()
  expect(screen.getByText('NO_SEASONAL_BASELINE')).toBeTruthy()
  expect(screen.getByText('Current vs this period')).toBeTruthy()
  expect(screen.getByText('20%')).toBeTruthy()
})

test('forecast marks forecast months and shows their 95% range; history rows have none', () => {
  const run = {
    kind: 'aggregate', planner: null, run_id: 'f1', assumptions: [], chart, checks: {}, errors: [], report_url: '/api/analyses/f1/report.html',
    sentence: 'Net sales for Dec 2026 is forecast.', warnings: [],
    result: {
      columns: ['month', 'net_sales', 'kind', 'lo', 'hi', 'seasonal', 'row_count'],
      rows: [{ month: 'Nov 2026', kind: 'actual', net_sales: 1000, lo: null, hi: null, row_count: 90 },
             { month: 'Dec 2026', kind: 'forecast', net_sales: 1200, lo: 1100, hi: 1300, row_count: null }],
      metadata: { metric: 'Net sales', metric_id: 'net_sales', model: 'ets' },
    },
  } as unknown as Run
  render(<Result run={run} />)
  expect(screen.getByText('Dec 2026 (forecast)')).toBeTruthy()
  expect(screen.getByText('95% range')).toBeTruthy()
  expect(screen.getByText(/1,100 to .*1,300/)).toBeTruthy()
})

test('a total points only at the rows it adds up: forecast months, and none for an average', () => {
  const run = (metadata: object, rows: object[]) => ({
    kind: 'aggregate', planner: null, run_id: 't1', assumptions: [], chart, checks: {}, errors: [], report_url: null, warnings: [],
    sentence: 'It is 2,500.', spans: [{ token: 'total', start: 6, end: 11, value: 2500, shown: '2,500' }],
    result: { columns: ['month', 'net_sales'], rows, metadata: { metric: 'Net sales', metric_id: 'net_sales', ...metadata } } }) as unknown as Run
  const months = [{ month: 'Nov 2026', kind: 'actual', net_sales: 1000 }, { month: 'Dec 2026', kind: 'forecast', net_sales: 1200 }, { month: 'Jan 2027', kind: 'forecast', net_sales: 1300 }]
  const { unmount } = render(<Result run={run({ model: 'ets', additive: true }, months)} />)
  fireEvent.click(screen.getByRole('button', { name: '2,500, show its cells' }))
  expect([...document.querySelectorAll('[data-from]')].map((c) => c.textContent)).toEqual(['₹1,200', '₹1,300'])
  unmount()
  render(<Result run={run({ additive: false }, months.map(({ kind: _, ...r }) => r))} />)
  expect(screen.queryByRole('button', { name: /2,500/ })).toBeNull()
})

test('a count is not money, a single number has no chart, and a top 2 does not claim to be the total', () => {
  const run = (rows: object[], rows_in_scope: number, spans: object[], sentence: string) => ({
    kind: 'aggregate', planner: null, run_id: 'n1', assumptions: [], chart: null, checks: {}, errors: [], report_url: null, sentence, spans,
    result: { columns: ['state', 'rows', 'row_count'], rows, metadata: { metric: 'Rows', metric_id: 'rows', format: 'num', unit: null, additive: true, rows_in_scope } } }) as unknown as Run
  const total = { token: 'total', start: 6, end: 8, value: 90, shown: '90' }
  const { unmount } = render(<Result run={run([{ state: 'SP', rows: 50, row_count: 50 }, { state: 'RJ', rows: 20, row_count: 20 }], 90, [total], 'Rows: 90.')} />)
  expect(document.body.textContent).not.toContain('₹')
  expect(screen.queryByRole('button', { name: /^90, show/ })).toBeNull()
  unmount()
  render(<Result run={run([{ state: 'All rows', rows: 90, row_count: 90 }], 90, [total], 'Rows: 90.')} />)
  expect(screen.getByRole('button', { name: '90, show its cell' })).toBeTruthy()
})

test('compare shows the sample-ratio check and the within-segment table', () => {
  const run = {
    kind: 'compare', run_id: 'c1', method: 'welch_t', rejected: [], planner: null, chart: null, warnings: [{ code: 'SIMPSON_REVERSAL', message: 'Opposite sign inside every segment.' }],
    errors: [], sentence: 'A and B differ.', report_url: '/api/analyses/c1/report.html',
    result: {
      n: 200, n_dropped_missing_or_suppressed: 0, sampled: false, test: { name: 'Welch t', p: 0.01 }, effect: { kind: 'mean_difference', value: 5 },
      srm: { p: 0.8, observed: { A: 101, B: 99 }, expected: { A: 100, B: 100 } },
      segments: [{ segment: 'North', a: 'A', b: 'B', mean_a: 10, mean_b: 12, difference: -2, n: 100 }],
    },
  } as unknown as Run
  render(<Result run={run} />)
  expect(screen.getByText(/Groups split as designed/).textContent).toContain('A 101 vs 100 expected')
  expect(screen.getByText('Within each segment')).toBeTruthy()
  expect(screen.getByText('SIMPSON_REVERSAL')).toBeTruthy()
})

test('cohort shows the retention grid, pooled rates, method, checks and exports', () => {
  const run = {
    kind: 'cohort', run_id: 'k1', report_url: '/api/analyses/k1/report.html',
    result: {
      columns: ['cohort', 'customers', 'month_0', 'month_1'], method: 'Cohort = month of first purchase.', last_month: '2026-02', total_customers: 30,
      rows: [{ cohort: '2026-01', customers: 20, month_0: 1, month_1: 0.25 }, { cohort: '2026-02', customers: 10, month_0: 1 }],
      pooled: [{ month: 0, at_risk: 30, active: 30, retention: 1 }, { month: 1, at_risk: 20, active: 5, retention: 0.25 }],
    },
  } as unknown as Run
  render(<Result run={run} />)
  expect(screen.getByText('Retention by cohort (share of the cohort active)')).toBeTruthy()
  expect(screen.getAllByText('25%', { selector: 'td' })).toHaveLength(2)
  expect(screen.getByText(/pooled rate divides by customers at risk/)).toBeTruthy()
  expect(screen.getByText('Download PDF').getAttribute('href')).toBe('/api/analyses/k1/report.pdf')
})

test('price/volume shows a bridge that adds up and per-item effects', () => {
  const b = { volume: 300, price: -100, new: 50, lost: -50 }
  const run = {
    kind: 'decomposition', run_id: 'd1', report_url: '/api/analyses/d1/report.html',
    result: { method: 'volume = (q1 − q0) × p0', reconciled: true, totals: { ...b, base: 1000, current: 1200, change: 200 },
      rows: [{ item: 'Grocery', revenue_base: 1000, revenue_current: 1200, change: 200, ...b }] },
  } as unknown as Run
  render(<Result run={run} />)
  expect(screen.getByText('Bridge from base to current')).toBeTruthy()
  expect(screen.getAllByText('+₹300')).toHaveLength(2)
  expect(screen.getByText(/equals the total change/).className).toBe('ok')
  expect(screen.getByText('Download Excel').getAttribute('href')).toBe('/api/analyses/d1/report.xlsx')
})

test('a blocked report shows each code with its message and what to do; money outcomes get ₹', () => {
  const run = {
    kind: 'compare', run_id: 'c2', method: 'welch_t', rejected: [], planner: null, chart: null, warnings: [], sentence: 'Store spends 12 more.', report_url: null, unit: 'INR',
    errors: [{ code: 'CLAIM_EVIDENCE_MISMATCH', message: "Unbound number '12' at 13" }],
    result: { n: 10, n_dropped_missing_or_suppressed: 0, sampled: false, test: { name: 'Welch t', p: 0.5 }, effect: { kind: 'mean_difference', value: 1200 },
      describe: [{ channel: 'Store', n: 5, mean: 1500, median: 1400, q1: 1000, q3: 2000 }] },
  } as unknown as Run
  render(<Result run={run} />)
  expect(screen.getByText('Report blocked')).toBeTruthy()
  const item = screen.getAllByText('CLAIM_EVIDENCE_MISMATCH').at(-1)!.closest('li')!
  expect(item.textContent).toContain("Unbound number '12' at 13")
  expect(item.textContent).toContain('Ask again in other words')
  expect(screen.queryByRole('button', { name: 'Pin to dashboard' })).toBeNull()
  expect(screen.getByText('₹1,400')).toBeTruthy()  // group median in rupees
  expect(screen.getByText('₹1,200')).toBeTruthy()  // the gap
})

test('a pie is drawn from the engine shares, with Pin at the top; a full analysis says what it found about the file', () => {
  const run = { kind: 'aggregate', run_id: 'p1', planner: null, assumptions: [], errors: [], checks: {}, report_url: null, sentence: 'Sales by city.', about: ['3,000 rows and 13 columns.'],
    result: { columns: ['city', 'sales', 'row_count'], rows: [{ city: 'Pune', sales: 75, row_count: 3 }, { city: 'Other', sales: 25, row_count: 1 }],
      metadata: { metric: 'Sales', metric_id: 'sales', format: 'num', chart: 'pie', total: 100, shares: { Pune: 0.75, Other: 0.25 } } },
    chart: { spec: { title: 'Sales by city', alt_text: 'Bar chart of sales' }, figure: { data: [], layout: {} } } }
  const { container } = render(<Result run={run as never} />)
  expect(within(screen.getByRole('group', { name: 'Sales by city, share of the total' })).getAllByRole('button').map((b) => b.textContent)).toEqual(['Pune 75%', 'Other 25%'])
  expect(screen.queryByRole('figure', { name: 'Bar chart of sales' })).toBeNull()
  expect(screen.getByText('3,000 rows and 13 columns.')).toBeTruthy()
  expect(container.querySelector('.result')!.firstElementChild!.textContent).toBe('Pin to dashboard')
})
