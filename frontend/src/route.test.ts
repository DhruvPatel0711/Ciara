import { expect, test } from 'vitest'
import { parseHash } from './route'

test('hash routes: #/name opens a screen; the skip link and unknown hashes keep the current one', () => {
  expect(parseHash('#/files')).toBe('files')
  expect(parseHash('#/settings')).toBe('settings')
  expect(parseHash('#main')).toBeNull()
  expect(parseHash('#/nowhere')).toBeNull()
  expect(parseHash('')).toBeNull()
})
