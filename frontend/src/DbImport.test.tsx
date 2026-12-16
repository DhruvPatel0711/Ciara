import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { DbImport } from './DbImport'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

test('hidden without sources; with one, picks a table and imports it in the chosen mode', async () => {
  const done = { id: 'd1', filename: 'shop.public.sales.parquet', row_count: 20, profile: { row_count: 20 }, watch: {} }
  const fetchMock = vi.fn((url: string, _init?: RequestInit) => Promise.resolve({ ok: true, json: async () =>
    url === '/api/sources' ? ['shop'] : url.endsWith('/tables') ? ['public.sales'] : done }))
  vi.stubGlobal('fetch', fetchMock)
  const onImported = vi.fn()
  render(<DbImport onImported={onImported} />)
  fireEvent.click(await screen.findByRole('combobox', { name: 'Source' }))
  fireEvent.click(await screen.findByRole('option', { name: 'shop' }))
  fireEvent.click(await screen.findByRole('combobox', { name: 'Table' }))
  fireEvent.click(await screen.findByRole('option', { name: 'public.sales' }))
  fireEvent.click(screen.getByRole('radio', { name: /Add new rows only/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Import and keep in sync' }))
  await vi.waitFor(() => expect(onImported).toHaveBeenCalledWith(done))
  const [url, init] = fetchMock.mock.calls.find(([u]) => u.endsWith('/import'))!
  expect(url).toBe('/api/sources/shop/import')
  expect(JSON.parse(String(init!.body))).toEqual({ table: 'public.sales', mode: 'append' })
})

test('renders nothing when no source is set up', async () => {
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => [] })))
  const { container } = render(<DbImport onImported={() => {}} />)
  await new Promise((r) => setTimeout(r, 0))
  expect(container.innerHTML).toBe('')
})
