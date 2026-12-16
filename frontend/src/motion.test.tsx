import { render } from '@testing-library/react'
import { expect, test } from 'vitest'
import { CountUp, DecryptedText } from './motion'

const fmt = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format

test('without motion, Count Up and Decrypted Text show the exact final text at once', () => {
  // test-setup reports prefers-reduced-motion: reduce
  const { container, rerender } = render(<p><CountUp value={1234567.891} format={fmt} /> <DecryptedText text="Ciara" /></p>)
  expect(container.textContent).toBe('12,34,567.89 Ciara')
  rerender(<p><CountUp value={42} format={fmt} /> <DecryptedText text="Ciara" /></p>)
  expect(container.textContent).toBe('42 Ciara')
})
