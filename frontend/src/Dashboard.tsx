import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Grid } from '@astryxdesign/core/Grid'
import { Table, TableBody, TableCell as Td, TableHeader, TableHeaderCell as Th, TableRow as Tr } from '@astryxdesign/core/Table'
import { useEffect, useRef, useState } from 'react'
import { api, type Dashboard as Board, type Tile } from './api'
import { Busy } from './Busy'
import { RunProgress } from './RunProgress'
import { CountUp, Spotlight } from './motion'
import { Figure } from './Figure'
import { Chart } from './Chart'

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

function TileView({ tile, onRemove }: { tile: Tile; onRemove: () => void }) {
  const last = tile.last
  const rows = last?.changes ?? Object.entries(last?.values ?? {}).map(([key, v]) => ({ key, old: null, new: v, delta: null, changed: false }))
  const changed = changedIn(tile)
  const state = tileState(tile)
  return (
    <Spotlight><Card padding={4}><article className="tile" aria-labelledby={`tile-${tile.id}`}>
      <div className="tile-head">
        <h3 id={`tile-${tile.id}`}>{tile.title} <small className="muted">{tile.kind} · {tile.runs} run{tile.runs === 1 ? '' : 's'}</small></h3>
        <span className={`tile-chip ${state}`}>{CHIP[state]}</span>
      </div>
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
      {last?.status === 'complete' && last.chart && <Chart data={last.chart.figure.data} layout={last.chart.figure.layout} alt={last.chart.spec.alt_text} />}
      {last?.status === 'complete' && (
        <Table density="compact">
          <caption>{last.changes ? 'Changed since last run' : 'Values'}</caption>
          <TableHeader><Tr><Th>Value</Th>{last.changes && <Th className="n">Before{last.period_moved?.from ? ` (${last.period_moved.from})` : ''}</Th>}<Th className="n">Now{last.period_moved?.to ? ` (${last.period_moved.to})` : ''}</Th>{last.changes && <Th className="n">Change</Th>}</Tr></TableHeader>
          <TableBody>
            {rows.map((c) => (
              <Tr key={c.key} className={c.changed ? 'changed' : undefined}>
                <Td>{c.key}</Td>{last.changes && <Td className="n">{show(c.old)}</Td>}<Td className="n">{c.new === null ? '—' : <CountUp value={c.new} format={num.format} />}</Td>
                {last.changes && <Td className="n">{signed(c.delta)}</Td>}
              </Tr>
            ))}
          </TableBody>
        </Table>
      )}
      <Button size="sm" variant="ghost" label="Remove tile" onClick={onRemove} />
    </article></Card></Spotlight>
  )
}

/** Pinned analyses. Refresh re-runs every tile with its approved plan; the engine computes each change. */
export function Dashboard() {
  const [board, setBoard] = useState<Board | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function act(fn: () => Promise<void>) {
    setError(null)
    try { await fn() } catch (e) { setError((e as Error).message) }
  }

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

  return (
    <section aria-labelledby="dash-h" className="board stack">
      <div className="card-head">
      <h2 id="dash-h">{board?.name ?? 'Dashboard'}</h2>
      {board && board.tiles.length > 0 && (
        <Button variant="primary" label="Refresh" isDisabled={busy || live !== null} onClick={() => act(async () => {
          setBusy(true)
          try {
            const b = await api.refresh()
            seen.current = b.last_refresh_run_id
            setBoard(b)
          } finally { setBusy(false) }
        })}>{busy && !live ? <Busy activity="refresh" inline /> : 'Refresh'}</Button>
      )}
      </div>
      {board && board.tiles.length === 0 && <EmptyState title="Nothing pinned yet" description="Run an analysis, then use “Pin to dashboard”." icon={<Figure name="plinth" />} />}
      {board && board.tiles.length > 0 && (
        <div className="stats" role="group" aria-label="Board summary">
          <Stat label="Pinned tiles" value={board.tiles.length} />
          <Stat label="Values changed" value={board.tiles.reduce((n, t) => n + changedIn(t), 0)} />
          <Stat label="Tiles that changed" value={board.tiles.filter((t) => tileState(t) === 'changed').length} />
          <Stat label="Need you" value={board.tiles.filter((t) => tileState(t) === 'attention').length} />
        </div>
      )}
      {live && <><p role="status">New data arrived: refreshing tiles.</p><RunProgress key={live} runId={live} onEnd={() => {
        setLive(null)
        act(async () => setBoard(await api.dashboard()))
      }} /></>}
      {error && <p className="error" role="alert">{error}</p>}
      {board && board.tiles.length > 0 && <Grid columns={{ minWidth: 360, max: 3 }} gap={4}>{board.tiles.map((t) => (
        <TileView key={t.id} tile={t} onRemove={() => act(async () => {
          await api.unpin(t.id)
          setBoard((b) => b && { ...b, tiles: b.tiles.filter((x) => x.id !== t.id) })
        })} />
      ))}</Grid>}
    </section>
  )
}
