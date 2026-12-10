import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { Ask } from './Ask'

vi.mock('plotly.js-dist-min', () => ({ default: { react: vi.fn(), purge: vi.fn() } }))
vi.mock('thinking-orbs', () => ({ ThinkingOrb: () => null }))
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const run = {
  run_id: 'r1',
  assumptions: ['Net sales = working definition'],
  result: { columns: ['region', 'net_sales', 'row_count'], rows: [{ region: 'North', net_sales: 1653115, row_count: 40 }], metadata: { metric: 'Net sales', metric_id: 'net_sales' } },
  chart: { spec: { title: 'Net sales by region', alt_text: 'Bar chart' }, figure: { data: [], layout: {} } },
  sentence: 'North led with ₹16,53,115.',
  checks: { 'chart values equal table values': true },
  errors: [],
  report_url: '/api/analyses/r1/report.html',
}

test('asks the question and shows the bound sentence, Indian-format table and report link', async () => {
  const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => run })
  vi.stubGlobal('fetch', fetchMock)
  render(<Ask datasetId="d1" suggestions={['net sales by region last quarter', 'net sales by channel']} />)
  fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
  expect(await screen.findByText(run.sentence)).toBeTruthy()
  expect(screen.getByText('₹16,53,115')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Open HTML report' }).getAttribute('href')).toBe(run.report_url)
  expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ dataset_id: 'd1', question: 'net sales by region last quarter' })
})

test('a suggestion chip fills the question box', () => {
  render(<Ask datasetId="d1" suggestions={['net sales by region last quarter', 'net sales by channel']} />)
  fireEvent.click(screen.getByRole('button', { name: 'net sales by channel' }))
  expect((screen.getByLabelText('Ask about this file') as HTMLInputElement).value).toBe('net sales by channel')
})

test('shows the error code when the engine asks for clarification', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, statusText: 'x', json: async () => ({ detail: { code: 'NEEDS_CLARIFICATION', message: 'Which period?' } }) }))
  render(<Ask datasetId="d1" suggestions={['net sales by region']} />)
  fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
  expect((await screen.findByRole('alert')).textContent).toBe('NEEDS_CLARIFICATION: Which period?')
})
