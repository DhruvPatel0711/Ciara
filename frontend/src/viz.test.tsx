import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { Overview as OverviewData, Quality, Work } from './api'
import { Count, countAt } from './motion'
import { Overview } from './Overview'
import { BatteryColumns, ChatSheet, RangeMeter, RouteMap, StepFunnel, TickGauge } from './viz'
import { RowQuality } from './RowQuality'
import { YourWork } from './YourWork'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers() })
const serve = (body: Record<string, unknown>) => vi.stubGlobal('fetch', vi.fn((url: string) => Promise.resolve({ ok: true, json: async () => body[url] ?? null })))

test('a number counts up in its own format and ends on the exact text; dates and codes stay still', () => {
  expect(countAt('₹16,53,115', [0], 0.5)).toBe('₹8,26,558')
  expect(countAt('12.5% of 40', [0, 0], 1)).toBe('12.5% of 40')
  vi.useFakeTimers({ toFake: ['requestAnimationFrame', 'cancelAnimationFrame', 'performance'] })
  const quiet = window.matchMedia
  window.matchMedia = ((q: string) => ({ ...quiet(q), matches: false })) as typeof quiet
  try {
    const { container } = render(<><p><Count>₹16,53,115</Count></p><p><Count>2026-11-18</Count></p><p><Count>INV0042</Count></p></>)
    const [amount, date, code] = container.querySelectorAll('p')
    expect(amount.querySelector('.counting')!.textContent).toBe('₹0')
    expect(amount.querySelector('.hold > :not([aria-hidden])')!.textContent).toBe('₹16,53,115')  // a screen reader never hears the steps
    expect([date.textContent, code.textContent]).toEqual(['2026-11-18', 'INV0042'])
    act(() => { vi.advanceTimersByTime(1000) })
    expect(amount.innerHTML).toBe('₹16,53,115')
  } finally { window.matchMedia = quiet }
})

test('a number in the answer points at the cells the engine took it from', () => {
  const sentence = 'Net sales was ₹300. North led with ₹200, 66.7% of the total.'
  const span = (token: string, shown: string, value: number) => ({ token, shown, value, start: sentence.indexOf(shown), end: sentence.indexOf(shown) + shown.length })
  render(<ChatSheet title="Net sales by region" sentence={sentence} columns={['region', 'Net sales (₹)', 'Rows']} lead={{ column: 1, row: 1, total: [0, 1] }}
    spans={[span('total', '₹300', 300), span('top_value', '₹200', 200), span('top_share', '66.7%', 2 / 3)]}
    rows={[[{ text: 'South' }, { text: '₹100', value: 100, n: true }, { text: '4', n: true }], [{ text: 'North' }, { text: '₹200', value: 200, n: true }, { text: '9', n: true }]]} />)
  const lit = () => [...document.querySelectorAll('[data-from]')].map((c) => c.textContent)
  fireEvent.click(screen.getByRole('button', { name: '₹300, show its cells' }))
  expect(lit()).toEqual(['₹100', '₹200'])
  fireEvent.click(screen.getByRole('button', { name: '66.7%, show its cell' }))
  expect(lit()).toEqual(['₹200'])
  expect(document.querySelector('.answer')!.textContent).toBe(sentence)
  fireEvent.click(screen.getByRole('button', { name: 'Hide the table' }))
  expect(screen.queryByRole('grid')).toBeNull()
})

test('picked states show engine values: the baseline gap, the new 100%, the swapped gauge', () => {
  render(<><BatteryColumns label="Median" format="inr" rows={[{ name: 'Store', value: 900 }, { name: 'App', value: 600 }]} gaps={{ Store: { Store: 0, App: -301 }, App: { Store: 301, App: 0 } }} />
    <StepFunnel steps={[{ times: 1, customers: 50, left: 30, share_of: [1, 2.5] }, { times: 2, customers: 20, left: null, share_of: [0.4, 1] }]} />
    <TickGauge columns={[{ name: 'city', filled: 1234, share: 0.41 }]} /></>)
  fireEvent.click(screen.getByRole('button', { name: /^Store/ }))
  expect(screen.getByRole('button', { name: /^App/ }).textContent).toContain('−₹301')  // the engine's gap, not 900 − 600
  expect(screen.getByRole('button', { name: /^Bought/ }).textContent).toContain('100%')
  fireEvent.click(screen.getByRole('button', { name: /^2\+ days/ }))
  expect(screen.getByRole('button', { name: /^Bought/ }).textContent).toContain('250%')
  expect(screen.getByRole('button', { name: /30 left/ })).toBeTruthy()
  const dial = screen.getByRole('button', { name: /city/ })
  expect(dial.querySelector('strong')!.textContent).toBe('41%')
  fireEvent.click(dial)
  expect(dial.querySelector('strong')!.textContent).toBe('1,234')
})

test('a zone lists its rows by number and missing column; a stop on the route lights the way to it', () => {
  const zone = (name: string, lo: number, rows = 0, examples: Quality['zones'][number]['examples'] = [], more = 0) => ({ name, lo, hi: lo + 25, rows, more, examples })
  const { container } = render(<><RangeMeter q={{ rows: 12, filled_share: 0.9, columns: [], zones: [zone('Poor', 0), zone('Low', 25, 11, [{ row: 3, missing: ['city', 'price'] }], 10), zone('Fair', 50), zone('Good', 75, 1)] }} />
    <RouteMap stops={[{ kind: 'file', name: 'a.csv', did: 'Uploaded', at: null, rows: 12, from: [0] }, { kind: 'side', name: 'b.csv', did: 'Uploaded', at: null, rows: 3, from: [1] },
      { kind: 'join', name: 'Joined', did: 'Matched on id', at: null, rows: 12, from: [0, 1, 2] }, { kind: 'answer', name: 'Answer', did: 'net sales', at: null, rows: 4, from: [0, 1, 2, 3] }]} /></>)
  fireEvent.click(screen.getByRole('button', { name: 'Low, 25 to 50%, 11 rows' }))
  expect(within(screen.getByRole('region', { name: 'Low rows' })).getAllByRole('listitem').map((l) => l.textContent)).toEqual(['Row 3: no city, price', 'and 10 more'])
  fireEvent.click(screen.getByRole('button', { name: 'b.csv' }))
  expect([...container.querySelectorAll('g[data-path]')].map((g) => g.getAttribute('data-path'))).toEqual(['off', 'on', 'off', 'off'])
  expect(container.querySelector('.stop-card')!.textContent).toContain('Rows3')
})

test('the overview shows the average, then the month you pick, and sorts a group table', async () => {
  const values = (n: number) => ({ net_sales: n, order_count: n / 100 })
  const data: OverviewData = { metrics: [{ id: 'net_sales', name: 'Net sales', format: 'inr' }, { id: 'order_count', name: 'Orders', format: 'num' }],
    days: ['01', '02', '03'].map((d, i) => ({ day: `2026-11-${d}`, values: values((i + 1) * 100) })), months: [{ month: '2026-10-01', values: values(500) }, { month: '2026-11-01', values: values(700) }],
    averages: values(612), weekdays: [{ name: 'Monday', value: 400 }, { name: 'Tuesday', value: 800 }],
    groups: [{ column: 'region', ask: 'net sales by region', rows: [{ name: 'North', rows: 3, value: 900 }, { name: 'East', rows: 8, value: 300 }] }, { column: 'channel', ask: 'net sales by channel', rows: [] }],
    asks: { total: 'net sales', month: 'net sales by month', day: 'net sales by day', weekday: null, second: 'orders by day' }, totals: null }
  serve({ '/api/datasets/d/overview': data })
  const onAsk = vi.fn(), { container } = render(<Overview datasetId="d" filename="sales.csv" onAsk={onAsk} />)
  await screen.findByRole('heading', { name: 'sales.csv at a glance' })
  const panel = await vi.waitFor(() => container.querySelector('aside') ?? Promise.reject(new Error('not yet')))
  expect(panel.textContent).toContain('₹612')  // the engine's average, not one worked out here
  fireEvent.click(screen.getByRole('button', { name: /October 2026/ }))
  expect(panel.textContent).toContain('₹500')
  expect(screen.getByRole('button', { name: 'Tuesday, ₹800' }).getAttribute('aria-pressed')).toBe('true')  // starts on the best day
  const names = () => within(screen.getByRole('table')).getAllByRole('row').slice(1).map((r) => r.querySelector('td')!.textContent)
  expect(names()).toEqual(['North', 'East'])
  fireEvent.click(screen.getByRole('button', { name: 'Rows' }))
  expect(names()).toEqual(['East', 'North'])
  const asks = () => screen.getAllByRole('button', { name: /^Ask in Chat/ }).map((b) => b.getAttribute('aria-label'))
  expect(asks()).toEqual(['Ask in Chat: net sales by month', 'Ask in Chat: net sales by day', 'Ask in Chat: net sales by region', 'Ask in Chat: orders by day'])  // no question the rules cannot read back
  fireEvent.click(screen.getByRole('button', { name: 'Channel' }))
  fireEvent.click(screen.getByRole('button', { name: 'Ask in Chat: net sales by channel' }))  // the card asks about the tab it shows
  expect(onAsk).toHaveBeenCalledWith('d', 'net sales by channel')
})

test('a file with nothing to draw over time still shows its figures', async () => {
  serve({ '/api/datasets/d/overview': { metrics: [{ id: 'customers', name: 'Customers', format: 'num' }], days: [], months: [], averages: {}, weekdays: [], groups: [],
    asks: { total: 'customers', month: null, day: null, weekday: null, second: null }, totals: { customers: 13812 } } satisfies OverviewData })
  const { container } = render(<Overview datasetId="d" filename="reviews.csv" onAsk={() => {}} />)
  await screen.findByRole('heading', { name: 'The whole file' })
  await vi.waitFor(() => expect(container.querySelector('.totals')!.textContent).toBe('Customers13,812'))
  expect(screen.getByRole('button', { name: 'Ask in Chat: customers' })).toBeTruthy()
})

test('your questions: ask one again, switch the period, read the running count', async () => {
  const item = { id: 'r', at: '2026-12-18T10:00:00+05:30', question: 'net sales by region', ask: 'net sales by region', state: 'checked' as const, dataset_id: 'd', filename: 'sales.csv', rows: 12, problem: null, sentence: 'North led.', report_url: '/r.html' }
  const work: Work = { total: 3, states: [{ name: 'Checked', count: 2, share: 0.667 }, { name: 'Waiting', count: 1, share: 0.333 }, { name: 'Failed', count: 0, share: 0 }],
    files: { Monthly: { count: 9, delta: 2, days: 30, items: ['a.csv'], more: 8 }, Weekly: { count: 4, delta: -1, days: 7, items: ['b.csv'], more: 3 } }, recent: [item],
    tally: [{ name: 'Asked', count: 30, ticks: [10, 20, 30], items: ['q1'], more: 29 }, { name: 'Checked', count: 2, ticks: [1, 2], items: ['q1', 'q2'], more: 0 }, { name: 'Exported', count: 0, ticks: [], items: [], more: 0 }] }
  serve({ '/api/work': work })
  const onAsk = vi.fn(), onWatch = vi.fn()
  render(<YourWork file={{ id: 'd', filename: 'sales.csv' }} onAsk={onAsk} onWatch={onWatch} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Ask again: net sales by region' }))
  expect(onAsk).toHaveBeenCalledWith('d', 'net sales by region')
  expect(screen.getByRole('link', { name: /Open the report/ }).getAttribute('href')).toBe('/r.html')
  const asked = screen.getByRole('button', { name: /^Asked/ })
  fireEvent.keyDown(asked, { key: 'ArrowRight' })
  fireEvent.keyDown(asked, { key: 'ArrowRight' })
  expect(asked.textContent).toContain('20 of 30')
  fireEvent.click(screen.getByRole('combobox', { name: 'Period' }))
  fireEvent.click(screen.getByRole('option', { name: 'Weekly' }))
  expect(screen.getByText(/Last 7 days/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Set it up' }))
  expect(onWatch).toHaveBeenCalledTimes(1)  // the button sits on a card that is pressable too
})

test('a file whose saved card no longer fits it says so on Files', async () => {
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: false, statusText: 'x', json: async () => ({ detail: { code: 'CARD_OUTDATED', message: 'Upload the file again to use it.' } }) })))
  render(<RowQuality datasetId="d" />)
  expect((await screen.findByRole('alert')).textContent).toBe('Upload the file again to use it.')
})
