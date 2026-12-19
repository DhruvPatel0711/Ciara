import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { Ask, type Msg } from './Ask'

vi.mock('plotly.js-dist-min', () => ({ default: { react: vi.fn(), purge: vi.fn() } }))
afterEach(() => { cleanup(); vi.unstubAllGlobals() })
beforeEach(() => vi.stubGlobal('EventSource', class { addEventListener() {} close() {} }))  // run progress stream: tested in RunProgress.test

const plan = { plan_id: 'p1', action: { action: 'aggregate', question: 'q' }, steps: ['Add up Net sales for each region.'], assumptions: [], planner: null }
const ok = (body: unknown) => ({ ok: true, json: async () => body })
// plan first, then the run once Run is pressed
const routed = (result: unknown) => vi.fn((url: string) => Promise.resolve(ok(url.endsWith('/plan') ? plan : url.endsWith('/cancel') ? { status: 'cancelled' } : result)))
// no prefill (W2): pick the first suggested question, then ask
function pickAndAsk() {
  fireEvent.click(within(screen.getByRole('group', { name: 'Suggested questions' })).getAllByRole('button')[0])
  fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
}
async function askAndRun() {
  pickAndAsk()
  fireEvent.click(await screen.findByRole('button', { name: 'Run' }))
}

const run = {
  kind: 'aggregate', planner: null,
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
  const fetchMock = routed(run)
  vi.stubGlobal('fetch', fetchMock)
  render(<Ask datasetId="d1" suggestions={['net sales by region last quarter', 'net sales by channel']} />)
  pickAndAsk()
  expect(await screen.findByText(plan.steps[0])).toBeTruthy()
  expect(fetchMock).toHaveBeenCalledTimes(1)  // nothing runs before approval
  fireEvent.click(screen.getByRole('button', { name: 'Run' }))
  expect(await screen.findByText(run.sentence)).toBeTruthy()
  expect(screen.getByText('₹16,53,115')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Open HTML report' }).getAttribute('href')).toBe(run.report_url)
  expect(screen.getByRole('link', { name: 'Download PDF' }).getAttribute('href')).toBe('/api/analyses/r1/report.pdf')
  expect(screen.getByRole('link', { name: 'Download Excel' }).getAttribute('href')).toBe('/api/analyses/r1/report.xlsx')
  expect(screen.getByRole('link', { name: 'Download Word' }).getAttribute('href')).toBe('/api/analyses/r1/report.docx')
  expect(fetchMock.mock.calls[0][0]).toBe('/api/analyses/plan')
  expect(JSON.parse((fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1].body as string)).toEqual({ dataset_id: 'd1', question: 'net sales by region last quarter' })
  expect(fetchMock.mock.calls[1][0]).toBe('/api/analyses/plans/p1/approve')
})

test('cancel drops the plan without running it', async () => {
  const fetchMock = routed(run)
  vi.stubGlobal('fetch', fetchMock)
  render(<Ask datasetId="d1" suggestions={['net sales by region']} />)
  pickAndAsk()
  fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }))
  await vi.waitFor(() => expect(screen.queryByRole('region', { name: 'Plan to approve' })).toBeNull())
  expect(fetchMock.mock.calls.map((c) => c[0])).toEqual(['/api/analyses/plan', '/api/analyses/plans/p1/cancel'])
})

test('the box starts empty and shows at most 3 suggested questions', () => {
  render(<Ask datasetId="d1" suggestions={['a one', 'b two', 'c three', 'd four']} />)
  expect((screen.getByLabelText('Ask about this file') as HTMLInputElement).value).toBe('')
  expect(within(screen.getByRole('group', { name: 'Suggested questions' })).getAllByRole('button')).toHaveLength(3)
})

test('a suggestion chip fills the question box', () => {
  render(<Ask datasetId="d1" suggestions={['net sales by region last quarter', 'net sales by channel']} />)
  fireEvent.click(screen.getByRole('button', { name: 'net sales by channel' }))
  expect((screen.getByLabelText('Ask about this file') as HTMLInputElement).value).toBe('net sales by channel')
})

test('a question back is a message with answers to press, not an error; a fault still is one', async () => {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => Promise.resolve(JSON.parse(init!.body as string).question === 'net sales by region'
    ? { ok: false, statusText: 'x', json: async () => ({ detail: { code: 'PERIOD_AMBIGUOUS', message: 'Which year?', options: ['net sales by region last calendar year', 'net sales by region last financial year'] } }) }
    : url ? ok(plan) : ok(plan)))
  vi.stubGlobal('fetch', fetchMock)
  render(<Ask datasetId="d1" suggestions={['net sales by region']} />)
  pickAndAsk()
  expect(await screen.findByText('Which year?')).toBeTruthy()
  expect(screen.queryByRole('alert')).toBeNull()
  expect(screen.queryByText(/PERIOD_AMBIGUOUS/)).toBeNull()
  const picks = within(screen.getByRole('group', { name: 'Try one of these' })).getAllByRole('button')
  expect(picks).toHaveLength(2)
  fireEvent.click(picks[1])
  expect(await screen.findByText(plan.steps[0])).toBeTruthy()
  expect(JSON.parse((fetchMock.mock.calls[1] as unknown as [string, RequestInit])[1].body as string).question).toBe('net sales by region last financial year')
  cleanup()
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, statusText: 'Internal Server Error', json: async () => ({}) }))
  render(<Ask datasetId="d1" suggestions={['net sales by region']} />)
  pickAndAsk()
  expect(within(await screen.findByRole('alert')).getByText('Internal Server Error')).toBeTruthy()
})

test('a reply in words shows its links, opens a tool and asks a pressed question', async () => {
  const note = { kind: 'note', run_id: 'n1', title: 'Your Excel file', lines: ['It holds the answer.'], links: [{ label: 'Download Excel', url: '/r.xlsx' }], options: ['rows by city'], go: 'tool:codebook', planner: null }
  const fetchMock = routed(note)
  vi.stubGlobal('fetch', fetchMock)
  render(<Ask datasetId="d1" suggestions={['send it to Excel']} tools={[['codebook', 'Text themes']]} tool={(t) => <span>form for {t}</span>} />)
  await askAndRun()
  expect((await screen.findByRole('link', { name: 'Download Excel' })).getAttribute('href')).toBe('/r.xlsx')
  expect(screen.queryByRole('button', { name: 'Pin to dashboard' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Group into themes' }))
  expect(screen.getByText('form for codebook')).toBeTruthy()
  fireEvent.click(within(screen.getByRole('group', { name: 'Questions you can press' })).getByRole('button'))
  await waitFor(() => expect(fetchMock.mock.calls.filter((c) => c[0] === '/api/analyses/plan')).toHaveLength(2))
})

test('deleting a chat asks once more', () => {
  const onDelete = vi.fn()
  render(<Ask datasetId="d1" thread={[{ id: 'a', role: 'user', text: 'hello there' }]} onThread={() => {}} onDelete={onDelete} />)
  fireEvent.click(screen.getByRole('button', { name: 'Delete chat' }))
  expect(onDelete).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Keep it' }))
  fireEvent.click(screen.getByRole('button', { name: 'Delete chat' }))
  fireEvent.click(screen.getByRole('button', { name: 'Delete for good' }))
  expect(onDelete).toHaveBeenCalledOnce()
})


test('renders a compare result with method, rejected method and planner badge', async () => {
  const cmp = {
    kind: 'compare', run_id: 'c1', method: 'mann_whitney', rejected: [{ method: 'welch_t', why: 'outcome is skewed' }],
    result: { n: 3000, n_dropped_missing_or_suppressed: 0, sampled: false, test: { name: 'Mann–Whitney U', p: 0.005 },
      effect: { kind: 'median_difference', value: 472, ci_low: 55, ci_high: 961 }, describe: [{ channel: 'Store', n: 1200, mean: 1, median: 2, q1: 1, q3: 3 }] },
    sentence: 'The median net sales for Store is ₹472 higher than for Online.', chart: null, warnings: [], errors: [], report_url: null,
    planner: { action: 'compare', rules_said: 'METRIC_UNDEFINED', envelope: { provider: 'groq', model: 'openai/gpt-oss-120b', sent: { columns: ['channel'], groups: ['channel'], cell_values: true } } },
  }
  vi.stubGlobal('fetch', routed(cmp))
  render(<Ask datasetId="d1" suggestions={['do channels differ?']} />)
  await askAndRun()
  expect(await screen.findByText(cmp.sentence)).toBeTruthy()
  expect(screen.getByText(/sent column names, statistics, group names and totals, no rows/)).toBeTruthy()
  expect(screen.getByText(/not Welch t-test/)).toBeTruthy()
})

test('renders a SQL table with its query and caution', async () => {
  const sql = { kind: 'sql', run_id: 's1', planner: null, warnings: [{ code: 'MODEL_WRITTEN_SQL', message: 'check the SQL' }],
    result: { sql: 'SELECT city, count(*) AS n FROM t GROUP BY city', columns: ['city', 'n'], rows: [{ city: 'Pune', n: 344 }], truncated: false } }
  vi.stubGlobal('fetch', routed(sql))
  render(<Ask datasetId="d1" suggestions={['top cities']} />)
  await askAndRun()
  expect(await screen.findByText('Pune')).toBeTruthy()
  expect(screen.getByText('MODEL_WRITTEN_SQL')).toBeTruthy()
  expect(screen.getByText((_, el) => el?.tagName === 'CODE' && el.textContent === sql.result.sql)).toBeTruthy()  // CodeBlock splits it into highlighted spans
})

test('Edit re-plans from new words; with Ask me first off the question runs at once', async () => {
  const edited = { ...plan, plan_id: 'p2', steps: ['Add up Net sales for each channel.'] }
  const fetchMock = vi.fn((url: string) => Promise.resolve(ok(url.endsWith('/edit') ? edited : url.endsWith('/plan') ? plan : run)))
  vi.stubGlobal('fetch', fetchMock)
  render(<Ask datasetId="d1" suggestions={['net sales by region']} />)
  pickAndAsk()
  fireEvent.click(await screen.findByRole('button', { name: 'Edit' }))
  fireEvent.change(screen.getByLabelText('Question'), { target: { value: 'net sales by channel' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save plan' }))
  expect(await screen.findByText(edited.steps[0])).toBeTruthy()
  expect(fetchMock.mock.calls[1][0]).toBe('/api/analyses/plans/p1/edit')
  expect(JSON.parse((fetchMock.mock.calls[1] as unknown as [string, RequestInit])[1].body as string)).toEqual({ question: 'net sales by channel' })

  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  await waitFor(() => expect(screen.queryByRole('region', { name: 'Plan to approve' })).toBeNull())
  fireEvent.click(screen.getByRole('switch', { name: /Ask me first/ }))
  expect(localStorage.getItem('ciara.askFirst')).toBe('off')
  pickAndAsk()
  expect(await screen.findByText(run.sentence)).toBeTruthy()
  expect(fetchMock.mock.calls.at(-1)![0]).toBe('/api/analyses')
  localStorage.clear()
})

test('the thread lives outside Ask, so it survives leaving the screen', async () => {
  vi.stubGlobal('fetch', routed(run))
  let kept: Msg[] = []
  const onThread = (f: (m: Msg[]) => Msg[]) => { kept = f(kept) }
  const { unmount } = render(<Ask datasetId="d1" suggestions={['net sales by region']} thread={kept} onThread={onThread} />)
  pickAndAsk()
  await vi.waitFor(() => expect(kept.map((m) => m.role)).toEqual(['user', 'plan']))
  unmount()
  render(<Ask datasetId="d1" suggestions={['net sales by region']} thread={kept} onThread={onThread} />)
  expect(screen.getByText(/net sales by region$/, { selector: 'p' })).toBeTruthy()
  expect(screen.getByRole('region', { name: 'Plan to approve' })).toBeTruthy()
})

test('a follow-up names the answer before it, and the AI\'s extra calculations are drawn under the answer', async () => {
  const withMore = { ...run, more: [{ ...run, run_id: 'extra1', sentence: 'South fell the most.' }] }
  const fetchMock = vi.fn((url: string) => Promise.resolve(ok(url.endsWith('/plan') ? plan : withMore)))
  vi.stubGlobal('fetch', fetchMock)
  render(<Ask datasetId="d1" suggestions={['net sales by region']} />)
  await askAndRun()
  expect(await screen.findByText('South fell the most.')).toBeTruthy()
  expect(screen.getByRole('heading', { name: 'The AI also checked' })).toBeTruthy()
  pickAndAsk()  // the same words again
  await waitFor(() => expect(fetchMock.mock.calls.filter((c) => c[0] === '/api/analyses/plan')).toHaveLength(2))
  const sent = fetchMock.mock.calls.filter((c) => c[0] === '/api/analyses/plan').map((c) => JSON.parse((c as unknown as [string, RequestInit])[1].body as string).after)
  expect(sent).toEqual([undefined, run.run_id])
})

test('a tool from the Run a tool menu opens its form in the thread, and the run comes back as a message', async () => {
  const tool = vi.fn((t: string, done: (r: never, label: string) => void, close: () => void) => (
    <div aria-label="Analysis tools" role="region">
      <span>form for {t}</span>
      <button onClick={() => done(run as never, 'Cohort retention')}>Run tool</button>
      <button onClick={close}>Close tools</button>
    </div>))
  render(<Ask datasetId="d1" tools={[['compare', 'Compare groups'], ['cohort', 'Cohort retention']]} tool={tool} />)
  expect(screen.queryByRole('region', { name: 'Analysis tools' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Run a tool' }))
  fireEvent.click(await screen.findByRole('menuitem', { name: 'Cohort retention' }))
  expect(await screen.findByText('form for cohort')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Run tool' }))
  expect(screen.queryByRole('region', { name: 'Analysis tools' })).toBeNull()
  const thread = screen.getByRole('list', { name: 'Conversation' })
  expect(within(thread).getByText('Ran Cohort retention')).toBeTruthy()
  expect(within(thread).getByText('North led with ₹16,53,115.')).toBeTruthy()
})

const type = (v: string) => fireEvent.change(screen.getByLabelText('Ask about this file'), { target: { value: v } })
const press = (key: string) => fireEvent.keyDown(screen.getByLabelText('Ask about this file'), { key })
const boxText = () => (screen.getByLabelText('Ask about this file') as HTMLTextAreaElement).value
const planned = (m: ReturnType<typeof vi.fn>) => m.mock.calls.filter((c) => c[0] === '/api/analyses/plan').map((c) => JSON.parse((c[1] as RequestInit).body as string).question)

test('a question sent while Ciara works waits, and never pushes aside a plan that needs a yes', async () => {
  const fetchMock = routed(run)
  vi.stubGlobal('fetch', fetchMock)
  render(<Ask datasetId="d1" />)
  type('net sales by region'); press('Enter')
  expect(boxText()).toBe('')
  type('orders by city'); press('Enter')
  type('returns by month'); press('Enter')
  expect(within(screen.getByRole('list', { name: 'Asked next' })).getAllByRole('listitem')).toHaveLength(2)
  fireEvent.click(screen.getByRole('button', { name: 'Do not ask: returns by month' }))
  const go = await screen.findByRole('button', { name: 'Run' })
  expect(planned(fetchMock)).toEqual(['net sales by region'])
  fireEvent.click(go)
  await waitFor(() => expect(planned(fetchMock)).toEqual(['net sales by region', 'orders by city']))
  expect(screen.queryByRole('list', { name: 'Asked next' })).toBeNull()
})

test('Stop drops the answer, and cancels a plan that still comes', async () => {
  let answer = (_: unknown) => {}
  const fetchMock = vi.fn((url: string) => (url.endsWith('/plan') ? new Promise((r) => { answer = r }) : Promise.resolve(ok({ status: 'cancelled' }))))
  vi.stubGlobal('fetch', fetchMock)
  render(<Ask datasetId="d1" />)
  type('net sales by region'); press('Enter')
  fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
  expect(screen.getByText('Stopped. Nothing was calculated.')).toBeTruthy()
  answer(ok(plan))
  await waitFor(() => expect(fetchMock.mock.calls.at(-1)![0]).toBe('/api/analyses/plans/p1/cancel'))
  expect(screen.queryByRole('region', { name: 'Plan to approve' })).toBeNull()
})

test('up and down bring back earlier questions, and / finds a tool', () => {
  const thread: Msg[] = [{ id: 'a', role: 'user', text: 'first one' }, { id: 'b', role: 'user', text: 'second one' }]
  render(<Ask datasetId="d1" thread={thread} onThread={() => {}} tools={[['compare', 'Compare groups'], ['cohort', 'Cohort retention'], ['ab', 'A/B test', 'Needs a group column']]} tool={(t) => <span>form for {t}</span>} />)
  press('ArrowUp'); expect(boxText()).toBe('second one')
  press('ArrowUp'); expect(boxText()).toBe('first one')
  press('ArrowDown'); press('ArrowDown'); expect(boxText()).toBe('')
  type('/a/b'); press('Enter')
  expect(screen.queryByText('form for ab')).toBeNull()  // greyed out, with its reason
  expect(screen.getByRole('option', { name: /Needs a group column/ })).toBeTruthy()
  type('/c'); press('ArrowDown'); press('Enter')
  expect(screen.getByText('form for cohort')).toBeTruthy()
  expect(boxText()).toBe('')
})

test('the mic writes what it hears, on this computer only, and says so when it cannot', async () => {
  render(<Ask datasetId="d1" />)
  fireEvent.click(screen.getByRole('button', { name: 'Speak your question' }))
  expect(await screen.findByText(/does not send your voice online/)).toBeTruthy()  // jsdom has no speech engine
  let mic: { processLocally?: boolean; onresult?: (e: unknown) => void; onend?: () => void } = {}
  vi.stubGlobal('SpeechRecognition', class { static available = async () => 'available'; constructor() { mic = this as typeof mic } start() {} stop() { mic.onend?.() } })
  type('net sales')
  fireEvent.click(screen.getByRole('button', { name: 'Speak your question' }))
  const stop = await screen.findByRole('button', { name: 'Stop listening' })
  expect(mic.processLocally).toBe(true)
  act(() => mic.onresult!({ results: [[{ transcript: 'by region' }]] }))
  expect(boxText()).toBe('net sales by region')
  fireEvent.click(stop)
  expect(await screen.findByRole('button', { name: 'Speak your question' })).toBeTruthy()
})
