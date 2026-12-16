import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { Storage } from './Storage'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

test('delete appears only after a preview and sends the chosen age', async () => {
  const fetchMock = vi.fn((_url: string, _init?: RequestInit) => Promise.resolve({ ok: true, json: async () => ({ days: 7, runs: 2, derived_files: 1, bytes: 3 * 2 ** 20 }) }))
  vi.stubGlobal('fetch', fetchMock)
  render(<Storage />)
  expect(screen.queryByRole('button', { name: /Delete/ })).toBeNull()
  const age = screen.getByLabelText(/Older than/)
  fireEvent.change(age, { target: { value: '7' } })
  fireEvent.blur(age)
  fireEvent.click(screen.getByRole('button', { name: 'Find old files' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Delete them' }))
  expect(fetchMock).toHaveBeenCalledTimes(1)  // the confirm dialog asks first
  fireEvent.click(await screen.findByRole('button', { name: 'Delete for good' }))
  await screen.findByText(/Deleted 2 runs and 1 cache files, 3 MB freed/)
  expect(fetchMock.mock.calls[0][0]).toBe('/api/retention?days=7')
  expect(JSON.parse(String(fetchMock.mock.calls[1][1]!.body))).toEqual({ days: 7 })
})
