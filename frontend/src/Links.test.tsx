import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { Links } from './Links'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

test('Links shows relationships first and switches to combine files by tab', () => {
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => [] })))
  render(<Links datasets={[]} onCreated={() => {}} />)
  expect(screen.getByRole('tab', { name: 'Relationships' }).getAttribute('aria-selected')).toBe('true')
  expect(screen.getByRole('region', { name: 'Relationships between files' })).toBeTruthy()
  fireEvent.click(screen.getByRole('tab', { name: 'Combine files' }))
  expect(screen.getByRole('region', { name: 'Combine files' })).toBeTruthy()
  expect(screen.queryByRole('region', { name: 'Relationships between files' })).toBeNull()
  expect(screen.getByRole('tabpanel').id).toBe('links-combine')
})
