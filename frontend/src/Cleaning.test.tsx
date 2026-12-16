import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { Profile } from './api'
import { Cleaning } from './Cleaning'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const fix = { label: 'Day first (dd/mm/yyyy)', operation: 'cast_date', args: { column: 'order_date', format: 'dmy_slash' } }
const profile = {
  row_count: 60, columns: [], preview: [], candidate_metrics: [], candidate_questions: [], reader: { kind: 'csv', read_path: 'x' },
  warnings: [{ code: 'DATE_AMBIGUOUS', column: 'order_date', message: "'order_date': choose", fixes: [fix] }],
} as Profile

function reply(body: unknown, ok = true) {
  return Promise.resolve({ ok, statusText: 'x', json: async () => body })
}

test('fix button previews, guard must be ticked before Apply, apply updates the card', async () => {
  const preview = { operation: 'cast_date', rows_in: 60, rows_out: 60, rows_removed: 0, rows_changed: 60, values_lost: 2,
    examples: [{ before: '03/02/2026', after: '2026-02-03' }], guards: [{ code: 'PARSE_LOSS_HIGH', message: '2 values would become empty.' }] }
  const next = { ...profile, warnings: [], reader: { kind: 'parquet', read_path: 'y' } }
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    if (url.endsWith('/transforms') && !init) return reply([])
    if (url.endsWith('/transforms/preview')) return reply(preview)
    if (url.endsWith('/transforms') && init?.method === 'POST') return reply({ transform: {}, profile: next })
    return reply([])
  })
  vi.stubGlobal('fetch', fetchMock)
  const onProfile = vi.fn()
  render(<Cleaning datasetId="d1" profile={profile} onProfile={onProfile} />)
  fireEvent.click(screen.getByRole('button', { name: fix.label }))
  expect(await screen.findByText('2026-02-03')).toBeTruthy()
  const apply = screen.getByRole('button', { name: 'Apply' })
  expect(apply.getAttribute('aria-disabled') ?? String((apply as HTMLButtonElement).disabled)).toBe('true')
  fireEvent.click(screen.getByRole('checkbox'))
  expect(apply.getAttribute('aria-disabled') === 'true' || (apply as HTMLButtonElement).disabled).toBe(false)
  fireEvent.click(apply)
  await vi.waitFor(() => expect(onProfile).toHaveBeenCalledWith(next))
  const body = JSON.parse(fetchMock.mock.calls.find(([u, i]) => u.endsWith('/transforms') && i?.method === 'POST')![1]!.body as string)
  expect(body.overrides).toEqual(['PARSE_LOSS_HIGH'])
})
