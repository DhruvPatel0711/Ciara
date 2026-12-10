import { render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App'

vi.mock('plotly.js-dist-min', () => ({ default: { react: vi.fn(), purge: vi.fn() } }))
vi.mock('thinking-orbs', () => ({ ThinkingOrb: () => null }))
afterEach(() => vi.unstubAllGlobals())

test('shows offline status and upload prompt when API is down', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('down')))
  render(<App />)
  expect(await screen.findByText('API offline')).toBeTruthy()
  expect(screen.getByText('Upload a file to see its data card.')).toBeTruthy()
})
