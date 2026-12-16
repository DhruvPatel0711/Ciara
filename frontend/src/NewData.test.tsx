import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { NewData, WatchSource } from './NewData'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const preview = (over: object) => ({ mode: 'append', upload_sha256: 'a'.repeat(64), rows: { current: 240, upload: 101, duplicates: 40, added: 61, after: 301 },
  columns: { missing: [], added: [], retyped: [] }, pauses: [], blocked: false, ...over })

function pick() {
  const file = new File(['x'], 'more.csv', { type: 'text/csv' })
  const input = screen.getAllByLabelText('New file for this dataset').find((e) => e instanceof HTMLInputElement && e.type === 'file')!
  fireEvent.change(input, { target: { files: [file] } })
  fireEvent.click(screen.getByRole('button', { name: 'Preview' }))
}

test('append preview counts duplicates; apply sends the previewed upload and updates the card', async () => {
  const fetchMock = vi.fn((url: string, _init?: RequestInit) => Promise.resolve({ ok: true, json: async () => (url.endsWith('/watch') ? null : url.endsWith('/preview') ? preview({})
    : { ...preview({}), profile: { row_count: 301 }, refresh_run_id: null }) }))
  vi.stubGlobal('fetch', fetchMock)
  const onProfile = vi.fn()
  render(<NewData datasetId="d1" onProfile={onProfile} />)
  pick()
  expect((await screen.findByText(/40 already here, 61 new/)).textContent).toContain('After cleaning: 301 rows')
  fireEvent.click(screen.getByRole('button', { name: 'Append these rows' }))
  await screen.findByText(/Data updated: 301 rows/)
  expect(onProfile).toHaveBeenCalledWith({ row_count: 301 })
  expect(JSON.parse(String(fetchMock.mock.calls.find(([u]) => u.endsWith('/new-data'))![1]!.body))).toEqual({ upload_sha256: 'a'.repeat(64), mode: 'append' })
})

test('a failing cleaning step blocks: the reason shows and there is no apply button', async () => {
  vi.stubGlobal('fetch', vi.fn((url: string) => Promise.resolve({ ok: true, json: async () => url.endsWith('/watch') ? null : preview({ blocked: true,
    pauses: [{ code: 'REPLAY_FAILED', message: 'Cleaning step 1 (trim case) fails on the new data' }] }) })))
  render(<NewData datasetId="d1" onProfile={() => {}} />)
  pick()
  expect((await screen.findByRole('list', { name: 'Blocked' })).textContent).toContain('REPLAY_FAILED')
  expect(screen.queryByRole('button', { name: /Append these rows|Replace the data/ })).toBeNull()
})

test('watch: start sends the typed path and the mode asked once; the status shows what was taken', async () => {
  const w = { path: 'D:\\exports', kind: 'folder', mode: 'replace', status: 'watching', message: null, interval_s: 30, checked_at: null, changed_at: null }
  const fetchMock = vi.fn((url: string, init?: RequestInit) => Promise.resolve({ ok: true, json: async () => (init?.method === 'PUT' ? w
    : url.endsWith('/check') ? { ...w, status: 'updated', message: 'dec.csv: replace, 80 rows now.' } : null) }))
  vi.stubGlobal('fetch', fetchMock)
  render(<WatchSource datasetId="d1" onProfile={() => {}} />)
  fireEvent.change(await screen.findByLabelText('Full path of a file or folder'), { target: { value: 'D:\\exports' } })
  fireEvent.click(screen.getByRole('radio', { name: /Each new file replaces/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Start watching' }))
  expect((await screen.findByText(/files already there are not/)).getAttribute('role')).toBe('status')
  expect(JSON.parse(String(fetchMock.mock.calls.find(([, i]) => i?.method === 'PUT')![1]!.body))).toEqual({ path: 'D:\\exports', mode: 'replace' })
  fireEvent.click(screen.getByRole('button', { name: 'Check now' }))
  expect((await screen.findByText(/dec.csv: replace, 80 rows now/)).textContent).toContain('Watching the folder')
})
