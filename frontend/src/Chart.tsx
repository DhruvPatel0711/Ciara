import Plotly from 'plotly.js-dist-min'
import { useEffect, useRef } from 'react'
import { useMode, usePalette } from './mode'
import { PALETTES } from './palettes'

type Props = { data: Plotly.Data[]; layout: Partial<Plotly.Layout>; alt: string }

export function Chart({ data, layout, alt }: Props) {
  const ref = useRef<HTMLDivElement>(null)
  const id = usePalette(), mode = useMode()
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const r = (PALETTES.find((p) => p.id === id) ?? PALETTES[0])[mode]
    Plotly.react(el, data, { margin: { t: 40, r: 16, b: 48, l: 56 }, colorway: [r.data.fill, r.accent.fill, r.attention.fill], ...layout }, { displaylogo: false, responsive: true })
    return () => Plotly.purge(el)
  }, [data, layout, id, mode])
  return <div ref={ref} role="figure" aria-label={alt} className="chart" />  // figure, not img: Plotly puts buttons inside
}
