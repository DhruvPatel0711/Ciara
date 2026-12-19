import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, test } from 'vitest'
import type { Relationship } from './api'
import { LinkMap } from './LinkMap'
import { TopBar } from './TopBar'

afterEach(cleanup)

test('the line at the top says where you are in plain text; only the logo is a link, to Chat', () => {
  const { container, rerender } = render(<TopBar screen="board" filename="sales.csv" />)
  expect(screen.getByRole('link', { name: 'Ciara, go to Chat' }).getAttribute('href')).toBe('#/chat')
  expect(container.querySelector('.path')!.textContent).toBe('›Dashboard›sales.csv')
  expect(screen.getAllByRole('link')).toHaveLength(1)
  expect(screen.queryByRole('button')).toBeNull()
  expect(screen.getByText('sales.csv').getAttribute('title')).toBe('sales.csv')  // a long name is cut, so the whole one is on hover
  rerender(<TopBar screen="links" />)
  expect(container.querySelector('.path')!.textContent).toBe('›Links')  // not about one file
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
