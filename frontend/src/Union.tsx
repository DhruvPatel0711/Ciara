import { useState } from 'react'
import { api, type DatasetSummary, type UnionPreview } from './api'
import { Busy } from './Busy'

const STATUS: Record<string, string> = { same: 'same name', renamed: 'renamed (case or punctuation)', suggested: 'suggested: confirm', extra: 'kept as its own column' }

/** Stack files with the same layout into one new dataset. Suggested renames run only after the user ticks them. */
export function Union({ datasets, onCreated }: { datasets: DatasetSummary[]; onCreated: (d: DatasetSummary) => void }) {
  const [picked, setPicked] = useState<string[]>([])
  const [preview, setPreview] = useState<UnionPreview | null>(null)
  const [ok, setOk] = useState<Record<string, Record<string, string>>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function act<T>(fn: () => Promise<T>) {
    setBusy(true)
    setError(null)
    try {
      return await fn()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  function toggle(id: string, on: boolean) {
    setPreview(null)
    setOk({})
    setPicked((p) => (on ? [...p, id] : p.filter((x) => x !== id)))
  }

  function confirm(file: string, column: string, target: string, on: boolean) {
    setOk((o) => {
      const f = { ...(o[file] ?? {}) }
      if (on) f[column] = target
      else delete f[column]
      return { ...o, [file]: f }
    })
  }

  const pending = preview?.files.some((f) => f.columns.some((c) => c.status === 'suggested' && ok[f.dataset_id]?.[c.column] !== c.target)) ?? true
  return (
    <section aria-label="Combine files">
      <h2>Combine files</h2>
      <p className="muted">Stack monthly or regional files with the same layout into one new dataset. The source files are not changed; a <code>source_file</code> column records each row's file. The first file ticked sets the column names.</p>
      <ul className="picks">
        {datasets.map((d) => (
          <li key={d.id}>
            <label><input type="checkbox" checked={picked.includes(d.id)} onChange={(e) => toggle(d.id, e.target.checked)} /> {d.filename} <small className="muted">{d.row_count?.toLocaleString('en-IN')} rows</small></label>
          </li>
        ))}
      </ul>
      <button type="button" disabled={busy || picked.length < 2} onClick={async () => { const p = await act(() => api.unionPreview(picked)); if (p) setPreview(p) }}>Preview column mapping</button>
      {busy && <p className="working"><Busy activity="combine" /></p>}
      {error && <p className="error" role="alert">{error}</p>}
      {preview && <>
        {preview.files.map((f) => (
          <table key={f.dataset_id}>
            <caption>{f.filename} → {preview.base}{f.missing.length > 0 && ` · missing: ${f.missing.join(', ')}`}</caption>
            <thead><tr><th>Column</th><th>Becomes</th><th>Match</th></tr></thead>
            <tbody>
              {f.columns.map((c) => (
                <tr key={c.column}>
                  <td>{c.column}</td><td>{c.target}</td>
                  <td>{c.status === 'suggested'
                    ? <label><input type="checkbox" checked={ok[f.dataset_id]?.[c.column] === c.target} onChange={(e) => confirm(f.dataset_id, c.column, c.target, e.target.checked)} /> Rename {c.column} → {c.target} <small className="muted">({c.why})</small></label>
                    : STATUS[c.status]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ))}
        <button type="button" disabled={busy || pending} onClick={async () => { const d = await act(() => api.union(picked, ok)); if (d) onCreated(d) }}>
          {pending ? 'Confirm every suggested rename first' : 'Combine into a new dataset'}
        </button>
      </>}
    </section>
  )
}
