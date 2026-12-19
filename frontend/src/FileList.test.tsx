import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { FileList } from './FileList'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })
const files = [{ id: 'a', filename: 'sales_jan.csv', row_count: 10, duplicate: true }, { id: 'b', filename: 'sales_feb.csv', row_count: 20 }, { id: 'c', filename: 'people.csv', row_count: 5, duplicate: true }]

test('find by name; nothing goes before the confirmation, then every ticked file does', async () => {
  const fetchMock = vi.fn((_url: string, _init?: RequestInit) => Promise.resolve({ ok: true, json: async () => ({ deleted: 'x' }) }))
  vi.stubGlobal('fetch', fetchMock)
  const onDeleted = vi.fn()
  render(<FileList datasets={files} onOpen={() => {}} onDeleted={onDeleted} />)
  const list = screen.getByRole('list', { name: 'Your files' })
  expect(within(list).getAllByText('Duplicate')).toHaveLength(2)
  fireEvent.change(screen.getByLabelText('Find a file'), { target: { value: 'SALES' } })
  expect(within(list).getAllByRole('listitem')).toHaveLength(2)
  fireEvent.click(screen.getByRole('checkbox', { name: 'Tick sales_jan.csv' }))
  fireEvent.click(screen.getByRole('checkbox', { name: 'Tick sales_feb.csv' }))
  fireEvent.click(screen.getByRole('button', { name: 'Delete ticked' }))
  expect(await screen.findByText('Delete 2 files for good?')).toBeTruthy()
  expect(fetchMock).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Delete for good' }))
  await waitFor(() => expect(onDeleted.mock.calls.map((c) => c[0])).toEqual(['a', 'b']))
  expect(fetchMock.mock.calls.map(([u, i]) => [u, i?.method])).toEqual([['/api/datasets/a', 'DELETE'], ['/api/datasets/b', 'DELETE']])
})
