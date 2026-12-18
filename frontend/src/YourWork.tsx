import { useEffect, useId, useRef, useState, type PointerEvent } from 'react'
import { api, type Work, type WorkItem } from './api'
import { Busy } from './Busy'
import { Count } from './motion'
import { Tile } from './Overview'
import { Scroll } from './Scroll'
import { Dropdown, Icon, SegmentRing, Sr, arrows, num, on, usePick, vars } from './viz'

const STATE = { checked: ['Checked', 'ok'], waiting: ['Waiting for you', 'bad'], failed: ['Needs you', 'bad'] } as const
const when = (at: string) => new Date(at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })

/** 6. What you asked last. A row opens its details; "Ask again" puts the question back in the chat box. */
function Records({ items, onAsk }: { items: WorkItem[]; onAsk: (datasetId: string, question: string) => void }) {
  return <div className="records" data-picks="">{items.map((r, i) => { const [state, tone] = STATE[r.state], again = r.ask && r.dataset_id ? () => onAsk(r.dataset_id!, r.ask!) : null
    return <div key={r.id} className="rec"><details name="rec" open={i === 0} onKeyDown={(e) => { if (e.key === 'Escape') { e.currentTarget.open = false; e.currentTarget.querySelector('summary')!.focus() } }}>
      <summary data-pick="" onKeyDown={arrows}><time dateTime={r.at}>{when(r.at)}</time><b>{r.question}</b><span className={`state ${tone}`}>{state}</span><Icon name="down" /></summary>
      <dl>{r.filename && <><dt>File</dt><dd>{r.filename}</dd></>}{r.rows !== null && <><dt>Rows now</dt><dd><Count>{num(r.rows)}</Count></dd></>}
        {r.sentence && <><dt>Result</dt><dd>{r.sentence}</dd></>}{r.state === 'failed' && <><dt>Problem</dt><dd>{r.problem ?? 'A check did not pass.'}</dd></>}{r.state === 'waiting' && <><dt>Next</dt><dd>The plan was never approved, so nothing was calculated.</dd></>}</dl>
      {(r.report_url || again) && <div className="acts">{r.report_url && <a className="solid" href={r.report_url} target="_blank" rel="noreferrer">Open the report <Icon name="go" /></a>}{again && <button type="button" onClick={again}>Ask again</button>}</div>}</details>
      {again && <button type="button" className="chip quick" aria-label={`Ask again: ${r.question}`} onClick={again}>Ask again</button>}</div> })}</div>
}

/** 9. Files you asked about, this month or this week. The arrow lists them. */
function IconStat({ files }: { files: Work['files'] }) {
  const [period, setPeriod] = useState<keyof Work['files']>('Monthly'), [open, setOpen] = useState(false), id = useId(), f = files[period]
  return <div className="istat" onKeyDown={(e) => { if (e.key === 'Escape') setOpen(false) }}><header><i><Icon name="file" /></i><span>Files you<br />asked about</span><button type="button" aria-label="Show the files" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}><span><Icon name="go" /><Icon name="go" /></span></button></header>
    <p><Count>{num(f.count)}</Count>{f.delta !== 0 && <sup className={f.delta > 0 ? 'up' : undefined}>{f.delta > 0 ? '↑' : '↓'} <Count>{num(Math.abs(f.delta))}</Count></sup>}</p><footer><span>Last {f.days} days, against the {f.days} before</span><Dropdown label="Period" options={['Monthly', 'Weekly'] as const} value={period} onPick={setPeriod} /></footer>
    <div id={id} hidden={!open}>{open && <Scroll key={period} kind="lolly" label="Files" className="pick-list"><ul>{f.items.map((n, i) => <li key={i}>{n}</li>)}<li>{f.more ? `and ${num(f.more)} more` : f.count ? 'That is all of them' : 'None in this time'}</li></ul></Scroll>}</div></div>
}

/** 11. Asked, checked, exported. The ticks read a running count the engine sent; pressing a group lists it. */
function TickTally({ tally }: { tally: Work['tally'] }) {
  const colors = ['var(--color-text-secondary)', 'var(--m1)', 'var(--m2)'], p = usePick(), [tick, setTick] = useState<{ g: number; n: number } | null>(null), open = p.kept === null ? null : tally[p.kept]
  const set = (g: number, n: number) => { const t = tally[g].ticks.length; setTick(t ? { g, n: Math.min(t, Math.max(1, n)) } : null) }
  // Ticks stand 8 px apart (2 px wide, 6 px gap)
  const read = (e: PointerEvent, i: number) => { const r = e.currentTarget.querySelector('.ticks')!.getBoundingClientRect(); set(i, Math.ceil((e.clientX - r.left + 3) / 8)) }
  return <div><div className="tally" role="group" aria-label="Questions" data-picks="">{tally.map((g, i) => { const b = p.item(i), lit = tick?.g === i ? tick.n : null
    return <button key={g.name} {...b} aria-pressed={undefined} aria-expanded={p.kept === i} style={vars({ '--c': colors[i] })} onPointerMove={(e) => read(e, i)} onPointerDown={(e) => read(e, i)}
      onPointerLeave={(e) => { b.onPointerLeave(e); if (e.pointerType !== 'touch') setTick(null) }} onBlur={() => { b.onBlur(); setTick(null) }}
      onKeyDown={(e) => { const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (step) { e.preventDefault(); set(i, (lit ?? (step > 0 ? 0 : g.ticks.length + 1)) + step) } else { if (e.key === 'Escape') setTick(null); b.onKeyDown(e) } }}>
      <span>{g.name}</span> <b>{lit === null ? <Count>{num(g.count)}</Count> : num(g.ticks[lit - 1])}{lit !== null && <small> of {num(g.count)}</small>}</b><span className="ticks" aria-hidden="true">{g.ticks.map((_, k) => <i key={k} data-off={on(lit !== null && k >= lit)} />)}</span></button> })}</div>
    {open && <Scroll key={open.name} kind="ticks" label={open.name} className="pick-list"><ul>{open.items.map((q, i) => <li key={i}>{q}</li>)}<li>{open.more ? <>and {num(open.more)} more<Sr>, {open.name.toLowerCase()}</Sr></> : open.count ? 'That is all of them' : 'None yet'}</li></ul></Scroll>}</div>
}

/** 12. One next step: let a folder feed this file. The whole card is one button; the form itself lives on Files. */
function HalftoneCallout({ datasetId, filename, onWatch }: { datasetId: string; filename: string; onWatch: () => void }) {
  const card = useRef<HTMLDivElement>(null), [path, setPath] = useState<string | null>(null)
  useEffect(() => { let live = true; api.watch(datasetId).then((w) => live && setPath(w?.path ?? null)).catch(() => {}); return () => { live = false } }, [datasetId])
  // Written straight to the element: a React render per pointer move would trail the pointer
  const gather = (x: number, y: number) => { const s = card.current!; s.dataset.near = ''; s.style.setProperty('--x', `${x}%`); s.style.setProperty('--y', `${y}%`) }
  const rest = () => { const s = card.current!; delete s.dataset.near; s.style.removeProperty('--x'); s.style.removeProperty('--y') }
  const follow = (e: PointerEvent) => { const r = e.currentTarget.getBoundingClientRect(); gather(((e.clientX - r.left) / r.width) * 100, ((e.clientY - r.top) / r.height) * 100) }
  const label = path ? 'See the watch' : 'Set it up'
  return <div ref={card} className="halftone" onClick={onWatch} onPointerMove={follow} onPointerDown={follow} onPointerLeave={(e) => { if (e.pointerType !== 'touch') rest() }}>
    <h3>{path ? 'Watching for new data' : 'Watch a folder'}</h3><p>{path ? `${filename} follows ${path}` : `Drop in a new export and every pinned answer on ${filename} updates by itself.`}</p>
    <button type="button" className="grow" onClick={(e) => { e.stopPropagation(); onWatch() }} onFocus={(e) => { if (e.currentTarget.matches(':focus-visible')) gather(80, 80) }} onBlur={rest}><i /><span>{label}</span><span aria-hidden="true">{label} <Icon name="go" /></span></button></div>
}

export function YourWork({ file, onAsk, onWatch }: { file: { id: string; filename: string }; onAsk: (datasetId: string, question: string) => void; onWatch: () => void }) {
  const [work, setWork] = useState<Work | null>(null), [error, setError] = useState<string | null>(null)
  useEffect(() => { let live = true; api.work().then((w) => live && setWork(w)).catch((e) => live && setError((e as Error).message)); return () => { live = false } }, [])
  return (
    <section className="glance stack" aria-labelledby="work-h">
      <h2 id="work-h">Your questions</h2>
      {error ? <p className="muted">{error}</p> : !work ? <p className="working"><Busy activity="calc" /></p> : <div className="viz glance-grid">
        {work.total > 0 && <>
          <Tile title="Asked last" wide><Records items={work.recent} onAsk={onAsk} /></Tile>
          <Tile title="How they ended"><SegmentRing label="Questions by state" rest={{ name: 'questions', text: num(work.total) }}
            parts={work.states.map((x) => ({ name: x.name, text: num(x.count), share: x.share, color: x.name === 'Failed' ? 'var(--color-warning)' : undefined }))} /></Tile>
          <Tile title="From question to export"><TickTally tally={work.tally} /></Tile>
        </>}
        <Tile title="In use"><IconStat files={work.files} /></Tile>
        <HalftoneCallout datasetId={file.id} filename={file.filename} onWatch={onWatch} />
      </div>}
    </section>
  )
}
