import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { NewData } from './NewData'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const preview = (over: object) => ({ mode: 'append', upload_sha256: 'a'.repeat(64), rows: { current: 240, upload: 101, duplicates: 40, added: 61, after: 301 },
  columns: { missing: [], added: [], retyped: [] }, pauses: [], blocked: false, ...over })

function pick() {
  const file = new File(['x'], 'more.csv', { type: 'text/csv' })
  fireEvent.change(screen.getByLabelText('New file for this dataset'), { target: { files: [file] } })
  fireEvent.click(screen.getByRole('button', { name: 'Preview' }))
}

test('append preview counts duplicates; apply sends the previewed upload and updates the card', async () => {
  const fetchMock = vi.fn((url: string, _init?: RequestInit) => Promise.resolve({ ok: true, json: async () => (url.endsWith('/preview') ? preview({})
    : { ...preview({}), profile: { row_count: 301 }, refresh_run_id: null }) }))
  vi.stubGlobal('fetch', fetchMock)
  const onProfile = vi.fn()
  render(<NewData datasetId="d1" onProfile={onProfile} />)
  pick()
  expect((await screen.findByText(/40 already here, 61 new/)).textContent).toContain('After cleaning: 301 rows')
  fireEvent.click(screen.getByRole('button', { name: 'Append these rows' }))
  await screen.findByText(/Data updated: 301 rows/)
  expect(onProfile).toHaveBeenCalledWith({ row_count: 301 })
  expect(JSON.parse(String(fetchMock.mock.calls[1][1]!.body))).toEqual({ upload_sha256: 'a'.repeat(64), mode: 'append' })
})

test('a failing cleaning step blocks: the reason shows and there is no apply button', async () => {
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => preview({ blocked: true,
    pauses: [{ code: 'REPLAY_FAILED', message: 'Cleaning step 1 (trim case) fails on the new data' }] }) })))
  render(<NewData datasetId="d1" onProfile={() => {}} />)
  pick()
  expect((await screen.findByRole('list', { name: 'Blocked' })).textContent).toContain('REPLAY_FAILED')
  expect(screen.queryByRole('button', { name: /Append these rows|Replace the data/ })).toBeNull()
})
