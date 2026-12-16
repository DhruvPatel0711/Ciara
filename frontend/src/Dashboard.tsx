import { useEffect, useRef, useState } from 'react'
import { api, type Dashboard as Board, type Tile } from './api'
import { Busy } from './Busy'
import { RunProgress } from './RunProgress'

const POLL_MS = 3000  // shortcut: polls for a new refresh run; a dashboard-wide event stream could replace it

const num = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })
const show = (x: number | null) => (x === null ? '—' : num.format(x))
const signed = (x: number | null) => (x === null ? '—' : (x > 0 ? '+' : '') + num.format(x))

function TileView({ tile, onRemove }: { tile: Tile; onRemove: () => void }) {
  const last = tile.last
  const rows = last?.changes ?? Object.entries(last?.values ?? {}).map(([key, v]) => ({ key, old: null, new: v, delta: null, changed: false }))
  const changed = last?.changes?.filter((c) => c.changed).length ?? 0
  return (
    <article className="tile" aria-labelledby={`tile-${tile.id}`}>
      <h3 id={`tile-${tile.id}`}>{tile.title} <small className="muted">{tile.kind} · {tile.runs} run{tile.runs === 1 ? '' : 's'}</small></h3>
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
      {last?.status === 'complete' && (
        <table>
          <caption>{last.changes ? 'Changed since last run' : 'Values'}</caption>
          <thead><tr><th>Value</th>{last.changes && <th className="n">Before{last.period_moved?.from ? ` (${last.period_moved.from})` : ''}</th>}<th className="n">Now{last.period_moved?.to ? ` (${last.period_moved.to})` : ''}</th>{last.changes && <th className="n">Change</th>}</tr></thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.key} className={c.changed ? 'changed' : undefined}>
                <td>{c.key}</td>{last.changes && <td className="n">{show(c.old)}</td>}<td className="n">{show(c.new)}</td>
                {last.changes && <td className="n">{signed(c.delta)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <button type="button" onClick={onRemove}>Remove tile</button>
    </article>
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
    <section aria-labelledby="dash-h">
      <h2 id="dash-h">{board?.name ?? 'Dashboard'}</h2>
      {board && board.tiles.length === 0 && <p className="muted">Nothing pinned yet. Run an analysis, then use “Pin to dashboard”.</p>}
      {board && board.tiles.length > 0 && (
        <button type="button" disabled={busy || live !== null} onClick={() => act(async () => {
          setBusy(true)
          try {
            const b = await api.refresh()
            seen.current = b.last_refresh_run_id
            setBoard(b)
          } finally { setBusy(false) }
        })}>{busy && !live ? <Busy activity="refresh" inline /> : 'Refresh'}</button>
      )}
      {live && <><p role="status">New data arrived: refreshing tiles.</p><RunProgress key={live} runId={live} onEnd={() => {
        setLive(null)
        act(async () => setBoard(await api.dashboard()))
      }} /></>}
      {error && <p className="error" role="alert">{error}</p>}
      {board?.tiles.map((t) => (
        <TileView key={t.id} tile={t} onRemove={() => act(async () => {
          await api.unpin(t.id)
          setBoard((b) => b && { ...b, tiles: b.tiles.filter((x) => x.id !== t.id) })
        })} />
      ))}
    </section>
  )
}
