import type { Mode } from './mode'
import type { Palette } from './palettes'

// Ciara's mark: a C made from the donut, its gap closed by one part in the data colour. It draws with the theme's own
// colours, so it follows the palette and the mode by itself. public/favicon.svg is the same drawing.
export function LogoMark({ size = 28 }: { size?: number }) {
  return (
    <svg className="logo-mark" viewBox="0 0 34 34" width={size} height={size} fill="none" strokeWidth="5.5" strokeLinecap="round" aria-hidden="true">
      <path d="M22.5 6.3A12 12 0 1 0 22.5 27.7" stroke="var(--color-accent)" />
      <path d="M28.2 12.8A12 12 0 0 1 28.2 21.2" stroke="var(--color-success)" />
    </svg>
  )
}

/** The same mark as the browser tab icon, in the exact colours of the logo on the page: the app's palette and mode, not the computer's. */
export function tabIcon(p: Palette, mode: Mode): string {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 34 34" fill="none" stroke-width="5.5" stroke-linecap="round"><path stroke="${p[mode].accent.fill}" d="M22.5 6.3A12 12 0 1 0 22.5 27.7"/><path stroke="${p[mode].data.fill}" d="M28.2 12.8A12 12 0 0 1 28.2 21.2"/></svg>`
  return `data:image/svg+xml,${encodeURIComponent(svg)}`
}
