import { expect, test } from 'vitest'
import { cellText, typeText } from './format'

test('numbers get en-IN grouping and ₹ only for INR; text and dates pass through', () => {
  expect(cellText(214358.3)).toBe('2,14,358.3')
  expect(cellText('216503.0', 'INR')).toBe('₹2,16,503.00')
  expect(cellText('2026-02-03')).toBe('2026-02-03')
  expect(cellText('SKU-0042')).toBe('SKU-0042')
  expect(cellText(null)).toBe('—')
  expect([typeText('DOUBLE'), typeText('VARCHAR'), typeText('DATE'), typeText('TIMESTAMP')]).toEqual(['number', 'text', 'date', 'date and time'])
})
