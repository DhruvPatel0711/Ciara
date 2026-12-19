import { Button } from '@astryxdesign/core/Button'
import { IconButton } from '@astryxdesign/core/IconButton'
import { Collapsible } from '@astryxdesign/core/Collapsible'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Table, TableBody, TableCell as Td, TableHeader, TableHeaderCell as Th, TableRow as Tr } from '@astryxdesign/core/Table'
import { Selector } from '@astryxdesign/core/Selector'
import { useEffect, useRef, useState } from 'react'
import { api, type Dashboard as Board, type DatasetSummary, type Tile } from './api'
import { Busy } from './Busy'
import type { AskChat } from './Overview'
import { RunProgress } from './RunProgress'
import { Count, CountUp } from './motion'
import { Scroll } from './Scroll'
import { SegmentRing } from './viz'
import { Figure } from './Figure'
import { Chart, toModel } from './Chart'

const POLL_MS = 3000  // shortcut: polls for a new refresh run; a dashboard-wide event stream could replace it

const num = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })
const show = (x: number | null) => (x === null ? '—' : num.format(x))
const signed = (x: number | null) => (x === null ? '—' : (x > 0 ? '+' : '') + num.format(x))

const changedIn = (t: Tile) => t.last?.changes?.filter((c) => c.changed).length ?? 0
/** One word for a tile's last run, shown as a chip and counted in the stat row. */
export function tileState(t: Tile): 'changed' | 'steady' | 'first' | 'attention' | 'none' {
  if (!t.last) return 'none'
  if (t.last.status !== 'complete') return 'attention'
  return !t.last.changes ? 'first' : changedIn(t) ? 'changed' : 'steady'
}
const CHIP = { changed: 'Changed', steady: 'No change', first: 'First run', attention: 'Needs you', none: 'Not run' }

function Stat({ label, value }: { label: string; value: number }) {
  return <div className="stat"><span className="stat-value"><CountUp value={value} format={num.format} /></span><span className="stat-label">{label}</span></div>
}

/** Totals and sums add up across groups; an average or a distinct count does not, so it gets no share strip. */
const addsUp = (metric?: string) => metric === 'net_sales' || !!metric?.startsWith('sum_')

/** A bar result as the engine's own cells: the highest row large, then every row ranked. "Other" and empty cells (`aside`) come last and never lead. Widths are drawn, never stated as numbers. */
function rankedParts(tile: Tile) {
  const last = tile.last!, metric = last.chart?.spec.encoding?.y?.column
  const model = toModel(last.chart?.figure.data ?? [])
  if (model?.kind !== 'bar' || !model.rows.length) return null
  const aside = (x: string) => Number(!!last.aside?.includes(x))
  const rows = [...model.rows].sort((a, b) => aside(a.x) - aside(b.x) || b.y - a.y), top = rows[0], max = Math.max(...rows.map((r) => r.y))
  const drawable = rows.every((r) => r.y >= 0) && max > 0
  const change = (x: string) => last.changes?.find((c) => c.changed && c.key === `${x} · ${metric}`)
  const chip = (x: string) => { const c = change(x); return c && <span className="tile-chip changed"><Count>{signed(c.delta)}</Count></span> }
  // the engine sends shares only for a metric that adds up; more than 6 slices cannot be told apart, so those stay a ranked list
  const ring = rows.length >= 2 && rows.length <= 6 && rows.every((r) => last.shares?.[r.x] !== undefined)
  return {
    lead: <p className="lead"><b><Count>{top.label ?? show(top.y)}</Count></b> <span className="muted">{top.x}, the highest</span> {chip(top.x)}</p>,
    share: !ring && drawable && addsUp(metric) && <div className="share" aria-hidden="true">
      {rows.map((r, i) => <i key={r.x} style={{ flexGrow: r.y, flexBasis: 0, opacity: Math.max(0.25, 1 - i * 0.2) }} />)}</div>,
    list: ring ? <div className="viz"><SegmentRing label={`${tile.title}, share of the total`} start="Percent"
      rest={{ name: top.x, text: top.label ?? show(top.y), share: last.shares![top.x] }}
      parts={rows.map((r) => ({ name: r.x, text: r.label ?? show(r.y), share: last.shares![r.x], note: chip(r.x) }))} /></div> : <ol className="ranked plain" aria-label={`${tile.title}, ranked`}>
      {rows.map((r) => (
        <li key={r.x}><span>{r.x}</span><span className="n">{chip(r.x)}<Count>{r.label ?? show(r.y)}</Count></span>
          {drawable && <span className="meter" aria-hidden="true"><i style={{ width: `${(r.y / max) * 100}%` }} /></span>}</li>
      ))}
    </ol>,
  }
}

const PIN = 'M9 4h6l-1 6 4 3v2H6v-2l4-3zM12 15v6'
function TileView({ tile, onRemove, onAsk }: { tile: Tile; onRemove: () => void; onAsk?: AskChat }) {
  const last = tile.last
  const rows = last?.changes ?? Object.entries(last?.values ?? {}).map(([key, v]) => ({ key, old: null, new: v, delta: null, changed: false }))
  const changed = changedIn(tile)
  const state = tileState(tile)
  const ranked = last?.status === 'complete' ? rankedParts(tile) : null
  const table = last?.status === 'complete' && (
        <Scroll axis="x" label={`${tile.title}, every value`}><Table density="compact">
          <caption>{last.changes ? 'Changed since last run' : 'Values'}</caption>
          <TableHeader><Tr><Th>Value</Th>{last.changes && <Th className="n">Before{last.period_moved?.from ? ` (${last.period_moved.from})` : ''}</Th>}<Th className="n">Now{last.period_moved?.to ? ` (${last.period_moved.to})` : ''}</Th>{last.changes && <Th className="n">Change</Th>}</Tr></TableHeader>
          <TableBody>
            {rows.map((c) => (
              <Tr key={c.key} className={c.changed ? 'changed' : undefined}>
                <Td>{c.key}</Td>{last.changes && <Td className="n"><Count>{show(c.old)}</Count></Td>}<Td className="n">{c.new === null ? '—' : <CountUp value={c.new} format={num.format} />}</Td>
                {last.changes && <Td className="n"><Count>{signed(c.delta)}</Count></Td>}
              </Tr>
            ))}
          </TableBody>
        </Table></Scroll>
  )
  return (
    <article className="tile" aria-labelledby={`tile-${tile.id}`}>
      <div className="tile-head">
        <h3 id={`tile-${tile.id}`}>{tile.title} <small className="muted">{tile.kind} · {tile.runs} run{tile.runs === 1 ? '' : 's'}</small></h3>
        <span className="tile-tools"><span className={`tile-chip ${state}`}>{CHIP[state]}</span>
          <IconButton size="sm" variant="ghost" label={`Unpin ${tile.title}`} tooltip="Unpin" onClick={onRemove}
            icon={<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={PIN} /><path d="M4 4l16 16" /></svg>} /></span>
      </div>
      {tile.filename && <p className="follows">Follows <b>{tile.filename}</b></p>}
      {last && (
        <p className="muted">
          {last.status === 'paused' ? 'New data' : 'Last run'} {new Date(last.at).toLocaleString('en-IN')}
          {last.status === 'paused' ? ' · waiting for you' : last.changes ? ` · ${changed ? `${changed} value${changed === 1 ? '' : 's'} changed since the run before` : 'no change since the run before'}` : last.status === 'complete' ? ' · first run' : ''}
          {last.data_ends && ` · data to ${new Date(last.data_ends).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}`}
          {last.period && ` · period ${last.period}`}
        </p>
      )}
      {last?.period_moved && <p role="status">Period moved: {last.period_moved.from ?? 'whole file'} → {last.period_moved.to ?? 'whole file'}. Before and Now cover different periods.</p>}
      {last?.status === 'failed' && <p className="error" role="alert">This tile could not re-run: {last.error?.code}: {last.error?.message}</p>}
      {last?.status === 'paused' && <p className="warning" role="alert">Paused after new data: {last.error?.message} Press Refresh to run it anyway.</p>}
      {ranked?.lead}
      {ranked?.share}
      {last?.status === 'complete' && <div className="tile-body">
        {last.chart && <Chart data={last.chart.figure.data} layout={last.chart.figure.layout} alt={last.chart.spec.alt_text} />}
        {ranked?.list ?? table}
      </div>}
      {ranked && table && <Collapsible className="stats-detail" trigger="Every value, before and now" defaultIsOpen={false}>{table}</Collapsible>}
      <div className="row">
        {/* a tool's tile has settings instead of words, so it opens its file's chat with an empty box */}
        {onAsk && tile.filename && <Button size="sm" label={tile.ask ? 'Ask in Chat' : 'Open its file in Chat'} onClick={() => onAsk(tile.dataset_id, tile.ask ?? '')} />}
      </div>
    </article>
  )
}

const ALL = 'all'
/** Pinned analyses, of every file or of the one picked. Refresh re-runs every tile with its approved plan; the engine computes each change. */
export function Dashboard({ onRefreshed, onAsk, files = [], only, onOnly }: { onRefreshed?: () => void; onAsk?: AskChat; files?: DatasetSummary[]; only?: DatasetSummary; onOnly?: (id: string | null) => void }) {
  const [board, setBoard] = useState<Board | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function act(fn: () => Promise<void>) {
    setError(null)
    try { await fn() } catch (e) { setError((e as Error).message) }
  }

  const [unpinned, setUnpinned] = useState<Tile | null>(null)  // the last one taken off, for Undo
  const [live, setLive] = useState<string | null>(null)  // a refresh started elsewhere (new data) that this page follows
  const seen = useRef<string | null | undefined>(undefined)

  useEffect(() => {
    const load = async () => {
      const b = await api.dashboard()
      if (seen.current !== undefined && b.last_refresh_run_id && b.last_refresh_run_id !== seen.current) setLive(b.last_refresh_run_id)
      seen.current = b.last_refresh_run_id
      setBoard(b)
    }
    act(load)
    const timer = setInterval(() => { load().catch(() => {}) }, POLL_MS)
    return () => clearInterval(timer)
  }, [])

  const tiles = board?.tiles.filter((t) => !only || t.dataset_id === only.id) ?? []
  // the same file can be uploaded twice, so a repeated name also says how many rows it has
  const nameOf = (d: DatasetSummary) => (files.filter((x) => x.filename === d.filename).length > 1 ? `${d.filename}, ${num.format(d.row_count)} rows` : d.filename)
  return (
    <section aria-labelledby="dash-h" className="board stack">
      <div className="card-head">
      <h2 id="dash-h">{board?.name ?? 'Dashboard'}</h2>
      <div className="board-tools">{onOnly && files.length > 1 && <div className="board-file"><Selector label="Show" options={[{ value: ALL, label: 'All files' }, ...files.map((d) => ({ value: d.id, label: nameOf(d) }))]}
        value={only?.id ?? ALL} onChange={(v) => onOnly(!v || v === ALL ? null : v)} /></div>}
      {board && board.tiles.length > 0 && (
        <IconButton variant="primary" label="Refresh" icon={busy && !live ? <Busy activity="refresh" inline /> : <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.3 6.3M20 5v6h-6" /></svg>}
          isDisabled={busy || live !== null} onClick={() => act(async () => {
          setBusy(true)
          try {
            const b = await api.refresh()
            seen.current = b.last_refresh_run_id
            setBoard(b)
            onRefreshed?.()
          } finally { setBusy(false) }
        })} />
      )}</div>
      </div>
      {board && board.tiles.length === 0 && <EmptyState title="Nothing pinned yet" description="Run an analysis, then use “Pin to dashboard”." icon={<Figure name="plinth" />} />}
      {board && board.tiles.length > 0 && !tiles.length && <p className="muted">Nothing pinned from {only!.filename} yet. Pin an answer in Chat, or type “make a dashboard” there.</p>}
      {tiles.length > 0 && (
        <div className="stats" role="group" aria-label="Dashboard summary">
          <Stat label="Pinned tiles" value={tiles.length} />
          <Stat label="Values changed" value={tiles.reduce((n, t) => n + changedIn(t), 0)} />
          <Stat label="Tiles that changed" value={tiles.filter((t) => tileState(t) === 'changed').length} />
          <Stat label="Need you" value={tiles.filter((t) => tileState(t) === 'attention').length} />
        </div>
      )}
      {live && <><p role="status">New data arrived: refreshing tiles.</p><RunProgress key={live} runId={live} onEnd={() => {
        setLive(null)
        act(async () => { setBoard(await api.dashboard()); onRefreshed?.() })
      }} /></>}
      {error && <p className="error" role="alert">{error}</p>}
      {unpinned && <div className="undo" role="status"><span>Unpinned <b>{unpinned.title}</b>.</span>
        <Button size="sm" label="Undo" onClick={() => act(async () => { await api.restoreTile(unpinned.id); setUnpinned(null); setBoard(await api.dashboard()) })} />
        <Button size="sm" variant="ghost" label="Close" onClick={() => setUnpinned(null)} /></div>}
      {tiles.length > 0 && <div className="tiles">{tiles.map((t) => (
        <TileView key={t.id} tile={t} onAsk={onAsk} onRemove={() => act(async () => {
          await api.unpin(t.id)
          setUnpinned(t)
          setBoard((b) => b && { ...b, tiles: b.tiles.filter((x) => x.id !== t.id) })
        })} />
      ))}</div>}
    </section>
  )
}
