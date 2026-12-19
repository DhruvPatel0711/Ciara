import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { Dashboard } from './Dashboard'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const tile = (last: object) => ({ id: 't1', title: 'net sales by region', kind: 'aggregate', dataset_id: 'd', runs: 2, last })
const board = (last: object) => ({ id: 'b', name: 'My dashboard', last_refresh_run_id: null, tiles: [tile(last)] })

test('refresh shows before, now and the engine delta; a failed tile shows its error', async () => {
  const refreshed = board({ run_id: 'r2', at: '2026-12-11T10:00:00', status: 'complete', values: {}, error: null,
    changes: [{ key: 'North · net_sales', old: 100, new: 150.5, delta: 50.5, changed: true }, { key: 'South · net_sales', old: 7, new: 7, delta: 0, changed: false }] })
  let done = false  // after Refresh the server holds the refreshed board, so a 3 s poll under load returns it too
  const fetchMock = vi.fn((url: string) => Promise.resolve({ ok: true, json: async () => (url === '/api/dashboard/refresh' ? (done = true, refreshed) : done ? refreshed
    : board({ run_id: 'r1', at: '2026-12-11T09:00:00', status: 'failed', values: {}, changes: null, error: { code: 'COLUMN_NOT_FOUND', message: 'No column region' } })) }))
  vi.stubGlobal('fetch', fetchMock)
  render(<Dashboard />)
  expect((await screen.findByRole('alert')).textContent).toContain('COLUMN_NOT_FOUND')
  fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
  const table = await screen.findByRole('table', { name: 'Changed since last run' })
  const north = within(table).getByText('North · net_sales').closest('tr')!
  expect(north.textContent).toContain('+50.5')
  expect(screen.getByText(/1 value changed since the run before/)).toBeTruthy()
  expect(fetchMock.mock.calls.map((c) => c[0]).filter((u, i) => i < 1 || u !== '/api/dashboard')).toEqual(['/api/dashboard', '/api/dashboard/refresh'])  // polls may add GETs
})

test('a paused tile says why and that Refresh runs it anyway', async () => {
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => board({ run_id: null, at: '2026-12-11T10:00:00', status: 'paused', values: {}, changes: null,
    error: { code: 'TILE_COLUMN_MISSING', message: "Tile 'net sales by region' uses 'region', which the new data does not have." } }) })))
  render(<Dashboard />)
  const alert = await screen.findByRole('alert')
  expect(alert.textContent).toContain("uses 'region'")
  expect(alert.textContent).toContain('Press Refresh to run it anyway')
  expect(screen.getByText(/waiting for you/)).toBeTruthy()
})

test('a tile whose period moved says so and labels Before and Now', async () => {
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => board({ run_id: 'r3', at: '2026-12-11T10:00:00', status: 'complete', values: {}, error: null,
    period: 'Dec 2026', data_ends: '2026-12-31', period_moved: { from: 'Nov 2026', to: 'Dec 2026' },
    changes: [{ key: 'North · net_sales', old: 100, new: 120, delta: 20, changed: true }] }) })))
  render(<Dashboard />)
  expect((await screen.findByText(/Period moved: Nov 2026 → Dec 2026/)).textContent).toContain('different periods')
  expect(screen.getByRole('columnheader', { name: 'Before (Nov 2026)' })).toBeTruthy()
  expect(screen.getByRole('columnheader', { name: 'Now (Dec 2026)' })).toBeTruthy()
  expect(screen.getByText(/data to 31 Dec 2026/)).toBeTruthy()
})

test('tileState names each tile for its chip and the stat row', async () => {
  const { tileState } = await import('./Dashboard')
  const base = { run_id: 'r', at: '2026-12-11T10:00:00', values: {}, error: null }
  expect(tileState(tile(null as never) as never)).toBe('none')
  expect(tileState(tile({ ...base, status: 'failed', changes: null }) as never)).toBe('attention')
  expect(tileState(tile({ ...base, status: 'complete', changes: null }) as never)).toBe('first')
  expect(tileState(tile({ ...base, status: 'complete', changes: [{ key: 'N', old: 1, new: 2, delta: 1, changed: true }] }) as never)).toBe('changed')
  expect(tileState(tile({ ...base, status: 'complete', changes: [{ key: 'N', old: 1, new: 1, delta: 0, changed: false }] }) as never)).toBe('steady')
})

test('a tile draws the chart the engine made for its last run', async () => {
  const chart = { spec: { title: 'Net sales by region', alt_text: 'Bar chart of net sales by region' }, figure: { data: [], layout: {} } }
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => board({ run_id: 'r1', at: '2026-12-11T10:00:00', status: 'complete',
    values: { 'North · net_sales': 10 }, changes: null, error: null, chart }) })))
  render(<Dashboard />)
  expect(await screen.findByRole('figure', { name: 'Bar chart of net sales by region' })).toBeTruthy()
})

test('a bar tile leads with the highest row and ranks the rest from the engine cells; only metrics that add up get a share strip', async () => {
  const last = (metric: string) => ({ run_id: 'r2', at: '2026-12-11T10:00:00', status: 'complete', values: {}, error: null,
    changes: [{ key: `North · ${metric}`, old: 100, new: 150.5, delta: 50.5, changed: true }, { key: `South · ${metric}`, old: 7, new: 7, delta: 0, changed: false }],
    chart: { spec: { title: 't', alt_text: 'Bar chart', encoding: { y: { column: metric } } }, figure: { data: [{ type: 'bar', x: ['South', 'North'], y: [7, 150.5], text: ['₹7', '₹151'] }], layout: {} } } })
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => board(last('net_sales')) })))
  const { container } = render(<Dashboard />)
  const rows = within(await screen.findByRole('list', { name: 'net sales by region, ranked' })).getAllByRole('listitem').map((li) => li.textContent)
  expect(rows).toEqual(['North+50.5₹151', 'South₹7'])
  expect(container.querySelector('.lead')!.textContent).toContain('₹151 North, the highest')
  expect(container.querySelectorAll('.share i')).toHaveLength(2)
  cleanup()
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => board(last('aov')) })))
  const avg = render(<Dashboard />).container
  await screen.findByRole('list', { name: 'net sales by region, ranked' })
  expect(avg.querySelector('.share')).toBeNull()  // an average has no share of a whole
})

test('"Other" and empty cells never lead a tile, however big they are, and come last', async () => {
  const last = { run_id: 'r', at: '2026-12-11T10:00:00', status: 'complete', values: {}, error: null, changes: null, aside: ['Other', '(empty)'],
    chart: { spec: { title: 't', alt_text: 'Bar chart', encoding: { y: { column: 'customers' } } }, figure: { data: [{ type: 'bar', x: ['Other', 'SP', '(empty)', 'RJ'], y: [90, 42, 50, 13], text: ['90', '42', '50', '13'] }], layout: {} } } }
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => board(last) })))
  const { container } = render(<Dashboard />)
  const list = await screen.findByRole('list', { name: 'net sales by region, ranked' })
  expect(within(list).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['SP42', 'RJ13', 'Other90', '(empty)50'])
  expect(container.querySelector('.lead')!.textContent).toContain('42 SP, the highest')
  expect([...container.querySelectorAll<HTMLElement>('.meter i')].map((i) => parseFloat(i.style.width)).every((w) => w <= 100)).toBe(true)
})

test('each tile says its file and asks Chat about that file; one file can be shown alone', async () => {
  const done = { run_id: 'r', at: '2026-12-11T10:00:00', status: 'complete', values: {}, changes: null, error: null }
  const files = [{ id: 'd', filename: 'sales.csv', row_count: 10 }, { id: 'e', filename: 'sales.csv', row_count: 20 }, { id: 'f', filename: 'empty.csv', row_count: 5 }]
  const tiles = [{ ...tile(done), filename: 'sales.csv', ask: 'net sales by region' }, { ...tile(done), id: 't2', title: 'A/B of channel', dataset_id: 'e', filename: 'sales.csv', ask: null }]
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => ({ ...board(done), tiles }) })))
  const onAsk = vi.fn(), onOnly = vi.fn()
  const view = render(<Dashboard onAsk={onAsk} files={files} onOnly={onOnly} />)
  const named = await screen.findByRole('article', { name: /net sales by region/ }), tool = screen.getByRole('article', { name: /A\/B of channel/ })
  expect(within(named).getByText('sales.csv').closest('p')!.textContent).toBe('Follows sales.csv')
  fireEvent.click(within(named).getByRole('button', { name: 'Ask in Chat' }))
  fireEvent.click(within(tool).getByRole('button', { name: 'Open its file in Chat' }))
  expect(onAsk.mock.calls).toEqual([['d', 'net sales by region'], ['e', '']])
  fireEvent.click(screen.getByRole('combobox', { name: 'Show' }))
  expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['All files', 'sales.csv, 10 rows', 'sales.csv, 20 rows', 'empty.csv'])
  fireEvent.click(screen.getByRole('option', { name: 'sales.csv, 20 rows' }))
  expect(onOnly).toHaveBeenCalledWith('e')
  view.rerender(<Dashboard onAsk={onAsk} files={files} onOnly={onOnly} only={files[1]} />)
  expect(screen.getAllByRole('article')).toHaveLength(1)
  expect(screen.getByRole('article', { name: /A\/B of channel/ })).toBeTruthy()
  view.rerender(<Dashboard onAsk={onAsk} files={files} onOnly={onOnly} only={files[2]} />)
  expect(screen.queryByRole('article')).toBeNull()
  expect(screen.getByText(/Nothing pinned from empty.csv yet/)).toBeTruthy()
})

test('unpin sits at the top of a tile and Undo brings it back', async () => {
  const done = { run_id: 'r', at: '2026-12-11T10:00:00', status: 'complete', values: {}, changes: null, error: null }
  let on = true
  const fetchMock = vi.fn((url: string, init?: RequestInit) => { if (init?.method === 'DELETE') on = false; if (url.endsWith('/restore')) on = true
    return Promise.resolve({ ok: true, json: async () => ({ ...board(done), tiles: on ? [tile(done)] : [] }) }) })
  vi.stubGlobal('fetch', fetchMock)
  render(<Dashboard />)
  const unpin = await screen.findByRole('button', { name: 'Unpin net sales by region' })
  expect(unpin.closest('.tile-head')).toBeTruthy()
  fireEvent.click(unpin)
  fireEvent.click(await screen.findByRole('button', { name: 'Undo' }))
  expect(await screen.findByRole('article', { name: /net sales by region/ })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Undo' })).toBeNull()
  expect(fetchMock.mock.calls.some(([u]) => u === '/api/dashboard/tiles/t1/restore')).toBe(true)
})

test('a tile whose run carries the engine shares names each part of the total', async () => {
  const last = { run_id: 'r', at: '2026-12-11T10:00:00', status: 'complete', values: {}, error: null, changes: null, shares: { North: 0.956, South: 0.044 },
    chart: { spec: { title: 't', alt_text: 'Bar chart', encoding: { y: { column: 'net_sales' } } }, figure: { data: [{ type: 'bar', x: ['South', 'North'], y: [7, 150.5], text: ['₹7', '₹151'] }], layout: {} } } }
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => board(last) })))
  render(<Dashboard />)
  const rows = () => within(screen.getByRole('group', { name: 'net sales by region, share of the total' })).getAllByRole('button').map((b) => b.textContent)
  await screen.findByRole('group', { name: 'net sales by region, share of the total' })
  expect(rows()).toEqual(['North 95.6%', 'South 4.4%'])
  fireEvent.click(screen.getByRole('button', { name: 'Amounts' }))
  expect(rows()).toEqual(['North ₹151', 'South ₹7'])
  fireEvent.click(screen.getByRole('button', { name: /^South/ }))
  expect(document.querySelector('.ring-plot p')!.textContent).toBe('₹7South')  // the centre follows the part you pick
})
