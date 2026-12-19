import { render, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App'

vi.mock('plotly.js-dist-min', () => ({ default: { react: vi.fn(), purge: vi.fn() } }))
afterEach(() => vi.unstubAllGlobals())

test('shows the upload prompt and no status dot in the header when API is down', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('down')))
  render(<App />)
  expect(await screen.findByText('Press + in the box below, drop a file anywhere here, or open one on the Files screen.')).toBeTruthy()
  expect(within(screen.getByRole('banner')).queryByRole('img', { name: /API/ })).toBeNull()
})

test('opens on Files with the first-run screen when there are no files yet', async () => {
  const body: Record<string, unknown> = { '/api/health': { status: 'ok', db: 'ok', llm_provider: 'none' }, '/api/datasets': [] }
  vi.stubGlobal('fetch', vi.fn((path: string) => Promise.resolve({ ok: true, json: () => Promise.resolve(body[path] ?? []) })))
  const view = within(render(<App />).container)  // earlier tests' renders stay mounted in this file
  expect(await view.findByRole('heading', { name: 'Start with one sales file' })).toBeTruthy()
  expect(view.queryByText('Ask about a file')).toBeNull()
})

test('marks personal columns as Masked in the column profile', async () => {
  const col = (name: string) => ({ name, physical_type: 'VARCHAR', null_pct: 0, distinct: 3, min: null, max: null, mean: null, q50: null,
    semantic_type: 'category', role: 'dimension', role_confidence: 1, needs_confirmation: false, evidence: [], unit: null, additive: 'no' })
  const profile = { row_count: 3, columns: [col('email'), col('city')], preview: [], warnings: [], candidate_metrics: [],
    candidate_questions: [], reader: { kind: 'csv', read_path: 'x' }, masked_columns: ['email'] }
  const body: Record<string, unknown> = {
    '/api/health': { status: 'ok', db: 'ok', llm_provider: 'none' },
    '/api/datasets': [{ id: 'd1', filename: 'buyers.csv', row_count: 3 }],
    '/api/datasets/d1/profile': profile,
  }
  vi.stubGlobal('fetch', vi.fn((path: string) => Promise.resolve({ ok: true, json: () => Promise.resolve(body[path] ?? []) })))
  render(<App />)
  screen.getAllByRole('link', { name: 'Files' })[0].click()
  ;(await screen.findByText('buyers.csv')).click()  // opening goes to Chat; the card lives on Files
  await screen.findByRole('heading', { name: 'buyers.csv · 3 rows' })
  screen.getAllByRole('link', { name: 'Files' })[0].click()
  const badge = await screen.findByText('Masked')
  expect(badge.closest('tr')!.querySelector('.col-name')!.textContent).toBe('email')
  expect(badge.closest('table')!.querySelectorAll('tbody tr')).toHaveLength(2)
  expect(screen.getAllByText('Masked')).toHaveLength(1)
})

test('the upload box waits for the file list, so the first-run view cannot replace it and lose a chosen file', async () => {
  let answer = (_: unknown) => {}
  vi.stubGlobal('fetch', vi.fn((url: string) => url === '/api/datasets'
    ? new Promise((done) => { answer = (body) => done({ ok: true, json: async () => body }) })
    : Promise.resolve({ ok: true, json: async () => (url === '/api/health' ? { status: 'ok', db: 'ok', llm_provider: 'none' } : []) })))
  location.hash = '#/files'
  const { container } = render(<App />)
  const view = within(container)
  await view.findByRole('region', { name: 'Files' })
  expect(container.querySelector('input[type=file]')).toBeNull()
  answer([])
  expect(await view.findByRole('heading', { name: 'Start with one sales file' })).toBeTruthy()
  expect(container.querySelector('input[type=file]')).toBeTruthy()
})
