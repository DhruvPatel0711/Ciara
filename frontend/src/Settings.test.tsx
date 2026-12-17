import { fireEvent, render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { Settings } from './Settings'
import { PALETTES } from './palettes'

test('a swatch card sets the palette and the preview follows it', () => {
  render(<Settings health={{ status: 'ok', db: 'ok', llm_provider: 'groq' }} />)
  const last = PALETTES[PALETTES.length - 1]
  fireEvent.click(screen.getByRole('radio', { name: last.name }))
  expect(document.documentElement.dataset.palette).toBe(last.id)
  expect((screen.getByRole('radio', { name: last.name }) as HTMLInputElement).checked).toBe(true)
  expect(screen.getByRole('group', { name: /Colour palette/ }).querySelector('legend')?.textContent).toContain(last.name)
})

test('the dark mode switch sets the theme', () => {
  render(<Settings health={null} />)
  fireEvent.click(screen.getAllByRole('switch', { name: 'Dark mode' })[0])
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(screen.getAllByText('Offline').length).toBe(3)
})
