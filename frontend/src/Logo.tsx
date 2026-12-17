import type { Palette } from './palettes'

// Ciara's mark: four rising bars, one per golden-rule swatch of a palette. The accent swatch is too light for a
// light page and the dark swatch too dark for a dark page, so each bar carries a text-colour outline (see Logo.test).
const BARS = [['dark', 8], ['main', 12], ['light', 16], ['accent', 20]] as const

export function LogoMark({ swatches, size = 24 }: { swatches: Palette['swatches']; size?: number }) {
  return (
    <svg className="logo-mark" viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
      {BARS.map(([k, h], i) => (
        <rect key={k} x={1.5 + i * 5.5} y={22.5 - h} width={4} height={h} rx={1.25} fill={swatches[k]}
          stroke="currentColor" strokeWidth={1} vectorEffect="non-scaling-stroke" />
      ))}
    </svg>
  )
}
