import { render } from '@testing-library/react'
import { expect, test } from 'vitest'
import { LogoMark } from './Logo'
import { contrast, PALETTES, PAPER } from './palettes'

const TEXT = { light: '#14161C', dark: '#E8EAF0' }  // --color-text-primary, the bars' outline (currentColor)

test.each(PALETTES)('$name mark: four distinct fills, each bar legible on both pages', (p) => {
  const { container } = render(<LogoMark swatches={p.swatches} />)
  const bars = [...container.querySelectorAll('rect')]
  expect(new Set(bars.map((b) => b.getAttribute('fill')))).toEqual(new Set(Object.values(p.swatches)))
  expect(bars.every((b) => b.getAttribute('stroke') === 'currentColor')).toBe(true)
  for (const mode of ['light', 'dark'] as const) {
    const page = PAPER[mode][0]
    for (const fill of Object.values(p.swatches)) {
      // a bar reads if its fill stands off the page, or its outline does
      expect(Math.max(contrast(fill, page), contrast(TEXT[mode], page)), `${mode} ${fill}`).toBeGreaterThanOrEqual(3)
    }
  }
})
