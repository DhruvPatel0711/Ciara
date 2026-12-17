import type Plotly from 'plotly.js-dist-min'
import { useEffect, useRef } from 'react'
import { type Mode, useMode, usePalette } from './mode'
import { CHART_INK, PALETTES } from './palettes'

type Props = { data: Plotly.Data[]; layout: Partial<Plotly.Layout>; alt: string }

// The backend draws figures in Sierra light (report.py SIERRA), so exports have one fixed look.
// In the UI those two colours are swapped by role for the chosen palette and mode; band alpha suffixes survive.
const SIERRA_DATA = /#49A82F/gi, SIERRA_MUTED = /#5A6070/gi

/** Restyle a backend figure to the UI palette and mode. Axis settings from the figure (titles, ranges) are kept. */
export function themeFigure(data: Plotly.Data[], layout: Partial<Plotly.Layout>, paletteId: string, mode: Mode) {
  const chart = (PALETTES.find((p) => p.id === paletteId) ?? PALETTES[0])[mode].chart, ink = CHART_INK[mode]
  const traces = JSON.parse(JSON.stringify(data).replace(SIERRA_DATA, chart).replace(SIERRA_MUTED, ink.muted)) as Plotly.Data[]
  const axis = (a?: Partial<Plotly.LayoutAxis>) => ({ ...a, gridcolor: ink.grid, linecolor: ink.grid, zerolinecolor: ink.grid, color: ink.text })
  return {
    data: traces,
    layout: {
      margin: { t: 40, r: 16, b: 48, l: 56 }, bargap: 0.45, barcornerradius: 4, ...layout,  // thin bars, rounded data ends (dataviz marks)
      colorway: [chart],  // one data colour; Ember stays reserved for status
      paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)',  // the .chart surface shows through
      font: { ...layout.font, color: ink.text },
      xaxis: { showgrid: false, ...axis(layout.xaxis) }, yaxis: axis(layout.yaxis),
    } as Partial<Plotly.Layout>,
  }
}

export function Chart({ data, layout, alt }: Props) {
  const ref = useRef<HTMLDivElement>(null)
  const id = usePalette(), mode = useMode()
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const fig = themeFigure(data, layout, id, mode)
    // Plotly is ~5 MB, so it loads on the first chart instead of in the main bundle
    let lib: typeof Plotly | null = null, gone = false
    import('plotly.js-dist-min').then((m) => {
      if (gone) return
      lib = m.default
      lib.react(el, fig.data, fig.layout, { displaylogo: false, responsive: true })
    })
    return () => { gone = true; lib?.purge(el) }
  }, [data, layout, id, mode])
  return <div ref={ref} role="figure" aria-label={alt} className="chart" />  // figure, not img: Plotly puts buttons inside
}
