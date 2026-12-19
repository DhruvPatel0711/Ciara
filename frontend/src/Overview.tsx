import { useEffect, useId, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent, type ReactNode } from 'react'
import { api, type Overview as Data } from './api'
import { Busy } from './Busy'
import { Count } from './motion'
import { Scroll } from './Scroll'
import { HOVER_MS, Seg, Sr, arrows, money, num, on, short, usePick, vars } from './viz'

type Metric = Data['metrics'][number]
const dayText = (iso: string, long?: boolean) => new Date(`${iso}T00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: long ? 'numeric' : undefined })
const monthText = (iso: string, long?: boolean) => new Date(`${iso}T00:00`).toLocaleDateString('en-IN', long ? { month: 'long', year: 'numeric' } : { month: 'short' })
/** A question sent to Chat about one file; it waits in the chat box until you send it. */
export type AskChat = (datasetId: string, question: string) => void
export const Tile = ({ title, wide, ask, onAsk, children }: { title: string; wide?: boolean; ask?: string | null; onAsk?: (question: string) => void; children: ReactNode }) => <div className={wide ? 'glance-card wide' : 'glance-card'}>
  <div className="card-top"><h3>{title}</h3>{ask && onAsk && <button type="button" className="chip" aria-label={`Ask in Chat: ${ask}`} onClick={() => onAsk(ask)}>Ask in Chat</button>}</div>{children}</div>

/** 3. A summary beside its months. Picking a month shows that month in the panel. */
function SidePanelBars({ metrics, months, averages }: { metrics: Metric[]; months: Data['months']; averages: Data['averages'] }) {
  const p = usePick(), [tab, setTab] = useState(metrics[0].name), m = metrics.find((x) => x.name === tab) ?? metrics[0]
  const values = months.map((x) => x.values[m.id]), max = Math.max(...values, 1), top = [...values].sort((a, b) => b - a).slice(0, Math.min(3, months.length - 1))
  // The button keeps its place while hidden, so picking a month moves nothing. It goes away when pressed, so focus moves to the measure switch instead of being lost
  const back = (e: MouseEvent) => { e.currentTarget.closest('.sidebars')!.querySelector<HTMLElement>('.seg [aria-pressed=true]')!.focus(); p.clear() }
  return <div className="sidebars">
    <aside><em>{p.at === null ? 'Monthly average' : monthText(months[p.at].month, true)}</em><dl>{metrics.map((x) => <div key={x.id}><dt>{x.name}</dt><dd><Count ms={p.at === null ? undefined : HOVER_MS}>{short(p.at === null ? averages[x.id] : months[p.at].values[x.id], x.format)}</Count></dd></div>)}</dl></aside>
    <div><div className="bar-top"><button type="button" className="chip" style={{ visibility: p.kept === null ? 'hidden' : undefined }} onClick={back}>Back to average</button><Seg className="seg" label="Measure" options={metrics.map((x) => [x.name] as const)} value={m.name} onPick={setTab} /></div>
      <div className="tagged" role="group" aria-label="Months" data-picks="">{months.map((x, i) => { const n = values[i], best = top.includes(n)
        return <button key={x.month} {...p.item(i)}><span className="area" aria-hidden="true"><span key={m.id} className={best ? 'bar hatch' : 'bar'} style={{ height: `${Math.max(0, (n / max) * 84)}%` }}>{best && <b><Count>{short(n, m.format)}</Count></b>}</span></span><span aria-hidden="true">{monthText(x.month)}</span><Sr>{monthText(x.month, true)}, {m.name} {money(n, m.format)}</Sr></button> })}</div></div>
  </div>
}

const COLORS = ['var(--m1)', 'var(--m2)', 'var(--color-text-secondary)']
/** 4. Drag to read any day. Each line runs on its own scale, because money and counts share no axis. */
function TrendScrubber({ metrics, days }: { metrics: Metric[]; days: Data['days'] }) {
  const last = days.length - 1, [at, setAt] = useState(last), [off, setOff] = useState<readonly string[]>([]), p = usePick(() => setOff([]))
  // Showing a line again also thickens it, so touch gets the emphasis too
  const flip = (n: string, i: number) => { const hidden = off.includes(n); setOff(hidden ? off.filter((o) => o !== n) : [...off, n]); p.setOver(hidden ? i : null) }
  const lines = metrics.map((m, i) => { const d = days.map((x) => x.values[m.id]), lo = Math.min(...d), hi = Math.max(...d)
    return { m, color: COLORS[i], y: d.map((n) => 185 - ((n - lo) / (hi - lo || 1)) * 165) } })
  const x = (i: number) => (i / last) * 600, path = (y: number[], a: number, b: number) => y.slice(a, b).map((n, i) => `${i ? 'L' : 'M'}${x(a + i)} ${n}`).join('')
  return <div className="scrub">
    <div className="keys" role="group" aria-label="Lines" data-picks="">{lines.map(({ m, color }, i) => <button key={m.id} {...p.item(i)} aria-pressed={!off.includes(m.id)} onClick={() => flip(m.id, i)}><i style={{ borderColor: color }} /><span>{m.name}</span> <b style={{ minWidth: `${Math.max(...days.map((x) => money(x.values[m.id], m.format).length))}ch` }}><Count ms={at === last ? undefined : HOVER_MS}>{money(days[at].values[m.id], m.format)}</Count></b></button>)}</div>
    <div className="scrub-plot"><svg viewBox="0 0 600 200" preserveAspectRatio="none" aria-hidden="true">
      {[40, 80, 120, 160].map((g) => <line key={g} x1="0" x2="600" y1={g} y2={g} stroke="var(--color-border)" vectorEffect="non-scaling-stroke" />)}
      {lines.map(({ m, color, y }, i) => <g key={m.id} className="series" data-off={on(off.includes(m.id))} fill="none" stroke={color} strokeWidth={p.over === i ? 4.5 : 2}><path d={path(y, 0, at + 1)} vectorEffect="non-scaling-stroke" /><path d={path(y, at, last + 1)} opacity="0.3" vectorEffect="non-scaling-stroke" /></g>)}
      <line x1={x(at)} x2={x(at)} y1="0" y2="200" stroke="var(--color-text-primary)" strokeDasharray="3 4" vectorEffect="non-scaling-stroke" /></svg>
      {lines.map(({ m, color, y }) => !off.includes(m.id) && <i key={m.id} className="dot" style={{ left: `${(at / last) * 100}%`, top: `${y[at] / 2}%`, borderColor: color }} />)}
      <input type="range" min="0" max={last} value={at} onChange={(e) => setAt(Number(e.target.value))} aria-label="Day" aria-valuetext={dayText(days[at].day, true)} /></div>
    <div className="day" style={{ left: `clamp(3.5rem, ${(at / last) * 100}%, calc(100% - 3.5rem))` }}>{dayText(days[at].day, true)}</div>
  </div>
}

/** 5. The same metric by another column. A heading sorts; the third press puts the engine's order back. */
function FolderTabs({ groups, metric, at, onTab }: { groups: Data['groups']; metric: Metric; at: number; onTab: (i: number) => void }) {
  const label = (c: string) => c.replaceAll('_', ' ').replace(/^./, (x) => x.toUpperCase())
  const [sort, setSort] = useState<{ col: number; dir: number } | null>(null), p = usePick()
  const group = groups[at], tab = label(group.column), keys = ['name', 'rows', 'value'] as const
  const first = (col: number) => (col ? -1 : 1)
  const press = (col: number) => setSort(sort?.col !== col ? { col, dir: first(col) } : sort.dir === first(col) ? { col, dir: -first(col) } : null)
  const rows = sort ? [...group.rows].sort((a, b) => sort.dir * (sort.col ? Number(a[keys[sort.col]]) - Number(b[keys[sort.col]]) : a.name.localeCompare(b.name))) : group.rows
  return <div className="folder"><Seg className="tabs" label="Group by" options={groups.map((g) => [label(g.column)] as const)} value={tab} onPick={(k) => { onTab(groups.findIndex((g) => label(g.column) === k)); setSort(null) }} />
    <div style={vars({ '--rows': Math.min(8, Math.max(...groups.map((g) => g.rows.length))) })}><Scroll key={group.column}><table aria-label={`${metric.name} by ${group.column}`}><thead><tr data-picks="">{[tab, 'Rows', metric.name].map((h, c) => <th key={c} className={c ? 'n' : undefined} aria-sort={sort?.col === c ? (sort.dir === 1 ? 'ascending' : 'descending') : undefined}>
      <button type="button" data-pick="" tabIndex={c === (sort?.col ?? 0) ? 0 : -1} onClick={() => press(c)} onKeyDown={(e) => { if (e.key === 'Escape') setSort(null); else arrows(e) }}>{h}<span aria-hidden="true">{sort?.col !== c ? '↕' : sort.dir === 1 ? '↑' : '↓'}</span></button></th>)}</tr></thead>
      <tbody data-picks="">{rows.map((r, i) => <tr key={group.column + r.name} {...p.nav(i)}><td>{r.name}</td><td className="n"><Count>{num(r.rows)}</Count></td><td className="n"><Count>{money(r.value, metric.format)}</Count></td></tr>)}</tbody></table></Scroll></div></div>
}

/** 10. Pick a day of the week, see its total. One day is always picked: letting go returns to the best one. */
function LollipopWeek({ days, metric }: { days: Data['weekdays']; metric: Metric }) {
  const p = usePick(), max = Math.max(...days.map((d) => d.value), 1), best = days.findIndex((d) => d.value === Math.max(...days.map((x) => x.value))), at = p.kept ?? best
  const h = (x: number) => Math.max(0, x / max)
  return <div className="lolly" role="group" aria-label="Days of the week" data-picks="">
    <div className="slide" aria-hidden="true" style={vars({ width: `${100 / days.length}%`, transform: `translateX(${at * 100}%)`, '--h': h(days[at].value) })}><b><Count ms={p.kept === null ? undefined : HOVER_MS}>{short(days[at].value, metric.format)}</Count></b><i /></div>
    {days.map((d, i) => <button key={d.name} {...p.item(i)} aria-pressed={i === at} aria-label={`${d.name}, ${money(d.value, metric.format)}`}>
      <span className="stem" style={vars({ '--h': h(d.value) })}><i />{i !== at && <em aria-hidden="true">{short(d.value, metric.format)}</em>}</span><span className="day-dot" aria-hidden="true">{d.name[0]}</span></button>)}</div>
}

/** 14. A number and how it got there. It always returns to the newest day. */
function SparkEnd({ days, metric }: { days: Data['days']; metric: Metric }) {
  const id = useId(), d = days.map((x) => x.values[metric.id]), last = d.length - 1, lo = Math.min(...d), hi = Math.max(...d)
  const y = d.map((n) => 78 - ((n - lo) / (hi - lo || 1)) * 60), line = y.map((n, i) => `${i ? 'L' : 'M'}${(i / last) * 290} ${n}`).join('')
  const [at, setAt] = useState(last), timer = useRef(0)
  useEffect(() => () => clearTimeout(timer.current), [])
  const value = money(d[at], metric.format), day = dayText(days[at].day), go = (i: number) => setAt(Math.min(last, Math.max(0, i)))
  const read = (e: PointerEvent) => { clearTimeout(timer.current); const r = e.currentTarget.getBoundingClientRect(); go(Math.round(((e.clientX - r.left) / r.width) * (300 / 290) * last)) }
  // A finger lifts at once, so its reading stays long enough to be read
  const leave = (e: PointerEvent) => { clearTimeout(timer.current); if (e.pointerType === 'touch') timer.current = window.setTimeout(() => setAt(last), 1500); else setAt(last) }
  const key = (e: KeyboardEvent) => { const to = { ArrowRight: at + 1, ArrowUp: at + 1, ArrowLeft: at - 1, ArrowDown: at - 1, Home: 0, End: last, Escape: last }[e.key]; if (to !== undefined) { e.preventDefault(); go(to) } }
  return <div className="spark"><span>{metric.name} on {day}</span><p><b><Count ms={at === last ? undefined : HOVER_MS}>{value}</Count></b></p>
    <div role="slider" tabIndex={0} aria-label={`${metric.name} by day`} aria-valuemin={1} aria-valuemax={last + 1} aria-valuenow={at + 1} aria-valuetext={`${day}, ${value}`} onPointerMove={read} onPointerDown={read} onPointerLeave={leave} onKeyDown={key} onBlur={() => setAt(last)}>
      <svg viewBox="0 0 300 88" aria-hidden="true"><defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop stopColor="var(--m1)" stopOpacity="0.3" /><stop offset="1" stopColor="var(--m1)" stopOpacity="0" /></linearGradient></defs>
        <path d="M0 14H290M0 80H290" stroke="var(--color-border-emphasized)" strokeDasharray="4 4" /><path d={`${line}V80H0z`} fill={`url(#${id})`} /><path d={line} fill="none" stroke="var(--m1)" strokeWidth="2.5" strokeLinejoin="round" />
        <g className="end" style={{ transform: `translateX(${(at / last) * 290}px)` }}><path d="M0 14V88" stroke="var(--color-text-primary)" strokeDasharray="3 3" /><circle r="5" fill="var(--m1)" stroke="var(--color-background-surface)" strokeWidth="2" style={{ transform: `translateY(${y[at]}px)` }} /></g></svg></div></div>
}

/** A file with no dates: its figures over every row. */
const WholeFile = ({ metrics, totals }: { metrics: Metric[]; totals: Record<string, number> }) => <dl className="totals">{metrics.map((m) => <div key={m.id}><dt>{m.name}</dt><dd><Count>{money(totals[m.id], m.format)}</Count></dd></div>)}</dl>

/** One file at a glance, above the question: what the engine can say about it without being asked. */
export function Overview({ datasetId, filename, onAsk }: { datasetId: string; filename: string; onAsk?: AskChat }) {
  const [tab, setTab] = useState(0), [o, setO] = useState<Data | null>(null), [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    api.overview(datasetId).then((x) => live && setO(x)).catch((e) => live && setError((e as Error).message))
    return () => { live = false }
  }, [datasetId])
  const main = o?.metrics?.[0], ask = onAsk && ((q: string) => onAsk(datasetId, q))
  return (
    <section className="glance stack" aria-labelledby="glance-h">
      <h2 id="glance-h">{filename} at a glance</h2>
      {error ? <p className="muted">{error}</p> : !o || !main ? <p className="working"><Busy activity="calc" /></p>
        : <div className="viz glance-grid">
            {o.totals && <Tile title="The whole file" ask={o.asks.total} onAsk={ask}><WholeFile metrics={o.metrics} totals={o.totals} /></Tile>}
            {o.months.length > 1 && <Tile title="Month by month" wide ask={o.asks.month} onAsk={ask}><SidePanelBars metrics={o.metrics} months={o.months} averages={o.averages} /></Tile>}
            {o.days.length > 2 && <Tile title="Day by day" wide ask={o.asks.day} onAsk={ask}><TrendScrubber metrics={o.metrics} days={o.days} /></Tile>}
            {o.groups.length > 0 && <Tile title={`${main.name}, split up`} ask={o.groups[tab].ask} onAsk={ask}><FolderTabs groups={o.groups} metric={main} at={tab} onTab={setTab} /></Tile>}
            {o.weekdays.length > 1 && <Tile title={`${main.name} by day of the week`} ask={o.asks.weekday} onAsk={ask}><LollipopWeek days={o.weekdays} metric={main} /></Tile>}
            {o.days.length > 2 && o.metrics[1] && <Tile title={`${o.metrics[1].name} per day`} ask={o.asks.second} onAsk={ask}><SparkEnd days={o.days} metric={o.metrics[1]} /></Tile>}
          </div>}
    </section>
  )
}
