import { useId, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import { flushSync } from 'react-dom'
import type { Quality, Repeat, Span, Stop } from './api'
import { Count, Reveal } from './motion'
import { Scroll } from './Scroll'

// X3: the components picked from the showcase. They draw and format engine values; none of them works a number out.
// Where each one lives and where its numbers come from: docs/ui/x3-placement.md.
const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
const inrShort = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', notation: 'compact', maximumFractionDigits: 1 })
const plain = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })
const plainShort = new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 })
const percent = new Intl.NumberFormat('en-IN', { style: 'percent', maximumFractionDigits: 1 })
export const num = (x: number) => plain.format(x)
export const pct = (x: number) => percent.format(x)
export const money = (x: number, format?: string) => (format === 'inr' ? inr : plain).format(x)
export const short = (x: number, format?: string) => (format === 'inr' ? inrShort : plainShort).format(x)
export const vars = (o: Record<string, string | number>) => o as CSSProperties
export const on = (x: unknown) => (x ? true : undefined)
export const HOVER_MS = 160  // a number that follows the pointer may not trail it

const I = {
  shop: 'M5 9h14l-1 11H6zM9 9V7a3 3 0 0 1 6 0v2', web: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18',
  phone: 'M8 3h8v18H8zM11 18h2', truck: 'M3 7h11v9H3zM14 10h4l3 3v3h-7M7 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM17 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z',
  gift: 'M4 11h16v9H4zM3 7h18v4H3zM12 7v13M12 7c-4 0-5-4-2-4s2 4 2 4 0-4 2-4 2 4-2 4', go: 'M7 17L17 7M9 7h8v8', up: 'M12 19V5M6 11l6-6 6 6',
  file: 'M14 3H7v18h10V8zM14 3v5h5', down: 'M6 9l6 6 6-6', plus: 'M12 5v14M5 12h14', search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16.2 16.2L20 20', close: 'M6 6l12 12M18 6L6 18',
  mic: 'M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3', tick: 'M5 12l5 5 9-10', base: 'M4 6c0-3 16-3 16 0s-16 3-16 0zM4 6v12c0 3 16 3 16 0V6M4 12c0 3 16 3 16 0',
  sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5', moon: 'M20 14A8 8 0 1 1 10 4a6.5 6.5 0 0 0 10 10z',
}
export const Icon = ({ name }: { name: keyof typeof I }) => <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={I[name]} /></svg>

/* ---- Shared base ---- */
/** Words for screen readers only: the button's own text stays part of its name, so voice control can use what it sees. */
export const Sr = ({ children }: { children: ReactNode }) => <span className="sr-only">{children}</span>
/** Arrow keys move focus between the [data-pick] elements of the nearest [data-picks]. */
export function arrows(e: KeyboardEvent<Element>) {
  const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]
  if (!step) return
  e.preventDefault()
  const all = [...e.currentTarget.closest('[data-picks]')!.querySelectorAll<HTMLElement>('[data-pick]')]
  all[(all.indexOf(e.currentTarget as HTMLElement) + step + all.length) % all.length].focus()
}
/** One lit item (mouse over it or keyboard focus on it) and one kept item (click or tap; again, or Escape, lets go). `at` is what to show. */
export function usePick(onEscape?: () => void) {
  const [over, setOver] = useState<number | null>(null)
  const [kept, setKept] = useState<number | null>(null)
  const [stop, setStop] = useState(0)
  const clear = () => { setOver(null); setKept(null); onEscape?.() }
  const toggle = (i: number) => { if (kept === i) { setOver(null); setKept(null) } else setKept(i) }
  // A finger has no hover: its tap goes through click, so touch must not leave a lit item behind
  const point = (i: number) => ({
    onPointerEnter: (e: PointerEvent) => { if (e.pointerType !== 'touch') setOver(i) },
    onPointerLeave: (e: PointerEvent) => { if (e.pointerType !== 'touch') setOver(null) },
  })
  const nav = (i: number) => ({
    ...point(i), 'data-pick': '', 'data-lit': on((over ?? kept) === i), tabIndex: i === stop ? 0 : -1,
    onFocus: (e: { currentTarget: Element }) => { setStop(i); if (e.currentTarget.matches(':focus-visible')) setOver(i) },
    onBlur: () => setOver(null),
    onClick: () => setOver(i),
    onKeyDown: (e: KeyboardEvent<Element>) => { if (e.key === 'Escape') clear(); else arrows(e) },
  })
  const item = (i: number) => ({ ...nav(i), type: 'button' as const, 'aria-pressed': kept === i, onClick: () => toggle(i) })
  return { over, kept, at: over ?? kept, setOver, clear, toggle, point, nav, item }
}
export function Seg({ label, options, value, onPick, className }: { label: string; options: readonly (readonly [string, string?])[]; value: string; onPick: (k: string) => void; className?: string }) {
  return <div className={className} role="group" aria-label={label} data-picks="">{options.map(([k, text]) => <button key={k} type="button" data-pick="" tabIndex={k === value ? 0 : -1} aria-pressed={k === value} aria-label={text && k} onKeyDown={arrows} onClick={() => onPick(k)}>{text ?? k}</button>)}</div>
}
/** Custom dropdown. Focus stays on the button; the arrows move the marked option, Enter picks, Escape closes without picking. */
export function Dropdown<K extends string>({ label, options, value, onPick }: { label: string; options: readonly K[]; value: K; onPick: (k: K) => void }) {
  const [open, setOpen] = useState(false), [mark, setMark] = useState(0), id = useId(), last = options.length - 1
  const show = () => { setMark(options.indexOf(value)); setOpen(true) }
  const pick = (i: number) => { onPick(options[i]); setOpen(false) }
  const key = (e: KeyboardEvent) => {
    if (e.key === 'Escape') { if (open) { e.stopPropagation(); setOpen(false) } return }
    if (e.key === 'Tab') return setOpen(false)
    const to = { ArrowDown: mark + 1, ArrowUp: mark - 1, Home: 0, End: last }[e.key]
    if (to === undefined && e.key !== 'Enter' && e.key !== ' ') return
    e.preventDefault()
    if (!open) show(); else if (to === undefined) pick(mark); else setMark(Math.min(last, Math.max(0, to)))
  }
  return <div className="drop"><button type="button" role="combobox" aria-label={label} aria-haspopup="listbox" aria-expanded={open} aria-controls={id} aria-activedescendant={open ? `${id}-${mark}` : undefined} onClick={() => (open ? setOpen(false) : show())} onKeyDown={key} onBlur={() => setOpen(false)}>{value}<Icon name="down" /></button>
    <div className="drop-menu" data-open={on(open)}><ul id={id} role="listbox" aria-label={label}>{options.map((o, i) => <li key={o} id={`${id}-${i}`} role="option" aria-selected={o === value} data-mark={on(i === mark)} onPointerDown={(e) => e.preventDefault()} onPointerEnter={() => setMark(i)} onClick={() => pick(i)}>{o}<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true"><path d="M5 12l5 5 9-10" /></svg></li>)}</ul></div></div>
}

/* ---- Parts of a whole ---- */
export type Part = { name: string; text: string; share: number; color?: string; note?: ReactNode }
const PARTS = ['var(--m1)', 'var(--m2)', 'var(--m3)', 'color-mix(in oklab, var(--m1) 50%, var(--color-text-secondary))', 'color-mix(in oklab, var(--m2) 45%, var(--color-text-secondary))', 'var(--color-border-control)', 'color-mix(in oklab, var(--m3) 45%, var(--color-text-secondary))']
/** 8. Parts of a whole, as amounts or shares (the engine's). Its centre and its rows always show the same part; `rest` is the
 *  centre when none is picked. */
export function SegmentRing({ label, parts, rest, start = 'Amounts' }: { label: string; parts: Part[]; rest: { name: string; text: string; share?: number }; start?: 'Amounts' | 'Percent' }) {
  const p = usePick(), [as, setAs] = useState<string>(start), color = (i: number) => parts[i].color ?? PARTS[i % PARTS.length]
  const before = parts.map((_, i) => parts.slice(0, i).reduce((a, x) => a + x.share, 0))  // where each arc starts; drawn, never shown
  const show = (x: { text: string; share?: number }) => (as === 'Percent' && x.share !== undefined ? pct(x.share) : x.text), lit = p.at === null ? rest : parts[p.at], says = show(lit)
  return <div className="ring"><Seg className="seg" label="Show as" options={[['Amounts', 'Σ'], ['Percent', '%']]} value={as} onPick={setAs} />
    <div className="ring-plot"><svg viewBox="0 0 120 120" aria-hidden="true">{parts.map((x, i) => { const len = x.share * 100, mid = (before[i] + x.share / 2) * 2 * Math.PI - Math.PI / 2, pad = x.share > 0.999 ? 0 : Math.min(5, len * 0.6)
      return x.share > 0 && <g key={x.name} {...p.point(i)} onClick={() => p.toggle(i)} style={{ transform: p.kept === i ? `translate(${Math.cos(mid) * 2.8}px, ${Math.sin(mid) * 2.8}px)` : undefined }}><circle cx="60" cy="60" r="52" pathLength="100" fill="none" stroke={color(i)} strokeWidth={p.at === i ? 9 : 7} strokeLinecap={pad ? 'round' : undefined} strokeDasharray={`${len - pad} ${100 - len + pad}`} strokeDashoffset={-before[i] * 100 - pad / 2} transform="rotate(-90 60 60)" /></g> })}</svg>
      <p><b data-long={on(says.length > 7)}><Count ms={p.at === null ? undefined : HOVER_MS}>{says}</Count></b>{lit.name}</p></div>
    <div className="ring-rows" role="group" aria-label={label} data-picks="">{parts.map((x, i) => <button key={x.name} {...p.item(i)}><span>{x.name}</span> <b>{x.note}<Count>{show(x)}</Count></b><span><i className="hatch" style={vars({ width: `${x.share * 100}%`, '--c': color(i) })} /></span></button>)}</div></div>
}

/* ---- Answers: groups, gaps ---- */
const iconOf = (name: string): keyof typeof I | null => /store|shop|retail|offline/i.test(name) ? 'shop' : /online|web|site/i.test(name) ? 'web'
  : /\bapp\b|mobile|phone/i.test(name) ? 'phone' : /bulk|wholesale|deliver|market|ship/i.test(name) ? 'truck' : /gift/i.test(name) ? 'gift' : null
/** 2. A few named groups. A channel gets its icon, anything else its first letter. */
export function IconCapsules({ label, rows, format }: { label: string; rows: { name: string; value: number }[]; format?: string }) {
  const p = usePick(), max = Math.max(...rows.map((r) => r.value))
  return <div className="viz"><div className="capsules" role="group" aria-label={label} data-picks="">{rows.map(({ name, value }, i) => { const icon = iconOf(name)
    return <button key={name} {...p.item(i)}><span aria-hidden="true" className={value === max ? 'fill' : 'fill hatch'} style={{ height: `${30 + (value / max) * 55}%` }}><span className="flip">{icon ? <Icon name={icon} /> : <span className="letter">{name[0]?.toUpperCase()}</span>}<b>{short(value, format)}</b></span></span><span>{name}<Sr> {money(value, format)}</Sr></span></button> })}</div></div>
}

/** 17. Medians side by side. Picking one makes it the baseline; the gaps to it come from the engine. */
export function BatteryColumns({ label, rows, gaps, format }: { label: string; rows: { name: string; value: number }[]; gaps: Record<string, Record<string, number>>; format?: string }) {
  const CELLS = 16, p = usePick(), base = p.kept === null ? null : rows[p.kept].name, max = Math.max(...rows.map((r) => r.value))
  const level = (x: number) => Math.round((x / max) * CELLS)
  const says = (name: string, value: number) => {
    if (base === null) return money(value, format)
    if (base === name) return 'baseline'
    const gap = gaps[base][name]
    return gap === 0 ? 'same' : `${gap > 0 ? '+' : '−'}${money(Math.abs(gap), format)}`
  }
  return <div className="viz"><div className="battery" role="group" aria-label={label} data-picks=""><i className="level" data-on={on(p.at !== null)} style={{ transform: `translateY(${190 * (1 - (p.at === null ? 0 : level(rows[p.at].value)) / CELLS)}px)` }} />
    {rows.map(({ name, value }, k) => <button key={name} {...p.item(k)}><span className="cells" aria-hidden="true">{Array.from({ length: CELLS }, (_, i) => <i key={i} data-on={on(CELLS - i <= level(value))} style={vars({ '--h': (CELLS - i) / CELLS })} />)}</span><span>{name}</span> <small><Count>{says(name, value)}</Count></small>{base !== null && <Sr>, median {money(value, format)}</Sr>}</button>)}</div></div>
}

/* ---- Cohorts ---- */
/** 7. Each block is as tall as the customers who could have come back; its fill is the share who did. */
export function OverlapBlocks({ rows }: { rows: { month: number; at_risk: number; retention: number }[] }) {
  const p = usePick(), max = Math.max(...rows.map((r) => r.at_risk)), color = (i: number) => `var(--m${(i % 3) + 1})`
  return <div className="viz"><div className="overlap"><ul className="keys">{rows.map((r, i) => <li key={r.month} data-lit={on(p.at === i)}><i style={{ borderColor: color(i) }} />Month {r.month} <b><Count>{pct(r.retention)}</Count></b></li>)}</ul>
    <div role="group" aria-label="Customers who could return, and the share who did" data-picks="">{rows.map((r, i) => <button key={r.month} {...p.item(i)} style={vars({ height: `${35 + (r.at_risk / max) * 65}%`, '--c': color(i) })}><Sr>Month {r.month}: </Sr><b><Count>{num(r.at_risk)}</Count></b><Sr> customers, {pct(r.retention)} returned</Sr><span className="hatch" style={{ height: `${r.retention * 100}%` }} /></button>)}</div></div></div>
}
/** 20. Where customers stop buying. The share against any stage, and how many left between two, come from the engine. */
export function StepFunnel({ steps }: { steps: Repeat[] }) {
  const p = usePick(), last = steps.length - 1
  // Picks alternate: even = a stage (kept: the new 100%), odd = the gap after it
  const base = p.kept !== null && p.kept % 2 === 0 ? p.kept / 2 : 0
  const tall = (k: number) => Math.min(100, steps[k].share_of[base] * 100), name = (s: Repeat) => (s.times === 1 ? 'Bought' : `${s.times}+ days`)
  return <div className="viz"><div className="funnel" role="group" aria-label="Customers by number of days they bought on" data-picks="">{steps.flatMap((s, k) => [
    <button key={s.times} {...p.item(k * 2)} data-past={on(k < base)} style={{ flexGrow: k < last ? 7 : 10 }}><span className="bars" aria-hidden="true">{Array.from({ length: k < last ? 7 : 10 }, (_, i) => <i key={i} data-on={on(!i)} style={{ height: `${tall(k)}%` }}>{!i && <b><Count>{pct(s.share_of[base])}</Count></b>}</i>)}</span><span>{name(s)}</span> <strong><Count>{num(s.customers)}</Count></strong><Sr>, {pct(s.share_of[base])}</Sr></button>,
    k < last && <button key={`${s.times} gap`} {...p.item(k * 2 + 1)} className="gap"><em>{num(s.left!)} left</em><Sr> between {name(s)} and {name(steps[k + 1])}</Sr><span className="bars" aria-hidden="true">{[1, 2, 3].map((i) => <i key={i} style={{ height: `${tall(k) + ((tall(k + 1) - tall(k)) * i) / 3}%` }} />)}</span></button>])}</div></div>
}

/* ---- Row quality ---- */
/** 13. How many of each row's columns are filled, in four zones that list their rows. */
export function RangeMeter({ q }: { q: Quality }) {
  const p = usePick(), zones = q.zones, share = q.filled_share ?? 0
  const span = (i: number) => `${zones[i].name}, ${zones[i].lo} to ${zones[i].hi}%`, open = p.kept === null ? null : zones[p.kept]
  return <div className="meter4"><span>Values filled in</span><b><Count>{pct(share)}</Count></b><div role="group" aria-label="Rows by how full they are" data-picks=""><i style={{ left: `${share * 100}%` }} />{zones.map((z, i) => <button key={z.name} {...p.item(i)} aria-label={`${span(i)}, ${num(z.rows)} rows`}><em /></button>)}</div>
    <footer><span>{zones[0].name}</span><b>{p.at !== null && <>{span(p.at)}: <Count ms={HOVER_MS}>{num(zones[p.at].rows)}</Count> rows</>}</b><span>{zones.at(-1)!.name}</span></footer>
    {open && <Scroll key={open.name} label={`${open.name} rows`} className="pick-list"><ul>{open.examples.map((r) => <li key={r.row}>Row {num(r.row)}: {r.missing.length ? `no ${r.missing.join(', ')}` : 'every column is filled'}</li>)}<li>{open.more ? `and ${num(open.more)} more` : open.rows ? 'That is all of them' : 'No rows here'}</li></ul></Scroll>}</div>
}
/** 16. The emptiest columns. Pressing one swaps its share for the number of rows. */
export function TickGauge({ columns }: { columns: Quality['columns'] }) {
  const p = usePick()
  return <div className="gauges" role="group" aria-label="Emptiest columns" data-picks="">{columns.map((c, k) => { const share = pct(c.share), [big, small] = p.kept === k ? [num(c.filled), share] : [share, num(c.filled)]
    return <button key={c.name} {...p.item(k)}><span className="dial"><svg viewBox="0 0 120 68" aria-hidden="true">
      {Array.from({ length: 41 }, (_, i) => <line key={i} x1="8" x2="20" y1="62" y2="62" transform={`rotate(${i * 4.5} 60 62)`} strokeWidth="2" data-on={on(i * 2.5 <= c.share * 100)} style={vars({ '--i': i, '--c': c.share < 0.5 ? 'var(--color-warning)' : 'var(--m1)' })} />)}
      <path d="M24 62l7-4v8z" fill="var(--color-text-primary)" style={{ transform: `rotate(${c.share * 180}deg)` }} /></svg><strong><Count>{big}</Count></strong></span><span><span>{c.name}</span> <b>{small}</b></span></button> })}</div>
}

/* ---- Where an answer came from ---- */
const when = (at: string) => new Date(at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
const clip = (s: string) => (s.length > 18 ? `${s.slice(0, 17)}…` : s)
/** 15. The stops one answer passed, from the upload on. */
export function RouteMap({ stops }: { stops: Stop[] }) {
  const p = usePick(), path = p.at === null ? null : stops[p.at].from, open = p.kept === null ? null : stops[p.kept]
  const main = stops.flatMap((s, i) => (s.kind === 'side' ? [] : [i])), gap = 540 / Math.max(1, main.length - 1), join = stops.findIndex((s) => s.kind === 'join')
  const spot = stops.map((s, i) => (s.kind === 'side' ? { x: 80 + (main.indexOf(join) - 1) * gap, y: 140 } : { x: 80 + main.indexOf(i) * gap, y: 70 }))
  const H = join < 0 ? 120 : 190  // no second file, no second line
  const look = (...ends: number[]) => (path ? { 'data-path': ends.every((e) => path.includes(e)) ? 'on' : 'off' } : {})
  return <div className="viz"><Scroll axis="x" className="route"><div className="map" role="group" aria-label="Steps" data-picks=""><svg viewBox={`0 0 700 ${H}`} role="img" aria-label={stops.map((s) => s.name).join(', then ')}>
    {stops.map((s, i) => s.kind === 'side' && <path key={i} className="faint" d={`M${spot[i].x} 140H${spot[join].x - 50}Q${spot[join].x - 10} 140 ${spot[join].x} 70`} {...look(i, join)} />)}
    {main.slice(1).map((to, k) => <path key={to} className="main" d={`M${spot[main[k]].x} 70H${spot[to].x}`} {...look(to)} />)}
    {stops.map((s, i) => { const { x, y } = spot[i]; return <g key={i} {...look(i)} data-kept={on(p.kept === i)} data-lit={on(p.over === i)}><g className="stop" style={{ transformOrigin: `${x}px ${y}px` }}>{s.kind === 'join' ? <rect x={x - 12} y={y - 12} width="24" height="24" rx="5" transform={`rotate(45 ${x} ${y})`} /> : s.kind === 'side' ? <circle className="small" cx={x} cy={y} r="6" /> : <circle cx={x} cy={y} r={s.kind === 'answer' ? 11 : 8} data-on={on(s.kind === 'answer')} />}</g><text x={x} y={s.kind === 'side' ? y + 26 : y - 26}>{clip(s.name)}</text></g> })}</svg>
    {stops.map((s, i) => <button key={i} {...p.item(i)} aria-label={s.name} style={{ left: `${spot[i].x / 7}%`, top: `${(spot[i].y / H) * 100}%` }} />)}</div></Scroll>
    {open && <dl className="stop-card"><dt>{open.name}</dt><dd>{open.did}</dd>{open.at && <><dt>When</dt><dd>{when(open.at)}</dd></>}{open.rows !== null && <><dt>Rows</dt><dd><Count>{num(open.rows)}</Count></dd></>}</dl>}</div>
}

/* ---- Answer and sheet ---- */
export type Cell = { text: string; value?: unknown; n?: boolean }
/** 21. The sentence beside its table. A number in the sentence shows the cells it came from. `lead` is the metric's column,
 *  the index of its highest row (a share points there) and the rows its total adds up. */
export function ChatSheet({ title, sentence, spans = [], columns, rows, lead }: { title: string; sentence: string; spans?: Span[]; columns: string[]; rows: Cell[][]; lead: { column: number; row: number; total: number[] } }) {
  const [open, setOpen] = useState(true), [flash, setFlash] = useState<{ cells: readonly number[]; n: number }>({ cells: [], n: 0 })
  const W = columns.length, drop = () => setFlash((f) => ({ ...f, cells: [] })), p = usePick(drop), toggle = useRef<HTMLButtonElement>(null), sheet = useRef<HTMLDivElement>(null)
  const cite = (cells: number[]) => {
    flushSync(() => { p.clear(); setOpen(true); setFlash((f) => ({ cells, n: f.n + 1 })) })
    sheet.current!.querySelector('[data-from]')?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
  }
  const at = (y: number, x: number) => (y + 1) * W + x
  const source = (s: Span): number[] => {
    if (typeof s.value !== 'number') return []
    if (s.token === 'total') return lead.total.map((y) => at(y, lead.column))
    if (s.token === 'top_share' || s.token === 'top_value') return [at(lead.row, lead.column)]
    return rows.flatMap((r, y) => r.flatMap((c, x) => (c.value === s.value ? [at(y, x)] : [])))
  }
  const parts: ReactNode[] = []
  let pos = 0
  for (const s of spans) {
    const cells = source(s)
    if (!cells.length) continue
    parts.push(sentence.slice(pos, s.start), <button key={s.start} type="button" className="cite" aria-label={`${s.shown}, show ${cells.length > 1 ? 'its cells' : 'its cell'}`} onClick={() => cite(cells)}>{s.shown}</button>)
    pos = s.end
  }
  parts.push(sentence.slice(pos))
  const r = p.at === null ? null : Math.floor(p.at / W), c = p.at === null ? null : p.at % W
  const key = (e: KeyboardEvent<HTMLTableCellElement>, i: number) => {
    const to = { ArrowRight: i % W < W - 1 ? i + 1 : i, ArrowLeft: i % W ? i - 1 : i, ArrowDown: i + W, ArrowUp: i - W }[e.key]
    if (to !== undefined) { e.preventDefault(); sheet.current!.querySelectorAll<HTMLElement>('[data-pick]')[to]?.focus() } else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); drop(); p.toggle(i) } else if (e.key === 'Escape') p.clear()
  }
  const grid: Cell[][] = [columns.map((text, x) => ({ text, n: rows[0]?.[x]?.n })), ...rows]
  return <div className="viz"><div className="split" data-open={on(open)} onKeyDown={(e) => { if (e.key === 'Escape') drop() }}><div className="talk"><p className="answer"><Reveal text={sentence}>{parts}</Reveal></p><button ref={toggle} type="button" className="open" aria-expanded={open} onClick={() => setOpen(!open)}><Icon name="file" /> {open ? 'Hide the table' : 'Show the table'}</button></div>
    {open && <div className="sheet" ref={sheet}><header><b>{title}</b><button type="button" aria-label="Close the table" onClick={() => { setOpen(false); toggle.current!.focus() }}>✕</button></header><Scroll axis="both"><table role="grid" aria-label={title}><thead><tr><td />{columns.map((h, i) => <th key={h} scope="col" data-lit={on(c === i)}>{String.fromCharCode(65 + i)}</th>)}</tr></thead><tbody>
      {grid.map((row, y) => <tr key={y}><th scope="row" data-lit={on(r === y)}>{y + 1}</th>{row.map((cell, x) => { const i = y * W + x, from = flash.cells.includes(i)
        return <td key={from ? `${x}-${flash.n}` : x} {...p.nav(i)} role="gridcell" data-from={on(from)} aria-selected={p.kept === i} className={cell.n ? 'n' : undefined} onClick={() => { drop(); p.toggle(i) }} onKeyDown={(e) => key(e, i)}>{!y ? <b>{cell.text}</b> : cell.n && !from ? <Count>{cell.text}</Count> : cell.text}</td> })}</tr>)}</tbody></table></Scroll></div>}</div></div>
}
