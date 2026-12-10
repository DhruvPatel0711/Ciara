import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { Relationships } from './Relationships'

vi.mock('thinking-orbs', () => ({ ThinkingOrb: () => null }))
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const rel = {
  id: 'r1', left_dataset_id: 'a', right_dataset_id: 'b', left_filename: 'india_sales.csv', right_filename: 'promotions.csv',
  left_column: 'invoice_no', right_column: 'invoice_no', cardinality: 'one_to_many', confidence: 1, approved: false,
  evidence: { distinct_left: 3000, distinct_right: 877, overlap: 877, left_in_right: 0.292, right_in_left: 1, unmatched_left_examples: ['INV000001'] },
}
const join = {
  rows_before: 3000, rows_after: 3662, unmatched_left_rows: 2123,
  totals: [{ measure: 'gross_amount_inr', before: 100, after: 130 }],
  guards: [{ code: 'JOIN_MULTIPLIES_MEASURE', message: 'Rows grow from 3,000 to 3,662.', options: ['aggregate the right table to one row per key first'] }],
}
const reply = (body: unknown) => Promise.resolve({ ok: true, statusText: 'x', json: async () => body })

test('find, check a multiplying join, and approve only after ticking the guard', async () => {
  const fetchMock = vi.fn((url: string) => {
    if (url.endsWith('/infer')) return reply([rel])
    if (url.endsWith('/preview')) return reply(join)
    if (url.endsWith('/approve')) return reply({ ...rel, approved: true })
    return reply([])
  })
  vi.stubGlobal('fetch', fetchMock)
  render(<Relationships />)
  fireEvent.click(screen.getByRole('button', { name: 'Find relationships' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Check join' }))
  expect(await screen.findByText(/Rows 3,000 → 3,662/)).toBeTruthy()
  const approve = screen.getByRole('button', { name: 'Approve relationship' }) as HTMLButtonElement
  expect(approve.disabled).toBe(true)
  fireEvent.click(screen.getByRole('checkbox'))
  fireEvent.click(approve)
  expect(await screen.findByText('approved')).toBeTruthy()
  expect(screen.getByRole('img').getAttribute('aria-label')).toContain('(approved)')
})
