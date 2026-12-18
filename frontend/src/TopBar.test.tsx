import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { Relationship } from './api'
import { LinkMap } from './LinkMap'
import { TopBar } from './TopBar'

afterEach(cleanup)

test('the line at the top moves between screens and files, and the logo goes to Chat', () => {
  const go = vi.fn(), openFile = vi.fn(), files = [{ id: 'a', filename: 'sales.csv', row_count: 3000 }, { id: 'b', filename: 'customers.csv', row_count: 840 }]
  render(<TopBar screen="board" go={go} file={files[0]} files={files} openFile={openFile} />)
  expect(screen.getByRole('link', { name: 'Ciara, go to Chat' }).getAttribute('href')).toBe('#/chat')
  const file = screen.getByRole('button', { name: 'File: sales.csv' })
  fireEvent.click(file)
  const menu = screen.getByRole('menu', { name: 'File' }), rows = within(menu).getAllByRole('menuitemradio')
  expect(rows.map((r) => r.textContent)).toEqual(['sales.csv3,000 rows', 'customers.csv840 rows'])
  expect(document.activeElement).toBe(rows[0])  // opens on the file that is open now
  fireEvent.keyDown(rows[0], { key: 'ArrowDown' })
  expect(document.activeElement).toBe(rows[1])
  fireEvent.click(rows[1])
  expect(openFile).toHaveBeenCalledWith(files[1])
  expect(screen.queryByRole('menu')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Screen: Board' }))
  fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
  expect(screen.queryByRole('menu')).toBeNull()
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Screen: Board' }))  // focus comes back
  fireEvent.click(screen.getByRole('button', { name: 'Screen: Board' }))
  fireEvent.click(screen.getByRole('menuitemradio', { name: 'Links' }))
  expect(go).toHaveBeenCalledWith('links')
})

test('the link map draws one line per pair of files and starts with the approved ones', () => {
  const rel = (id: string, left: string, right: string, column: string, approved = false) => ({ id, left_filename: left, right_filename: right, left_column: column, right_column: column, approved }) as Relationship
  const { container } = render(<LinkMap rels={[rel('1', 'sales', 'people', 'customer_id', true), rel('2', 'part', 'sales', 'customer_id'), rel('3', 'sales', 'part', 'invoice_no'), rel('4', 'part', 'people', 'customer_id')]} />)
  const lines = () => container.querySelectorAll('svg path').length
  expect(lines()).toBe(1)
  fireEvent.click(screen.getByRole('button', { name: 'All' }))
  expect(lines()).toBe(3)  // two links between the same files share a line
  expect(screen.getByText('All files: 3 connections')).toBeTruthy()
  fireEvent.click(within(screen.getByRole('group', { name: 'Files' })).getByRole('button', { name: 'people' }))
  expect(screen.getByText('people: 2 connections')).toBeTruthy()
  expect(within(screen.getByRole('region', { name: 'Connections' })).getAllByRole('listitem').map((l) => l.textContent)).toEqual(['people and sales share customer_id ✓', 'part and people share customer_id'])
  expect(container.querySelectorAll('path[data-off]')).toHaveLength(1)
})
