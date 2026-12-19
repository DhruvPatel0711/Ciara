import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { DbImport } from './DbImport'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

test('with a connection, picks a table and imports it in the chosen mode', async () => {
  const done = { id: 'd1', filename: 'shop.public.sales.parquet', row_count: 20, profile: { row_count: 20 }, watch: {} }
  const fetchMock = vi.fn((url: string, _init?: RequestInit) => Promise.resolve({ ok: true, json: async () =>
    url === '/api/sources' ? ['shop'] : url === '/api/sources/saved' ? [] : url.endsWith('/tables') ? ['public.sales'] : done }))
  vi.stubGlobal('fetch', fetchMock)
  const onImported = vi.fn()
  render(<DbImport onImported={onImported} />)
  fireEvent.click(await screen.findByRole('combobox', { name: 'Connection' }))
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

test('with none, the form is there: test, then save; an online server is encrypted unless you say otherwise', async () => {
  let saved: object[] = []
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    if (init?.method === 'PUT') { const { password: _, ...c } = JSON.parse(String(init.body)); saved = [c] }
    return Promise.resolve({ ok: true, json: async () => url === '/api/sources' ? saved.map((c) => (c as { name: string }).name) : url === '/api/sources/saved' ? saved
      : url === '/api/sources/test' ? { ok: true, tables: 3 } : url.endsWith('/tables') ? ['public.sales'] : saved[0] })
  })
  vi.stubGlobal('fetch', fetchMock)
  render(<DbImport onImported={() => {}} />)
  const type = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } })
  fireEvent.focus(screen.getByLabelText(/^Name/))
  expect(screen.queryByRole('checkbox', { name: /not encrypted/ })).toBeNull()  // this computer
  type(/^Name/, 'shop'); type(/^Server/, 'db.example.com'); type(/^Database/, 'shop'); type(/^User/, 'reader'); type(/^Password/, 'typed-once')
  expect((screen.getByRole('checkbox', { name: /not encrypted/ }) as HTMLInputElement).checked).toBe(false)
  expect((screen.getByLabelText(/^Password/) as HTMLInputElement).type).toBe('password')
  fireEvent.click(screen.getByRole('button', { name: 'Test connection' }))
  expect(await screen.findByText('Connected. 3 tables to choose from.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(await screen.findByRole('combobox', { name: 'Table' })).toBeTruthy()
  const sent = JSON.parse(String(fetchMock.mock.calls.find(([, i]) => i?.method === 'PUT')![1]!.body))
  expect(sent).toEqual({ name: 'shop', host: 'db.example.com', port: 5432, database: 'shop', user: 'reader', password: 'typed-once', encrypted: true })
  expect(document.body.innerHTML).not.toContain('typed-once')
})
