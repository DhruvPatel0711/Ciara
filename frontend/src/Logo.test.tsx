import { render } from '@testing-library/react'
import { expect, test } from 'vitest'
import { LogoMark } from './Logo'
import { contrast, PALETTES } from './palettes'

test('the mark draws with the theme colours, so it follows palette and mode', () => {
  const { container } = render(<LogoMark />)
  expect([...container.querySelectorAll('path')].map((p) => p.getAttribute('stroke'))).toEqual(['var(--color-accent)', 'var(--color-success)'])
  expect(container.querySelector('svg')!.getAttribute('aria-hidden')).toBe('true')  // the word beside it is the name
})

test.each(PALETTES)('$name mark: the C reads on both pages and its closing part is another colour', (p) => {
  for (const mode of ['light', 'dark'] as const) {
    expect(contrast(p[mode].accent.fill, p.paper[mode][0]), mode).toBeGreaterThanOrEqual(3)
    expect(p[mode].data.fill, mode).not.toBe(p[mode].accent.fill)
  }
})
