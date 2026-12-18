import { useEffect, useId, useRef, useState, type ComponentType, type CSSProperties, type FormEvent, type KeyboardEvent, type MouseEvent, type PointerEvent, type ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { reducedMotion } from '../src/motion'
import { setMode, useMode } from '../src/mode'
import { Scroll } from './scroll'

// Figures worked out in this file are sample maths. In an app they must come from the backend, as they do in Ciara's src/viz.tsx.
const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
const num = (x: number) => x.toLocaleString('en-IN')
const v = (o: Record<string, string | number>) => o as CSSProperties
const on = (x: unknown) => (x ? true : undefined)
const Ico = ({ d }: { d: string }) => <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
const I = {
  shop: 'M5 9h14l-1 11H6zM9 9V7a3 3 0 0 1 6 0v2', web: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18',
  phone: 'M8 3h8v18H8zM11 18h2', truck: 'M3 7h11v9H3zM14 10h4l3 3v3h-7M7 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM17 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z',
  gift: 'M4 11h16v9H4zM3 7h18v4H3zM12 7v13M12 7c-4 0-5-4-2-4s2 4 2 4 0-4 2-4 2 4-2 4', go: 'M7 17L17 7M9 7h8v8', up: 'M12 19V5M6 11l6-6 6 6',
  file: 'M14 3H7v18h10V8zM14 3v5h5', down: 'M6 9l6 6 6-6',
  sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5', moon: 'M20 14A8 8 0 1 1 10 4a6.5 6.5 0 0 0 10 10z',
}

/* ---- Shared base ---- */
/** Words for screen readers only: the button's own text stays part of its name, so voice control can use what it sees. */
const Sr = ({ children }: { children: ReactNode }) => <span className="sr-only">{children}</span>
/** Arrow keys move focus between the [data-pick] elements of the nearest [data-picks]. */
function arrows(e: KeyboardEvent<Element>) {
  const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]
  if (!step) return
  e.preventDefault()
  const all = [...e.currentTarget.closest('[data-picks]')!.querySelectorAll<HTMLElement>('[data-pick]')]
  all[(all.indexOf(e.currentTarget as HTMLElement) + step + all.length) % all.length].focus()
}
/** One lit item (mouse over it or keyboard focus on it) and one kept item (click or tap; again, or Escape, lets go). `at` is what to show. */
function usePick(onEscape?: () => void) {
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
function Seg<K extends string>({ label, options, value, onPick, className }: { label: string; options: readonly (readonly [K, string?])[]; value: K; onPick: (k: K) => void; className?: string }) {
  return <div className={className} role="group" aria-label={label} data-picks="">{options.map(([k, text]) => <button key={k} type="button" data-pick="" tabIndex={k === value ? 0 : -1} aria-pressed={k === value} aria-label={text && k} onKeyDown={arrows} onClick={() => onPick(k)}>{text ?? k}</button>)}</div>
}

/** Custom dropdown. Focus stays on the button; the arrows move the marked option, Enter picks, Escape closes without picking. */
function Dropdown<K extends string>({ label, options, value, onPick }: { label: string; options: readonly K[]; value: K; onPick: (k: K) => void }) {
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
  return <div className="drop"><button type="button" role="combobox" aria-label={label} aria-haspopup="listbox" aria-expanded={open} aria-controls={id} aria-activedescendant={open ? `${id}-${mark}` : undefined} onClick={() => (open ? setOpen(false) : show())} onKeyDown={key} onBlur={() => setOpen(false)}>{value}<Ico d={I.down} /></button>
    <div className="drop-menu" data-open={on(open)}><ul id={id} role="listbox" aria-label={label}>{options.map((o, i) => <li key={o} id={`${id}-${i}`} role="option" aria-selected={o === value} data-mark={on(i === mark)} onPointerDown={(e) => e.preventDefault()} onPointerEnter={() => setMark(i)} onClick={() => pick(i)}>{o}<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true"><path d="M5 12l5 5 9-10" /></svg></li>)}</ul></div></div>
}

/* ---- Codename ---- */
function SharePills() {
  const rows = [['North', 1050, 34.4], ['West', 877, 28.7], ['South', 735, 24.1], ['East', 386, 12.7]] as const, p = usePick()
  return <div className="pills" role="group" aria-label="Regions" data-picks="" data-fade={p.over !== null ? 'all' : on(p.kept !== null)}>{rows.map(([n, a, pc], i) => (
    <button key={n} {...p.item(i)} style={{ flexGrow: pc }}><Sr>{n} </Sr><i aria-hidden="true" style={v({ '--o': 1 - i * 0.22 })}>{n[0]}</i><b>{inr.format(a * 1e4)}</b> <span>{pc}%</span></button>))}</div>
}
function IconCapsules() {
  const cols = [['Store', 62, 'shop', true], ['Online', 100, 'web', false], ['App', 78, 'phone', false], ['Bulk', 44, 'truck', false], ['Gift', 88, 'gift', true]] as const, p = usePick()
  return <div className="capsules" role="group" aria-label="Channels" data-picks="">{cols.map(([n, h, ic, hatch], i) => (
    <button key={n} {...p.item(i)}><span aria-hidden="true" className={hatch ? 'fill hatch' : 'fill'} style={{ height: `${h}%` }}><span className="flip"><Ico d={I[ic]} /><b>₹{h}L</b></span></span><span>{n}<Sr> ₹{h}L</Sr></span></button>))}</div>
}
function SidePanelBars() {
  const DATA = { Sales: [69, 41, 110, 78, 52, 93, 60, 84], Orders: [40, 66, 58, 91, 72, 45, 88, 97], Returns: [12, 20, 9, 26, 15, 22, 11, 18] }
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August'], p = usePick()
  const [tab, setTab] = useState<keyof typeof DATA>('Sales')
  const d = DATA[tab], max = Math.max(...d), top = [...d].sort((a, b) => b - a).slice(0, 3)
  const side = (k: keyof typeof DATA) => `${k === 'Sales' ? '₹' : ''}${p.at === null ? (DATA[k].reduce((a, b) => a + b) / 8).toFixed(1) : DATA[k][p.at]}K`
  // The button goes away when pressed, so focus moves to the measure switch instead of being lost
  const back = (e: MouseEvent) => { e.currentTarget.closest('.sidebars')!.querySelector<HTMLElement>('.seg [aria-pressed=true]')!.focus(); p.clear() }
  return <div className="sidebars">
    <aside><em>{p.at === null ? 'Monthly average' : MONTHS[p.at]}</em><dl><dt>Sales</dt><dd>{side('Sales')}</dd><dt>Orders</dt><dd>{side('Orders')}</dd><dt>Returns</dt><dd>{side('Returns')}</dd></dl></aside>
    <div><div className="bar-top">{p.kept !== null && <button type="button" className="chip" onClick={back}>Back to average</button>}<Seg className="seg" label="Measure" options={[['Sales'], ['Orders'], ['Returns']]} value={tab} onPick={setTab} /></div>
      <div className="tagged" role="group" aria-label="Months" data-picks="">{d.map((x, i) => <button key={i} {...p.item(i)}><span className="area" aria-hidden="true"><span key={tab} className={top.includes(x) ? 'bar hatch' : 'bar'} style={{ height: `${(x / max) * 84}%` }}>{top.includes(x) && <b>{x}K</b>}</span></span><span aria-hidden="true">{MONTHS[i].slice(0, 3)}</span><Sr>{MONTHS[i]}, {tab} {x}K</Sr></button>)}</div></div>
  </div>
}

/* ---- Marketing ---- */
const wave = (seed: number, amp: number) => Array.from({ length: 60 }, (_, i) => 50 + amp * Math.sin(i / 5 + seed) + amp * 0.5 * Math.sin(i / 1.7 + seed * 3) + (i - 30) * 0.15 * (seed - 1.5))
const SERIES = [['Sales', wave(1, 14), 'var(--m1)'], ['Orders', wave(2.2, 11), 'var(--m2)'], ['Returns', wave(4, 8), 'var(--color-text-secondary)']] as const
function TrendScrubber() {
  const [at, setAt] = useState(40)
  const [off, setOff] = useState<readonly string[]>([])
  const p = usePick(() => setOff([]))
  // Showing a line again also thickens it, so touch gets the emphasis too
  const flip = (n: string, i: number) => { const hidden = off.includes(n); setOff(hidden ? off.filter((o) => o !== n) : [...off, n]); p.setOver(hidden ? i : null) }
  const x = (i: number) => (i / 59) * 600, y = (n: number) => 200 - n * 1.9
  const line = (d: readonly number[], a: number, b: number) => d.slice(a, b).map((n, i) => `${i ? 'L' : 'M'}${x(a + i)} ${y(n)}`).join('')
  const day = new Date(2026, 9, 1 + at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
  return <div className="scrub">
    <div className="keys" role="group" aria-label="Lines" data-picks="">{SERIES.map(([n, d, c], i) => <button key={n} {...p.item(i)} aria-pressed={!off.includes(n)} onClick={() => flip(n, i)}><i style={{ borderColor: c }} /><span>{n}</span> <b>{d[at].toFixed(1)}</b></button>)}</div>
    <div className="scrub-plot"><svg viewBox="0 0 600 200" preserveAspectRatio="none" aria-hidden="true">
      {[40, 80, 120, 160].map((g) => <line key={g} x1="0" x2="600" y1={g} y2={g} stroke="var(--color-border)" vectorEffect="non-scaling-stroke" />)}
      {SERIES.map(([n, d, c], i) => <g key={n} className="series" data-off={on(off.includes(n))} fill="none" stroke={c} strokeWidth={p.over === i ? 4.5 : 2}><path d={line(d, 0, at + 1)} vectorEffect="non-scaling-stroke" /><path d={line(d, at, 60)} opacity="0.3" vectorEffect="non-scaling-stroke" /></g>)}
      <line x1={x(at)} x2={x(at)} y1="0" y2="200" stroke="var(--color-text-primary)" strokeDasharray="3 4" vectorEffect="non-scaling-stroke" /></svg>
      {SERIES.map(([n, d, c]) => !off.includes(n) && <i key={n} className="dot" style={{ left: `${(at / 59) * 100}%`, top: `${y(d[at]) / 2}%`, borderColor: c }} />)}
      <input type="range" min="0" max="59" value={at} onChange={(e) => setAt(Number(e.target.value))} aria-label="Day" aria-valuetext={day} /></div>
    <div className="day" style={{ left: `clamp(2rem, ${(at / 59) * 100}%, calc(100% - 2rem))` }}>{day}</div>
  </div>
}
function FolderTabs() {
  const TABS = { Region: [['North', 953, 10503775], ['West', 859, 8770533], ['South', 730, 7352712]], Channel: [['Online', 1410, 14220180], ['Store', 1112, 11033070], ['App', 478, 5236859]], Category: [['Home', 1204, 12780440], ['Fashion', 996, 9844120], ['Toys', 800, 7865549]] } as const
  const [tab, setTab] = useState<keyof typeof TABS>('Region')
  const [sort, setSort] = useState<{ col: number; dir: number } | null>(null), p = usePick()
  // First press: names A to Z, numbers largest first. Second: the other way. Third, or Escape: the original order.
  const first = (col: number) => (col ? -1 : 1)
  const press = (col: number) => setSort(sort?.col !== col ? { col, dir: first(col) } : sort.dir === first(col) ? { col, dir: -first(col) } : null)
  const rows = sort ? [...TABS[tab]].sort((a, b) => sort.dir * (sort.col ? Number(a[sort.col]) - Number(b[sort.col]) : a[0].localeCompare(b[0]))) : TABS[tab]
  return <div className="folder"><Seg className="tabs" label="View" options={[['Region'], ['Channel'], ['Category']]} value={tab} onPick={(k) => { setTab(k); setSort(null) }} />
    <table><thead><tr data-picks="">{[tab, 'Rows', 'Net sales'].map((h, c) => <th key={c} className={c ? 'n' : undefined} aria-sort={sort?.col === c ? (sort.dir === 1 ? 'ascending' : 'descending') : undefined}>
      <button type="button" data-pick="" tabIndex={c === (sort?.col ?? 0) ? 0 : -1} onClick={() => press(c)} onKeyDown={(e) => { if (e.key === 'Escape') setSort(null); else arrows(e) }}>{h}<span aria-hidden="true">{sort?.col !== c ? '↕' : sort.dir === 1 ? '↑' : '↓'}</span></button></th>)}</tr></thead>
      <tbody data-picks="">{rows.map(([a, b, c], i) => <tr key={a} {...p.nav(i)}><td>{a}</td><td className="n">{num(b)}</td><td className="n">{inr.format(c)}</td></tr>)}</tbody></table></div>
}
function ExpandableRecord() {
  const rows = [['Today, 2:12 pm', 'Net sales by region', 'North leads with ₹1,05,03,775, then West and South.', true], ['Today, 8:34 am', 'Profit by region', 'North made the most profit.', false], ['Yesterday', 'Orders by channel', 'Online leads with 1,410 orders, then Store and App.', true]] as const
  const [busy, setBusy] = useState<number | null>(null)
  const [again, setAgain] = useState<readonly number[]>([])
  const [report, setReport] = useState<number | null>(null)
  const [cost, setCost] = useState(''), [fixed, setFixed] = useState(false)
  const file = useRef<HTMLInputElement>(null), timer = useRef(0)
  useEffect(() => () => clearTimeout(timer.current), [])
  const ask = (i: number) => { clearTimeout(timer.current); setBusy(i); timer.current = window.setTimeout(() => { setBusy(null); setAgain((a) => [...a, i]); if (i === 1 && cost) setFixed(true) }, 900) }
  return <div className="records" data-picks=""><input ref={file} type="file" accept=".csv,.xlsx" hidden aria-label="Cost file" onChange={(e) => setCost(e.target.files?.[0]?.name ?? '')} />{rows.map(([when, q, result, checked], i) => { const ok = checked || fixed
    return <div key={q} className="rec"><details name="rec" open={i === 1} onKeyDown={(e) => { if (e.key === 'Escape') { e.currentTarget.open = false; e.currentTarget.querySelector('summary')!.focus() } }}>
      <summary data-pick="" onKeyDown={arrows}><time>{again.includes(i) ? 'Just now' : when}</time><b>{q}</b><span className={`state ${busy === i ? '' : ok ? 'ok' : 'bad'}`}>{busy === i ? 'Checking…' : ok ? 'Checked' : 'Needs you'}</span><Ico d={I.down} /></summary>
      <dl><dt>File</dt><dd>india_sales.csv</dd><dt>Rows read</dt><dd>3,000</dd><dt>{ok ? 'Result' : 'Problem'}</dt><dd>{ok ? 'Every number is tied to a table cell.' : cost ? `${cost} is chosen. Press Ask again to use it.` : 'This file has no cost column, so profit cannot be worked out.'}</dd>{ok && report === i && <><dt>Report</dt><dd>{result}</dd></>}</dl>
      <div className="acts">{ok ? <button type="button" className="solid" aria-expanded={report === i} onClick={() => setReport(report === i ? null : i)}>{report === i ? 'Close the report' : 'Open the report'} <Ico d={I.go} /></button> : <button type="button" className="solid" onClick={() => file.current!.click()}>Add a cost file <Ico d={I.go} /></button>}<button type="button" onClick={() => ask(i)}>Ask again</button></div></details>
      <button type="button" className="chip quick" aria-label={`Ask again: ${q}`} onClick={() => ask(i)}>Ask again</button></div> })}<p className="sr-only" role="status">{busy === null ? (again.length ? 'Checked again' : '') : 'Checking'}</p></div>
}

/* ---- Cognify ---- */
function OverlapBlocks() {
  const b = [['Online', 205, 87, 'var(--m1)'], ['Store', 106, 36, 'var(--m2)'], ['App', 168, 78, 'var(--m3)']] as const, p = usePick()
  return <div className="overlap"><ul className="keys">{b.map(([n, , pc, c], i) => <li key={n} data-lit={on(p.at === i)}><i style={{ borderColor: c }} />{n} <b>{pc}%</b></li>)}</ul>
    <div role="group" aria-label="Channels" data-picks="">{b.map(([n, t, pc, c], i) => <button key={n} {...p.item(i)} style={v({ height: `${t / 2.05}%`, '--c': c })}><Sr>{n} </Sr><b>{t}</b><Sr>, {pc}% done</Sr><span className="hatch" style={{ height: `${pc}%` }} /></button>)}</div></div>
}
function SegmentRing() {
  const parts = [['Checked', 215, 'var(--m1)', 0], ['Waiting', 143, 'var(--m2)', 215], ['Failed', 68, 'var(--m3)', 358]] as const, total = 426, p = usePick()
  const [as, setAs] = useState<'Counts' | 'Percent'>('Counts')
  const show = (x: number) => (as === 'Percent' ? `${Math.round((x / total) * 100)}%` : String(x))
  const lit = p.at === null ? null : parts[p.at]
  return <div className="ring"><Seg className="seg" label="Show as" options={[['Counts', 'Σ'], ['Percent', '%']]} value={as} onPick={setAs} />
    <div className="ring-plot"><svg viewBox="0 0 120 120" aria-hidden="true">{parts.map(([n, x, c, before], i) => { const len = (x / total) * 100, mid = ((before + x / 2) / total) * 2 * Math.PI - Math.PI / 2
      return <g key={n} {...p.point(i)} onClick={() => p.toggle(i)} style={{ transform: p.kept === i ? `translate(${Math.cos(mid) * 2.8}px, ${Math.sin(mid) * 2.8}px)` : undefined }}><circle cx="60" cy="60" r="52" pathLength="100" fill="none" stroke={c} strokeWidth={p.at === i ? 9 : 7} strokeLinecap="round" strokeDasharray={`${len - 5} ${105 - len}`} strokeDashoffset={-(before / total) * 100 - 2.5} transform="rotate(-90 60 60)" /></g> })}</svg>
      <p><b>{lit ? show(lit[1]) : total}</b>{lit ? lit[0].toLowerCase() : 'answers'}</p></div>
    <div className="ring-rows" role="group" aria-label="Parts" data-picks="">{parts.map(([n, x, c], i) => <button key={n} {...p.item(i)}><span>{n}</span> <b>{as === 'Percent' ? show(x) : `${x} / ${total}`}</b><span><i className="hatch" style={v({ width: `${(x / total) * 100}%`, '--c': c })} /></span></button>)}</div></div>
}
function IconStat() {
  const PERIODS = { Monthly: [426, 12, 'month'], Weekly: [118, 4, 'week'] } as const, files = ['india_sales.csv', 'stores.csv', 'returns_q3.xlsx', 'customers.csv', 'products.json', 'targets_2026.xlsx', 'online_orders.csv', 'app_orders.csv', 'price_list.xlsx', 'holidays.csv']
  const [period, setPeriod] = useState<keyof typeof PERIODS>('Monthly'), [open, setOpen] = useState(false), id = useId()
  const [n, up, unit] = PERIODS[period]
  return <div className="istat" onKeyDown={(e) => { if (e.key === 'Escape') setOpen(false) }}><header><i><Ico d={I.file} /></i><span>Active<br />files</span><button type="button" aria-label="Show the files" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}><span><Ico d={I.go} /><Ico d={I.go} /></span></button></header>
    <p aria-live="polite">{n}<sup className="up">↑ {up}%</sup></p><footer><span>Compared with last {unit}</span><Dropdown label="Period" options={['Monthly', 'Weekly']} value={period} onPick={setPeriod} /></footer>
    <div id={id} hidden={!open}><Scroll kind="lolly" label="Files" className="list"><ul>{files.map((f) => <li key={f}>{f}</li>)}<li>and {n - files.length} more</li></ul></Scroll></div></div>
}

/* ---- Twisty ---- */
function LollipopWeek() {
  const d = [['Sunday', 910], ['Monday', 1840], ['Tuesday', 2567], ['Wednesday', 1720], ['Thursday', 2210], ['Friday', 1460], ['Saturday', 930]] as const, p = usePick()
  const at = p.kept ?? 2  // one day is always picked: letting go returns to the best day
  return <div className="lolly" role="group" aria-label="Days" data-picks="">
    <div className="slide" aria-hidden="true" style={v({ transform: `translateX(${at * 100}%)`, '--h': d[at][1] / 2567 })}><b>{inr.format(d[at][1])}</b><i /></div>
    {d.map(([n, x], i) => <button key={n} {...p.item(i)} aria-pressed={i === at} aria-label={`${n}, ${inr.format(x)}`}>
      <span className="stem" style={v({ '--h': x / 2567 })}><i />{i !== at && <em aria-hidden="true">{inr.format(x)}</em>}</span><span className="day-dot" aria-hidden="true">{n[0]}</span></button>)}</div>
}
function TickTally() {
  const g = [['Asked', 64, 14, 'var(--color-text-secondary)'], ['Checked', 52, 12, 'var(--m1)'], ['Exported', 31, 7, 'var(--m2)']] as const
  const asked = ['Net sales by region', 'Orders by channel', 'Top 5 products', 'Returns by month', 'Sales by weekday', 'Best store in the South', 'Average order value', 'Repeat buyers', 'Discounts by category', 'Late deliveries']
  const p = usePick(), [tick, setTick] = useState<{ g: number; n: number } | null>(null), open = p.kept === null ? null : g[p.kept]
  // Ticks stand 8 px apart (2 px wide, 6 px gap)
  const read = (e: PointerEvent, i: number) => { const r = e.currentTarget.querySelector('.ticks')!.getBoundingClientRect(); setTick({ g: i, n: Math.min(g[i][2], Math.max(1, Math.ceil((e.clientX - r.left + 3) / 8))) }) }
  return <div><div className="tally" role="group" aria-label="Answers" data-picks="">{g.map(([n, x, t, c], i) => { const b = p.item(i), lit = tick?.g === i ? tick.n : null, count = lit === null ? x : Math.round((lit / t) * x)
    return <button key={n} {...b} aria-pressed={undefined} aria-expanded={p.kept === i} style={v({ '--c': c })} onPointerMove={(e) => read(e, i)} onPointerDown={(e) => read(e, i)}
      onPointerLeave={(e) => { b.onPointerLeave(e); if (e.pointerType !== 'touch') setTick(null) }} onBlur={() => { b.onBlur(); setTick(null) }}
      onKeyDown={(e) => { const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (step) { e.preventDefault(); setTick({ g: i, n: Math.min(t, Math.max(1, (lit ?? (step > 0 ? 0 : t + 1)) + step)) }) } else { if (e.key === 'Escape') setTick(null); b.onKeyDown(e) } }}>
      <span>{n}</span> <b>{count}{lit !== null && <small> of {x}</small>}</b><span className="ticks" aria-hidden="true">{Array.from({ length: t }, (_, k) => <i key={k} data-off={on(lit !== null && k >= lit)} />)}</span></button> })}</div>
    {open && <Scroll key={open[0]} kind="ticks" label={open[0]} className="list"><ul>{asked.map((q) => <li key={q}>{q}</li>)}<li>and {open[1] - asked.length} more, {open[0].toLowerCase()}</li></ul></Scroll>}</div>
}
function HalftoneCallout() {
  const [set, setSet] = useState(false), card = useRef<HTMLDivElement>(null)
  // Written straight to the element: a React render per pointer move would trail the pointer
  const gather = (x: number, y: number) => { const s = card.current!; s.dataset.near = ''; s.style.setProperty('--x', `${x}%`); s.style.setProperty('--y', `${y}%`) }
  const rest = () => { const s = card.current!; delete s.dataset.near; s.style.removeProperty('--x'); s.style.removeProperty('--y') }
  const follow = (e: PointerEvent) => { const r = e.currentTarget.getBoundingClientRect(); gather(((e.clientX - r.left) / r.width) * 100, ((e.clientY - r.top) / r.height) * 100) }
  return <div ref={card} className="halftone" onClick={(e) => { if (!(e.target as Element).closest('button')) setSet(!set) }} onPointerMove={follow} onPointerDown={follow} onPointerLeave={(e) => { if (e.pointerType !== 'touch') rest() }}>
    <h3>{set ? 'Watching “exports”' : 'Watch a folder'}</h3><p>{set ? 'New files there will update every pinned answer.' : 'Drop in a new export and every pinned answer updates by itself.'}</p>
    <button type="button" className="grow" data-set={on(set)} onClick={() => setSet(!set)} onKeyDown={(e) => { if (e.key === 'Escape') setSet(false) }} onFocus={(e) => { if (e.currentTarget.matches(':focus-visible')) gather(80, 80) }} onBlur={rest}><i /><span>{set ? 'Stop watching' : 'Set it up'}</span><span aria-hidden="true">{set ? 'Stop watching' : 'Set it up'} <Ico d={I.go} /></span></button></div>
}

/* ---- Sypher ---- */
function RangeMeter() {
  const x = 97.9, p = usePick()
  const zones = [['Poor', 0, 7, 88, 397, ['no date, no region, no price', 'no date, no quantity']], ['Low', 25, 15, 310, 173, ['no region, price is text', 'no date']], ['Fair', 50, 41, 52, 191, ['region is missing', 'date is in the future']], ['Good', 75, 2937, 1, 1, ['passed every check', 'passed every check']]] as const
  const span = (i: number) => `${zones[i][0]}, ${zones[i][1]} to ${zones[i][1] + 25}%`, open = p.kept === null ? null : zones[p.kept], shown = open ? Math.min(10, open[2]) : 0
  return <div className="meter4"><span>Rows that passed every check</span><b>{x}%</b><div role="group" aria-label="Zones" data-picks=""><i style={{ left: `${x}%` }} />{zones.map(([n, , rows], i) => <button key={n} {...p.item(i)} aria-label={`${span(i)}, ${num(rows)} rows`}><em /></button>)}</div>
    <footer><span>Poor</span><b>{p.at !== null && span(p.at)}</b><span>Good</span></footer>
    {open && <Scroll key={open[0]} kind="cells" label={`${open[0]} rows`} className="list"><ul>{Array.from({ length: shown }, (_, i) => <li key={i}>Row {num(open[3] + i * open[4])}: {open[5][i % 2]}</li>)}<li>{open[2] > shown ? `and ${num(open[2] - shown)} more` : 'That is all of them'}</li></ul></Scroll>}</div>
}
function SparkEnd() {
  const id = useId(), d = [22, 25, 21, 34, 30, 37, 35, 44, 38, 47, 43, 49, 46, 54, 50, 57, 55, 62, 60, 66], last = d.length - 1, line = d.map((n, i) => `${i ? 'L' : 'M'}${(i / last) * 290} ${80 - n}`).join('')
  const [at, setAt] = useState(last), timer = useRef(0)
  useEffect(() => () => clearTimeout(timer.current), [])
  const value = num(Math.round((1352 * d[at]) / 66)), day = `${at + 1} Dec`, go = (i: number) => setAt(Math.min(last, Math.max(0, i)))
  const read = (e: PointerEvent) => { clearTimeout(timer.current); const r = e.currentTarget.getBoundingClientRect(); go(Math.round(((e.clientX - r.left) / r.width) * (300 / 290) * last)) }
  // A finger lifts at once, so its reading stays long enough to be read
  const leave = (e: PointerEvent) => { clearTimeout(timer.current); if (e.pointerType === 'touch') timer.current = window.setTimeout(() => setAt(last), 1500); else setAt(last) }
  const key = (e: KeyboardEvent) => { const to = { ArrowRight: at + 1, ArrowUp: at + 1, ArrowLeft: at - 1, ArrowDown: at - 1, Home: 0, End: last, Escape: last }[e.key]; if (to !== undefined) { e.preventDefault(); go(to) } }
  return <div className="spark"><span>{at === last ? 'Orders this month' : `Orders on ${day}`}</span><p><b>{value}</b> {at === last && <span className="up">↑ 3.5%</span>}</p>
    <div role="slider" tabIndex={0} aria-label="Day" aria-valuemin={1} aria-valuemax={last + 1} aria-valuenow={at + 1} aria-valuetext={`${day}, ${value} orders`} onPointerMove={read} onPointerDown={read} onPointerLeave={leave} onKeyDown={key} onBlur={() => setAt(last)}>
      <svg viewBox="0 0 300 88" aria-hidden="true"><defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop stopColor="var(--m1)" stopOpacity="0.3" /><stop offset="1" stopColor="var(--m1)" stopOpacity="0" /></linearGradient></defs>
        <path d="M0 14H290M0 80H290" stroke="var(--color-border-emphasized)" strokeDasharray="4 4" /><path d={`${line}V80H0z`} fill={`url(#${id})`} /><path d={line} fill="none" stroke="var(--m1)" strokeWidth="2.5" strokeLinejoin="round" />
        <g className="end" style={{ transform: `translateX(${(at / last) * 290}px)` }}><path d="M0 14V88" stroke="var(--color-text-primary)" strokeDasharray="3 3" /><circle r="5" fill="var(--m1)" stroke="var(--color-background-surface)" strokeWidth="2" style={{ transform: `translateY(${80 - d[at]}px)` }} /></g></svg></div></div>
}
function RouteMap() {
  // from: every stop passed on the way here, itself included
  const stops = [
    { x: 60, y: 120, name: 'sales.csv', from: [0], did: 'Uploaded, kept unchanged', when: '2:05 pm', rows: '3,000' }, { x: 60, y: 186, name: 'stores.csv', from: [1], did: 'Uploaded, kept unchanged', when: '2:06 pm', rows: '42' },
    { x: 190, y: 120, name: 'Cleaned', from: [0, 2], did: 'Removed 12 repeated rows', when: '2:08 pm', rows: '2,988' }, { x: 330, y: 120, name: 'Joined', from: [0, 1, 2, 3], did: 'Matched on store code', when: '2:10 pm', rows: '2,988' },
    { x: 480, y: 50, name: 'Answer', from: [0, 1, 2, 3, 4], did: 'Net sales by region', when: '2:12 pm', rows: '4' }, { x: 620, y: 50, name: 'Report', from: [0, 1, 2, 3, 4, 5], did: 'Saved as a PDF', when: '2:13 pm', rows: '4' },
    { x: 620, y: 120, name: 'Not used yet', from: [0, 1, 2, 3, 6], did: 'No second answer uses the joined table', when: 'Not yet', rows: '2,988' }]
  const ways = [['faint', 3, 'M60 186H260Q300 186 300 153Q300 120 330 120'], ['faint', 6, 'M330 120H620'], ['main', 2, 'M60 120H190'], ['main', 3, 'M190 120H330'], ['main', 4, 'M330 120H360Q410 120 410 85Q410 50 450 50H480'], ['main', 5, 'M480 50H620']] as const
  const p = usePick(), path = p.at === null ? null : stops[p.at].from, open = p.kept === null ? null : stops[p.kept]
  const look = (i: number) => (path ? { 'data-path': path.includes(i) ? 'on' : 'off' } : {})
  return <div><Scroll kind="route" axis="x" className="route"><div className="map" role="group" aria-label="Steps" data-picks=""><svg viewBox="0 0 700 226" role="img" aria-label="sales.csv is cleaned, joined with stores.csv, answered, then reported">
    {ways.map(([c, to, way]) => <path key={way} className={c} d={way} {...look(to)} />)}
    {stops.map(({ x, y, name }, i) => <g key={name} {...look(i)} data-kept={on(p.kept === i)} data-lit={on(p.over === i)}><g className="stop" style={{ transformOrigin: `${x}px ${y}px` }}>{i === 3 ? <rect x={x - 12} y={y - 12} width="24" height="24" rx="5" transform={`rotate(45 ${x} ${y})`} /> : i === 1 || i === 6 ? <circle className="small" cx={x} cy={y} r="6" /> : <circle cx={x} cy={y} r={i === 4 ? 11 : 8} data-on={on(i === 4)} />}</g><text x={x} y={i === 1 || i === 6 ? y + 26 : y - 26}>{name}</text></g>)}</svg>
    {stops.map(({ x, y, name }, i) => <button key={name} {...p.item(i)} aria-label={name} style={{ left: `${x / 7}%`, top: `${y / 2.26}%` }} />)}</div></Scroll>
    {open && <dl className="card"><dt>{open.name}</dt><dd>{open.did}</dd><dt>When</dt><dd>{open.when}</dd><dt>Rows</dt><dd>{open.rows}</dd></dl>}</div>
}

/* ---- GeoSales ---- */
function TickGauge() {
  const p = usePick()
  return <div className="gauges" role="group" aria-label="Regions" data-picks="">{([['North', 64, 8.3], ['West', 32, 2.1], ['East', 12, 1.2]] as const).map(([n, pc, a], k) => { const [big, small] = p.kept === k ? [`₹${a}L`, `${pc}%`] : [`${pc}%`, `₹${a}L`]
    return <button key={n} {...p.item(k)}><svg viewBox="0 0 120 68" aria-hidden="true">
      {Array.from({ length: 41 }, (_, i) => <line key={i} x1="8" x2="20" y1="62" y2="62" transform={`rotate(${i * 4.5} 60 62)`} strokeWidth="2" data-on={on(i * 2.5 <= pc)} style={v({ '--i': i, '--c': ['var(--m1)', 'var(--m2)', 'var(--color-warning)'][k] })} />)}
      <path d="M24 62l7-4v8z" fill="var(--color-text-primary)" style={{ transform: `rotate(${pc * 1.8}deg)` }} /><text x="60" y="60">{big}</text></svg><span><span>{n}</span> <b>{small}</b><Sr>, {big}</Sr></span></button> })}</div>
}
function BatteryColumns() {
  const cols = [['East', 5], ['West', 9], ['Central', 13], ['South', 4], ['North', 8]] as const, p = usePick(), base = p.kept === null ? null : cols[p.kept][1]
  const diff = (f: number) => (base === null ? `${f} of 16` : f === base ? 'same' : `${f > base ? '+' : '−'}${Math.abs(f - base)}`)
  return <div className="battery" role="group" aria-label="Regions" data-picks=""><i className="level" data-on={on(p.at !== null)} style={{ transform: `translateY(${190 * (1 - (p.at === null ? 0 : cols[p.at][1]) / 16)}px)` }} />
    {cols.map(([n, f], k) => { const says = p.kept === k ? 'baseline' : diff(f); return <button key={n} {...p.item(k)}><span className="cells">{Array.from({ length: 16 }, (_, i) => <i key={i} data-on={on(16 - i <= f)} style={v({ '--h': (16 - i) / 16 })} />)}</span><span>{n}</span> <small>{says}</small>{base !== null && <Sr>, {f} of 16</Sr>}</button> })}</div>
}
export function BlobReveal({ compact }: { compact?: boolean }) {
  const mode = useMode(), next = mode === 'dark' ? 'light' : 'dark'
  function flip(e: MouseEvent) {
    const r = e.currentTarget.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2
    if (!document.startViewTransition || reducedMotion()) return setMode(next)
    const far = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y))
    document.startViewTransition(() => flushSync(() => setMode(next))).ready.then(() => document.documentElement.animate(
      { clipPath: [`ellipse(0px 0px at ${x}px ${y}px)`, `ellipse(${far * 0.5}px ${far * 0.35}px at ${x - 40}px ${y + 30}px)`, `ellipse(${far * 1.2}px ${far * 1.2}px at ${x}px ${y}px)`] },
      { duration: 700, easing: 'ease-in-out', pseudoElement: '::view-transition-new(root)' }))
  }
  // color-scheme on the icon's box turns every colour inside it to the next theme
  const btn = <button type="button" className="blob-btn" onClick={flip}><span className="peek" style={{ colorScheme: next }}><Ico d={mode === 'dark' ? I.sun : I.moon} /></span>{next === 'dark' ? 'Go dark' : 'Go light'}</button>
  return compact ? btn : <div className="blob"><p>Press it. The new theme spreads out from the button.</p>{btn}</div>
}

/* ---- Skymetrics ---- */
function PromptComposer() {
  const cards = [['Best sellers', 'Which products sold most last month?'], ['What changed', 'Why did sales drop in August?'], ['Customers', 'How many customers bought again?']] as const
  const [q, setQ] = useState(''), [busy, setBusy] = useState(false), [sent, setSent] = useState(''), p = usePick(), box = useRef<HTMLTextAreaElement>(null), timer = useRef(0)
  useEffect(() => () => clearTimeout(timer.current), [])
  const fill = (x: string) => { if (busy) return; const next = q === x ? '' : x; flushSync(() => setQ(next)); box.current!.focus(); box.current!.setSelectionRange(next.length, next.length) }
  const send = (e?: FormEvent) => { e?.preventDefault(); if (busy || !q.trim()) return; setBusy(true); setSent(''); timer.current = window.setTimeout(() => { setBusy(false); setSent(q.trim()); setQ('') }, 1200) }
  const key = (e: KeyboardEvent) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send() } else if (e.key === 'Escape' && !busy && cards.some(([, x]) => x === q)) setQ('') }
  return <div className="prompt"><div role="group" aria-label="Ready questions" data-picks="">{cards.map(([t, x], i) => <button key={t} {...p.item(i)} aria-pressed={q === x} onClick={() => fill(x)}><b>{t}</b>{x}</button>)}</div>
    <form onSubmit={send} aria-busy={busy}><textarea ref={box} rows={2} aria-label="Your question" placeholder={p.over === null ? 'How can I help you?' : cards[p.over][1]} value={q} readOnly={busy} onChange={(e) => setQ(e.target.value)} onKeyDown={key} /><footer><span><Ico d={I.file} /> india_sales.csv</span><button type="submit" aria-label={busy ? 'Working' : 'Ask'} disabled={!q.trim()}>{busy ? <i /> : <Ico d={I.up} />}</button></footer></form>
    <p role="status">{busy ? 'Working on it…' : sent ? `Asked: “${sent}”` : 'Enter sends. Shift+Enter adds a line.'}</p></div>
}
function StepFunnel() {
  const s = [['Visited', 1500], ['Added', 800], ['Checked out', 200], ['Paid', 150]] as const, p = usePick()
  // Picks alternate: even = a stage (kept: the new 100%), odd = the gap after it
  const base = p.kept !== null && p.kept % 2 === 0 ? p.kept / 2 : 0
  const pct = (k: number) => Math.round((s[k][1] / s[base][1]) * 100), tall = (k: number) => Math.min(100, pct(k)), last = s.length - 1
  return <div className="funnel" role="group" aria-label="Stages" data-picks="">{s.flatMap(([n, x], k) => { const left = k < last ? x - s[k + 1][1] : 0
    return [<button key={n} {...p.item(k * 2)} data-past={on(k < base)} style={{ flexGrow: k < last ? 7 : 10 }}><span className="bars" aria-hidden="true">{Array.from({ length: k < last ? 7 : 10 }, (_, i) => <i key={i} data-on={on(!i)} style={{ height: `${tall(k)}%` }}>{!i && <b>{pct(k)}%</b>}</i>)}</span><span>{n}</span> <strong>{num(x)}</strong><Sr>, {pct(k)}%</Sr></button>,
      k < last && <button key={`${n} gap`} {...p.item(k * 2 + 1)} className="gap"><em>{num(left)} left</em><Sr> between {n} and {s[k + 1][0]}</Sr><span className="bars">{[1, 2, 3].map((i) => <i key={i} style={{ height: `${tall(k) + ((tall(k + 1) - tall(k)) * i) / 3}%` }} />)}</span></button>] })}</div>
}
function ChatSheet() {
  const rows = [['Product', 'Category', 'Sold', 'Returned'], ['Steel bottle', 'Home', 1204, 85], ['Cotton kurta', 'Fashion', 996, 120], ['Desk lamp', 'Home', 812, 73], ['Puzzle set', 'Toys', 640, 41]] as const
  const [open, setOpen] = useState(true), [flash, setFlash] = useState<{ cells: readonly number[]; n: number }>({ cells: [], n: 0 })
  const drop = () => setFlash((f) => ({ ...f, cells: [] })), p = usePick(drop), toggle = useRef<HTMLButtonElement>(null), sheet = useRef<HTMLDivElement>(null)
  const cite = (...cells: number[]) => { flushSync(() => { p.clear(); setOpen(true); setFlash((f) => ({ cells, n: f.n + 1 })) }); sheet.current!.querySelector('[data-from]')!.scrollIntoView({ block: 'nearest', inline: 'nearest' }) }
  const r = p.at === null ? null : Math.floor(p.at / 4), c = p.at === null ? null : p.at % 4
  const key = (e: KeyboardEvent<HTMLTableCellElement>, i: number) => {
    const to = { ArrowRight: i % 4 < 3 ? i + 1 : i, ArrowLeft: i % 4 ? i - 1 : i, ArrowDown: i + 4, ArrowUp: i - 4 }[e.key]
    if (to !== undefined) { e.preventDefault(); sheet.current!.querySelectorAll<HTMLElement>('[data-pick]')[to]?.focus() } else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); drop(); p.toggle(i) } else if (e.key === 'Escape') p.clear()
  }
  return <div className="split" data-open={on(open)} onKeyDown={(e) => { if (e.key === 'Escape') drop() }}><div className="talk"><p className="me">Show the top products as a sheet</p><p>Here are your <button type="button" className="cite" aria-label="4, show its cells" onClick={() => cite(4, 8, 12, 16)}>4</button> best sellers. Steel bottle leads with <button type="button" className="cite" aria-label="1,204, show its cell" onClick={() => cite(6)}>1,204</button> sold.</p><button ref={toggle} type="button" className="open" aria-expanded={open} onClick={() => setOpen(!open)}><Ico d={I.file} /> Top products</button></div>
    {open && <div className="sheet" ref={sheet}><header><b>Top products</b><button type="button" aria-label="Close sheet" onClick={() => { setOpen(false); toggle.current!.focus() }}>✕</button></header><Scroll kind="hatch" axis="x"><table role="grid" aria-label="Top products"><thead><tr><td />{['A', 'B', 'C', 'D'].map((h, i) => <th key={h} scope="col" data-lit={on(c === i)}>{h}</th>)}</tr></thead><tbody>
      {rows.map((row, y) => <tr key={row[0]}><th scope="row" data-lit={on(r === y)}>{y + 1}</th>{row.map((cell, x) => { const i = y * 4 + x, from = flash.cells.includes(i)
        return <td key={from ? `${x}-${flash.n}` : x} {...p.nav(i)} role="gridcell" data-from={on(from)} aria-selected={p.kept === i} className={x > 1 ? 'n' : undefined} onClick={() => { drop(); p.toggle(i) }} onKeyDown={(e) => key(e, i)}>{typeof cell === 'number' ? num(cell) : y ? cell : <b>{cell}</b>}</td> })}</tr>)}</tbody></table></Scroll></div>}</div>
}

type Item = [name: string, use: string, C: ComponentType, wide?: boolean]
export const GROUPS: [string, Item[]][] = [
  ['Codename (image 1)', [['Share pills', 'Who makes up the total', SharePills, true], ['Icon capsules', 'Compare a few named groups', IconCapsules], ['Side-panel bars', 'A summary beside its months', SidePanelBars, true]]],
  ['Marketing intelligence (image 2)', [['Trend scrubber', 'Drag to read any day', TrendScrubber, true], ['Folder tabs', 'Switch tables in one place', FolderTabs], ['Expandable record', 'A row that opens its details', ExpandableRecord, true]]],
  ['Cognify (image 3)', [['Overlapping blocks', 'Size and progress together', OverlapBlocks], ['Segment ring', 'Parts of a whole, count or %', SegmentRing], ['Icon stat', 'One number, one action', IconStat]]],
  ['Twisty (image 4)', [['Lollipop week', 'Pick a day, see its value', LollipopWeek], ['Tick tally', 'Counts you can feel', TickTally], ['Halftone callout', 'Point to one next step', HalftoneCallout]]],
  ['Sypher (video 1)', [['Range meter', 'Where a score sits', RangeMeter], ['Sparkline with end mark', 'A number and how it got there', SparkEnd], ['Route map', 'Where an answer came from', RouteMap, true]]],
  ['GeoSales (video 2)', [['Tick gauge', 'Progress to a target', TickGauge, true], ['Battery columns', 'Fill levels side by side', BatteryColumns], ['Blob theme reveal', 'Light and dark, with a splash', BlobReveal]]],
  ['Skymetrics (video 3)', [['Prompt composer', 'Start from a ready question', PromptComposer, true], ['Step-down funnel', 'Where people drop off', StepFunnel], ['Chat and sheet', 'Talk on the left, table on the right', ChatSheet, true]]],
]
