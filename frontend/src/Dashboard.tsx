import { useEffect, useState } from 'react'
import { api, type Dashboard as Board, type Tile } from './api'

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
          Last run {new Date(last.at).toLocaleString('en-IN')}
          {last.changes ? ` · ${changed ? `${changed} value${changed === 1 ? '' : 's'} changed since the run before` : 'no change since the run before'}` : ' · first run'}
        </p>
      )}
      {last?.status === 'failed' && <p className="error" role="alert">This tile could not re-run: {last.error?.code}: {last.error?.message}</p>}
      {last?.status === 'complete' && (
        <table>
          <caption>{last.changes ? 'Changed since last run' : 'Values'}</caption>
          <thead><tr><th>Value</th>{last.changes && <th className="n">Before</th>}<th className="n">Now</th>{last.changes && <th className="n">Change</th>}</tr></thead>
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

  useEffect(() => { act(async () => setBoard(await api.dashboard())) }, [])

  return (
    <section aria-labelledby="dash-h">
      <h2 id="dash-h">{board?.name ?? 'Dashboard'}</h2>
      {board && board.tiles.length === 0 && <p className="muted">Nothing pinned yet. Run an analysis, then use “Pin to dashboard”.</p>}
      {board && board.tiles.length > 0 && (
        <button type="button" disabled={busy} onClick={() => act(async () => {
          setBusy(true)
          try { setBoard(await api.refresh()) } finally { setBusy(false) }
        })}>{busy ? 'Refreshing…' : 'Refresh'}</button>
      )}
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
