import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { Profile } from './api'
import { parseCodes, parseSplit, Tools, whyNot } from './Tools'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })
const pick = (label: string | RegExp, option: string) => {  // Astryx Selector: open the combobox, then choose
  fireEvent.click(screen.getByRole('combobox', { name: label }))
  fireEvent.click(screen.getByRole('option', { name: option }))
}

const col = (name: string, physical_type: string, semantic_type: string, role = 'dimension', additive = 'non_additive') => ({ name, physical_type, semantic_type, role, additive })
const profile = {
  columns: [col('invoice_date', 'DATE', 'date', 'timestamp'), col('customer_id', 'VARCHAR', 'identifier', 'foreign_key'), col('variant', 'VARCHAR', 'category'),
    col('region', 'VARCHAR', 'category'), col('qty', 'BIGINT', 'count', 'measure', 'additive'),
    col('unit_price_inr', 'DOUBLE', 'money', 'measure')],
  candidate_metrics: [{ id: 'net_sales', name: 'Net sales', formula: '', confidence: 1, rationale: '', kind: 'sum' },
    { id: 'aov', name: 'Average order value', formula: '', confidence: 1, rationale: '', kind: 'ratio' }],
} as unknown as Profile

test('parseSplit reads group=share pairs and rejects bad input', () => {
  expect(parseSplit('A=0.5, B=0.5')).toEqual({ A: 0.5, B: 0.5 })
  expect(parseSplit('  ')).toBeUndefined()
  expect(() => parseSplit('A=x')).toThrow(/Expected split/)
})

test('compare sends the segment and expected split, then shows the result', async () => {
  const fetchMock = vi.fn((_url: string, _init?: RequestInit) => Promise.resolve({ ok: true, json: async () => ({
    kind: 'compare', run_id: 'c1', method: 'welch_t', rejected: [], planner: null, chart: null, warnings: [], errors: [], sentence: 'No clear difference.', report_url: null,
    result: { n: 10, n_dropped_missing_or_suppressed: 0, sampled: false, test: { name: 'Welch t', p: 0.5 }, effect: { kind: 'mean_difference', value: 1 } },
  }) }))
  vi.stubGlobal('fetch', fetchMock)
  render(<Tools datasetId="d1" profile={profile} />)
  expect(screen.queryByRole('combobox', { name: 'Group by' })).toBeNull()  // one question at a time
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  pick('Group by', 'variant')
  fireEvent.click(screen.getByRole('button', { name: 'More options' }))
  pick(/^Check within segment/, 'region')  // the name ends with "Optional"
  fireEvent.change(screen.getByLabelText(/Expected split/), { target: { value: 'A=0.5, B=0.5' } })
  fireEvent.click(screen.getByRole('button', { name: 'Run' }))
  expect(await screen.findByText('No clear difference.')).toBeTruthy()
  const [url, init] = fetchMock.mock.calls[0]
  expect(url).toBe('/api/analyses/compare')
  expect(JSON.parse(String(init!.body))).toEqual({ dataset_id: 'd1', outcome: 'net_sales', group: 'variant', segment: 'region', expected_split: { A: 0.5, B: 0.5 } })
})

test('price and volume needs both periods before it runs', () => {
  render(<Tools datasetId="d1" profile={profile} />)
  fireEvent.click(screen.getByRole('radio', { name: 'Price and volume' }))
  for (const period of ['Base', 'Current']) {
    expect(screen.getByRole('button', { name: 'Next' }).getAttribute('aria-disabled')).toBe('true')
    const [from, to] = period === 'Base' ? ['2026-01-01', '2026-04-01'] : ['2026-04-01', '2026-07-01']
    fireEvent.change(screen.getByLabelText(`${period} period from`), { target: { value: from } })
    fireEvent.change(screen.getByLabelText(`${period} period to`), { target: { value: to } })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  }
  fireEvent.click(screen.getByRole('combobox', { name: 'Revenue' }))
  expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['net_sales', 'qty'])  // no ratio metric, no unit price
  fireEvent.keyDown(screen.getByRole('combobox', { name: 'Revenue' }), { key: 'Escape' })
  expect(screen.getByRole('button', { name: 'Run' }).getAttribute('aria-disabled')).not.toBe('true')
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect((screen.getByLabelText('Current period from') as HTMLInputElement).value).toBe('2026-04-01')  // going back keeps the answer
})

test('a tool the file cannot run says why; a customer the file does not make clear is asked for', () => {
  const text = { columns: [col('review_no', 'VARCHAR', 'identifier', 'primary_key'), col('feedback', 'VARCHAR', 'free_text')], candidate_metrics: [] } as unknown as Profile
  expect(whyNot('compare', text)).toBe('This file has no column of numbers')
  expect(whyNot('cohort', text)).toBe('This file has no date column')
  expect(whyNot('codebook', text)).toBeNull()
  expect(whyNot('codebook', { columns: [{ ...col('variant', 'VARCHAR', 'category'), distinct: 2 }], candidate_metrics: [] } as unknown as Profile)).toBe('This file has no column of written answers')
  expect(whyNot('bayes', profile)).toBe('This file has no yes/no column')
  expect((['compare', 'cohort', 'decompose', 'did', 'codebook'] as const).map((k) => whyNot(k, profile))).toEqual([null, null, null, null, null])

  const unsure = { ...profile, columns: [col('paid_on', 'DATE', 'date', 'timestamp'), col('sent_on', 'DATE', 'date', 'timestamp'), col('visit_ref', 'VARCHAR', 'identifier', 'foreign_key')] } as unknown as Profile
  render(<Tools datasetId="d1" profile={unsure} initial="cohort" />)
  expect(screen.getByText('Which column tells your customers apart?')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Next' }).getAttribute('aria-disabled')).toBe('true')
  pick('Customer column', 'visit_ref')
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  expect(screen.getByText('Which date should I go by?')).toBeTruthy()
})

test('parseCodes reads one theme a line and rejects a line without keywords', () => {
  expect(parseCodes('Delivery: late, delivery\n\nPrice: cheap')).toEqual([{ name: 'Delivery', keywords: ['late', 'delivery'] }, { name: 'Price', keywords: ['cheap'] }])
  expect(() => parseCodes('Delivery')).toThrow(/Name: keyword/)
})

test('text themes: the approved codebook is sent and the engine tables render', async () => {
  const fetchMock = vi.fn((_url: string, _init?: RequestInit) => Promise.resolve({ ok: true, json: async () => ({
    kind: 'report', tool: 'codebook', run_id: 'k1', warnings: [], report_url: null,
    report: { title: 'Themes', sentence: 'Counts are below.', scope: 'answered: 9', method: { lines: ['keywords'] }, checks: { 'counted by the engine': true }, assumptions: [],
      tables: [{ caption: 'Answers per theme', columns: [{ key: 'code', label: 'Theme', style: 'text' }, { key: 'share', label: 'Share', style: 'pct' }], rows: [{ code: 'Delivery', share: 0.25 }] }] },
  }) }))
  vi.stubGlobal('fetch', fetchMock)
  render(<Tools datasetId="d1" profile={profile} />)
  fireEvent.click(screen.getByRole('radio', { name: 'Text themes' }))
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  fireEvent.change(screen.getByLabelText(/^Themes/), { target: { value: 'Delivery: late' } })
  fireEvent.click(screen.getByRole('button', { name: 'Approve and count' }))
  expect(await screen.findByText('25%')).toBeTruthy()
  const [url, init] = fetchMock.mock.calls[0]
  expect(url).toBe('/api/analyses/codebook')
  expect(JSON.parse(String(init?.body))).toEqual({ dataset_id: 'd1', column: 'variant', codes: [{ name: 'Delivery', keywords: ['late'] }] })
})
