import { expect, test } from 'vitest'
import { MODE_KEY, initialMode, setMode } from './mode'

test('a saved mode wins, and setMode saves it and sets <html data-theme>', () => {
  localStorage.setItem(MODE_KEY, 'dark')
  expect(initialMode()).toBe('dark')
  setMode('light')
  expect(localStorage.getItem(MODE_KEY)).toBe('light')
  expect(document.documentElement.dataset.theme).toBe('light')
  localStorage.setItem(MODE_KEY, 'junk')
  expect(initialMode()).toBe('light')  // jsdom has no matchMedia, so an unknown value falls back to light
})
