import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { Union } from './Union'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const preview = { base: 'jan.csv', files: [{ dataset_id: 'b', filename: 'feb.csv', missing: [], columns: [
  { column: 'date', target: 'date', status: 'same' },
  { column: 'sales_value_inr', target: 'amount_inr', status: 'suggested', why: 'the only unmatched money column in the first file' }] }] }

test('combine stays blocked until the suggested rename is ticked, then sends it', async () => {
  const fetchMock = vi.fn((url: string, _init?: RequestInit) => Promise.resolve({ ok: true, json: async () => (url.endsWith('/preview') ? preview : { id: 'u1', filename: 'union of 2 files', row_count: 20 }) }))
  vi.stubGlobal('fetch', fetchMock)
  const onCreated = vi.fn()
  render(<Union datasets={[{ id: 'a', filename: 'jan.csv', row_count: 10 }, { id: 'b', filename: 'feb.csv', row_count: 10 }]} onCreated={onCreated} />)
  fireEvent.click(screen.getByLabelText(/jan.csv/))
  fireEvent.click(screen.getByLabelText(/feb.csv/))
  fireEvent.click(screen.getByRole('button', { name: 'Preview column mapping' }))
  const combine = await screen.findByRole('button', { name: 'Confirm every suggested rename first' })
  expect(combine.getAttribute('aria-disabled') ?? String((combine as HTMLButtonElement).disabled)).toBe('true')
  fireEvent.click(screen.getByLabelText(/Rename sales_value_inr → amount_inr/))
  fireEvent.click(screen.getByRole('button', { name: 'Combine into a new dataset' }))
  await vi.waitFor(() => expect(onCreated).toHaveBeenCalled())
  expect(JSON.parse(String(fetchMock.mock.calls[1][1]!.body))).toEqual({ dataset_ids: ['a', 'b'], confirmed: { b: { sales_value_inr: 'amount_inr' } } })
})
