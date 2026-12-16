import { useEffect, useState } from 'react'
import { Busy } from './Busy'
import { api, type DatasetSummary, type NewDataMode, type Profile } from './api'

/** D4: import a table from a database named in DB_SOURCES (.env). Hidden when no source is set up. */
export function DbImport({ onImported }: { onImported: (d: DatasetSummary & { profile: Profile }) => void }) {
  const [sources, setSources] = useState<string[]>([])
  const [source, setSource] = useState('')
  const [tables, setTables] = useState<string[]>([])
  const [table, setTable] = useState('')
  const [mode, setMode] = useState<NewDataMode>('replace')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => { api.sources().then(setSources).catch(() => {}) }, [])

  async function act(fn: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try { await fn() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  if (!sources.length) return null
  return (
    <details className="db-import">
      <summary>From a database</summary>
      <label>Source{' '}
        <select value={source} disabled={busy} onChange={(e) => {
          const s = e.target.value
          setSource(s); setTables([]); setTable('')
          if (s) act(async () => setTables(await api.tables(s)))
        }}>
          <option value="">Pick one</option>
          {sources.map((s) => <option key={s}>{s}</option>)}
        </select>
      </label>
      {tables.length > 0 && (
        <label>Table{' '}
          <select value={table} disabled={busy} onChange={(e) => setTable(e.target.value)}>
            <option value="">Pick one</option>
            {tables.map((t) => <option key={t}>{t}</option>)}
          </select>
        </label>
      )}
      <fieldset>
        <legend>When the table changes</legend>
        <label><input type="radio" name="db-mode" checked={mode === 'replace'} onChange={() => setMode('replace')} /> Replace all rows</label>
        <label><input type="radio" name="db-mode" checked={mode === 'append'} onChange={() => setMode('append')} /> Add new rows only (for tables whose rows never change)</label>
      </fieldset>
      <button type="button" disabled={busy || !table} onClick={() => act(async () => onImported(await api.importTable(source, table, mode)))}>
        {busy ? <Busy activity="dbRead" inline /> : 'Import and follow'}
      </button>
      {error && <p className="error" role="alert">{error}</p>}
    </details>
  )
}
