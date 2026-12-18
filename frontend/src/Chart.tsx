import { useId } from 'react'
import { Area, Bar, BarChart, CartesianGrid, Cell, ComposedChart, LabelList, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useMode, usePalette } from './mode'
import { reducedMotion } from './motion'
import { CHART_INK, PALETTES } from './palettes'

// The engine sends a Plotly figure (exports still render it server-side). The UI reads its traces into rows and draws
// them with Recharts in the shadcn/ui chart style: horizontal grid only, no axis lines, a card tooltip, rounded bars.
export type Trace = { [key: string]: unknown; type?: string; name?: string; fill?: string }
export type Layout = { [key: string]: unknown }
type Props = { data: Trace[]; layout: Layout; alt: string }

const TYPED = { f8: Float64Array, f4: Float32Array, i4: Int32Array, i2: Int16Array, i1: Int8Array, u4: Uint32Array, u2: Uint16Array, u1: Uint8Array }

/** A trace array: plain JSON, or Plotly's {dtype, bdata: base64} encoding of a typed array. */
export function values(v: unknown): unknown[] {
  if (Array.isArray(v)) return v
  const e = v as { dtype?: keyof typeof TYPED; bdata?: string } | null
  if (!e?.bdata || !e.dtype || !(e.dtype in TYPED)) return []
  const bytes = Uint8Array.from(atob(e.bdata), (c) => c.charCodeAt(0))
  return Array.from(new TYPED[e.dtype](bytes.buffer))
}
const nums = (v: unknown) => values(v).map(Number)
const strs = (v: unknown) => values(v).map(String)

export type BarRow = { x: string; y: number; label?: string }
export type BoxRow = { x: string; lo: number; q1: number; median: number; q3: number; hi: number; mean?: number }
export type LineRow = { x: string; actual?: number; forecast?: number; band?: [number, number] }
export type Model =
  | { kind: 'bar'; rows: BarRow[] }
  | { kind: 'box'; rows: BoxRow[] }
  | { kind: 'line'; rows: LineRow[]; names: { actual: string; forecast: string; band?: string } }

/** The three marks the engine draws: bar (aggregate), box (compare groups), lines with a band (forecast). */
export function toModel(data: Trace[]): Model | null {
  const t = data[0]
  if (!t) return null
  if (t.type === 'bar') {
    const xs = strs(t.x), ys = nums(t.y), labels = strs(t.text)
    return { kind: 'bar', rows: xs.map((x, i) => ({ x, y: ys[i], label: labels[i] })) }
  }
  if (t.type === 'box') {
    const xs = strs(t.x), [q1, md, q3, lo, hi, mean] = ['q1', 'median', 'q3', 'lowerfence', 'upperfence', 'mean'].map((k) => nums(t[k]))
    return { kind: 'box', rows: xs.map((x, i) => ({ x, q1: q1[i], median: md[i], q3: q3[i], lo: lo[i] ?? q1[i], hi: hi[i] ?? q3[i], mean: mean[i] })) }
  }
  const lines = data.filter((d) => d.fill !== 'toself'), band = data.find((d) => d.fill === 'toself')
  const rows = new Map<string, LineRow>()
  const row = (x: string) => rows.get(x) ?? rows.set(x, { x }).get(x)!
  lines.slice(0, 2).forEach((d, k) => strs(d.x).forEach((x, i) => { row(x)[k === 0 ? 'actual' : 'forecast'] = nums(d.y)[i] }))
  if (band) {  // Plotly draws a band as one closed path: x forward with the top edge, then back with the bottom edge
    const bx = strs(band.x), by = nums(band.y), n = bx.length / 2
    for (let i = 0; i < n; i++) row(bx[i]).band = [by[bx.length - 1 - i], by[i]]
  }
  return { kind: 'line', rows: [...rows.values()], names: { actual: lines[0]?.name ?? 'Actual', forecast: lines[1]?.name ?? 'Forecast', band: band?.name } }
}

const text = (v: unknown): string | undefined => typeof v === 'string' ? v : (v as { text?: string } | undefined)?.text
const compact = new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 })
const full = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })

type TipItem = { name?: string; value?: unknown; color?: string; payload?: Record<string, unknown> }
function Tip({ active, payload, label, box }: { active?: boolean; payload?: TipItem[]; label?: string; box?: boolean }) {
  if (!active || !payload?.length) return null
  const r = payload[0].payload as BoxRow | undefined
  const items: [string, unknown, string | undefined][] = box && r
    ? [['Upper quartile', r.q3, undefined], ['Median', r.median, undefined], ['Mean', r.mean, undefined], ['Lower quartile', r.q1, undefined]]
    : payload.map((p) => [p.name ?? '', p.value, p.color])
  return (
    <div className="chart-tip">
      <b>{label}</b>
      {items.filter(([, v]) => v != null).map(([name, v, color]) => (
        <div key={name}>{color && <i style={{ background: color }} />}<span>{name}</span>
          <span className="n">{Array.isArray(v) ? v.map((n) => full.format(Number(n))).join(' – ') : full.format(Number(v))}</span></div>
      ))}
    </div>
  )
}

/** Box plot (not in shadcn/ui): a range bar from lower to upper fence, drawn as whisker, quartile box, median and mean. */
function BoxShape(props: { x?: number; y?: number; width?: number; height?: number; payload?: BoxRow; fill?: string; ink?: string }) {
  const { x = 0, y = 0, width = 0, height = 0, payload: r, fill, ink } = props
  if (!r) return null
  const span = r.hi - r.lo, at = (v: number) => (span ? y + height * (r.hi - v) / span : y + height / 2)
  const cx = x + width / 2, w = Math.min(width, 56), left = cx - w / 2
  return (
    <g>
      <line x1={cx} x2={cx} y1={at(r.hi)} y2={at(r.lo)} stroke={ink} />
      <rect x={left} y={at(r.q3)} width={w} height={Math.max(1, at(r.q1) - at(r.q3))} rx={4} fill={fill} fillOpacity={0.25} stroke={fill} />
      <line x1={left} x2={left + w} y1={at(r.median)} y2={at(r.median)} stroke={fill} strokeWidth={2.5} />
      {r.mean != null && <circle cx={cx} cy={at(r.mean)} r={3} fill={ink} />}
    </g>
  )
}

export function Chart({ data, layout, alt }: Props) {
  const palette = usePalette(), mode = useMode()
  const color = (PALETTES.find((p) => p.id === palette) ?? PALETTES[0])[mode].chart, ink = CHART_INK[mode]
  const model = toModel(data)
  const id = useId().replace(/[^\w-]/g, '')  // one pattern and fade per chart: ids are page-wide
  const peak = model?.kind === 'bar' ? Math.max(...model.rows.map((r) => r.y)) : 0
  const yaxis = (layout.yaxis ?? {}) as { title?: unknown; range?: number[] }
  const title = text(layout.title), ylabel = text(yaxis.title)
  const crowded = (model?.rows.length ?? 0) > 8
  const axis = { tickLine: false, axisLine: false, tickMargin: 8, stroke: ink.muted, fontSize: 12 }
  const xAxis = <XAxis dataKey="x" {...axis} interval={crowded && model!.rows.length <= 16 ? 0 : 'preserveStartEnd'} angle={crowded ? -35 : 0}
    textAnchor={crowded ? 'end' : 'middle'} height={crowded ? 64 : 30} />
  const yAxis = <YAxis {...axis} width={56} tickFormatter={(v: number) => compact.format(v)}
    domain={yaxis.range ?? (model?.kind === 'box' ? ['auto', 'auto'] : [0, 'auto'])} />
  const grid = <CartesianGrid vertical={false} stroke={ink.grid} />
  const tip = <Tooltip content={<Tip box={model?.kind === 'box'} />} cursor={{ fill: ink.grid, fillOpacity: 0.5 }} />
  return (
    <div role="figure" aria-label={alt} className="chart">
      {title && <p className="chart-title">{title}</p>}
      {ylabel && <p className="chart-unit">{ylabel}</p>}
      <ResponsiveContainer width="100%" height={240}>
        {model?.kind === 'bar' ? (
          <BarChart data={model.rows} margin={{ top: crowded ? 8 : 20, right: 8, left: 0, bottom: 0 }}>
            <defs><pattern id={`${id}h`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="6" height="6" fill={color} fillOpacity={0.12} /><rect width="2.5" height="6" fill={color} fillOpacity={0.55} /></pattern></defs>
            {grid}{xAxis}{yAxis}{tip}
            <Bar dataKey="y" name={ylabel ?? 'Value'} fill={color} radius={[10, 10, 4, 4]} maxBarSize={72} isAnimationActive={!reducedMotion()}>
              {!crowded && model.rows.map((r) => <Cell key={r.x} fill={r.y === peak ? color : `url(#${id}h)`} stroke={color} />)}
              {!crowded && <LabelList dataKey="label" position="top" fontSize={11} fill={ink.muted} />}
            </Bar>
          </BarChart>
        ) : model?.kind === 'box' ? (
          <ComposedChart data={model.rows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            {grid}{xAxis}{yAxis}{tip}
            <Bar dataKey={(r: BoxRow) => [r.lo, r.hi]} name={ylabel ?? 'Value'} fill={color} shape={<BoxShape fill={color} ink={ink.text} />} />
          </ComposedChart>
        ) : model?.kind === 'line' ? (
          <ComposedChart data={model.rows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <defs><linearGradient id={`${id}f`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor={ink.muted} stopOpacity={0.25} /><stop offset="1" stopColor={ink.muted} stopOpacity={0} /></linearGradient></defs>
            {grid}{xAxis}{yAxis}{tip}
            <Legend verticalAlign="top" height={28} iconType="plainline" wrapperStyle={{ fontSize: 12, color: ink.text }} />
            {model.names.band && <Area dataKey="band" name={model.names.band} fill={color} fillOpacity={0.18} stroke="none" isAnimationActive={false} />}
            <Area dataKey="actual" name={model.names.actual} stroke={ink.muted} strokeWidth={2} fill={`url(#${id}f)`} dot={false} isAnimationActive={false} />
            <Line dataKey="forecast" name={model.names.forecast} stroke={color} strokeWidth={2} strokeDasharray="5 4" dot={{ r: 3 }} isAnimationActive={false} />
          </ComposedChart>
        ) : <p className="muted">No chart for this result.</p>}
      </ResponsiveContainer>
    </div>
  )
}
