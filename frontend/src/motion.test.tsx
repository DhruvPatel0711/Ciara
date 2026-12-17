import { render } from '@testing-library/react'
import { expect, test } from 'vitest'
import { CountUp, DecryptedText, Reveal, wordPace } from './motion'

const fmt = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format

test('without motion, Count Up and Decrypted Text show the exact final text at once', () => {
  // test-setup reports prefers-reduced-motion: reduce
  const { container, rerender } = render(<p><CountUp value={1234567.891} format={fmt} /> <DecryptedText text="Ciara" /></p>)
  expect(container.textContent).toBe('12,34,567.89 Ciara')
  rerender(<p><CountUp value={42} format={fmt} /> <DecryptedText text="Ciara" /></p>)
  expect(container.textContent).toBe('42 Ciara')
})

test('word pacing: short answers step 90 ms a word, long ones are capped at 2.5 s in all', () => {
  expect(wordPace(5)).toEqual({ step: 90, total: 560 })
  for (const n of [30, 100, 1000]) expect(wordPace(n).total).toBeLessThanOrEqual(2500)
  expect(wordPace(1).total).toBe(200)
  const { container } = render(<Reveal text="North led with ₹16,53,115." />)  // reduced motion: final text, no word spans
  expect(container.innerHTML).toBe('<span aria-live="polite">North led with ₹16,53,115.</span>')
})
