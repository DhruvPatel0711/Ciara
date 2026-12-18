import { render } from '@testing-library/react'
import { expect, test } from 'vitest'
import { LogoMark, tabIcon } from './Logo'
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

test('the browser tab icon is the same drawing, in the palette and mode of the page', () => {
  const { container } = render(<LogoMark />)
  for (const p of PALETTES) for (const mode of ['light', 'dark'] as const) {
    const svg = decodeURIComponent(tabIcon(p, mode))
    for (const path of container.querySelectorAll('path')) expect(svg).toContain(path.getAttribute('d'))
    expect([...svg.matchAll(/stroke="(#[^"]+)"/g)].map((m) => m[1])).toEqual([p[mode].accent.fill, p[mode].data.fill])
  }
})
