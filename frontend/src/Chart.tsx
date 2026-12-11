import Plotly from 'plotly.js-dist-min'
import { useEffect, useRef } from 'react'

type Props = { data: Plotly.Data[]; layout: Partial<Plotly.Layout>; alt: string }

export function Chart({ data, layout, alt }: Props) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    Plotly.react(el, data, { margin: { t: 40, r: 16, b: 48, l: 56 }, ...layout }, { displaylogo: false, responsive: true })
    return () => Plotly.purge(el)
  }, [data, layout])
  return <div ref={ref} role="figure" aria-label={alt} className="chart" />  // figure, not img: Plotly puts buttons inside
}
