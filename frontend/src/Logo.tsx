// Ciara's mark: a C made from the donut, its gap closed by one part in the data colour. It draws with the theme's own
// colours, so it follows the palette and the mode by itself. public/favicon.svg is the same drawing.
export function LogoMark({ size = 28 }: { size?: number }) {
  return (
    <svg className="logo-mark" viewBox="0 0 34 34" width={size} height={size} fill="none" strokeWidth="5.5" strokeLinecap="round" aria-hidden="true">
      <path d="M25.5 8.5A12 12 0 1 0 25.5 25.5" stroke="var(--color-accent)" />
      <path d="M29 15.2A12 12 0 0 1 29 18.8" stroke="var(--color-success)" />
    </svg>
  )
}
