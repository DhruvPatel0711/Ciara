import { useEffect, useState } from 'react'
import { ThinkingOrb } from 'thinking-orbs'
import { api, type Fix, type Profile, type TransformPreview, type TransformStep } from './api'

type Props = { datasetId: string; profile: Profile; onProfile: (p: Profile) => void }

const OP_LABEL: Record<string, string> = {
  cast_date: 'Read dates', excel_serial_date: 'Convert Excel dates', parse_number: 'Convert text to numbers',
  rename: 'Rename', trim_case: 'Trim / case', replace_values: 'Replace values', fill_missing: 'Fill missing',
  deduplicate: 'Remove duplicates', remove_rows: 'Remove rows', select_table: 'Use table', set_header_rows: 'Header rows',
}

export function Cleaning({ datasetId, profile, onProfile }: Props) {
  const [fix, setFix] = useState<Fix | null>(null)
  const [preview, setPreview] = useState<TransformPreview | null>(null)
  const [overrides, setOverrides] = useState<string[]>([])
  const [history, setHistory] = useState<TransformStep[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [replay, setReplay] = useState<string | null>(null)

  useEffect(() => {
    api.transforms(datasetId).then(setHistory).catch(() => setHistory([]))
  }, [datasetId])

  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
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

  async function choose(f: Fix) {
    setFix(f)
    setPreview(null)
    setOverrides([])
    setReplay(null)
    const p = await run(() => api.previewTransform(datasetId, f))
    if (p) setPreview(p)
  }

  async function applyFix() {
    if (!fix) return
    const res = await run(() => api.applyTransform(datasetId, fix, overrides))
    if (!res) return
    onProfile(res.profile)
    setFix(null)
    setPreview(null)
    setHistory(await api.transforms(datasetId))
  }

  async function undo() {
    const res = await run(() => api.undo(datasetId))
    if (!res) return
    onProfile(res.profile)
    setHistory(await api.transforms(datasetId))
  }

  async function checkReplay() {
    const res = await run(() => api.replay(datasetId))
    if (res) setReplay(res.reproducible ? `All ${res.steps.length} step(s) reproduce exactly from the original file.` : 'Replay mismatch: a step no longer reproduces.')
  }

  const blocked = preview?.guards.some((g) => !overrides.includes(g.code)) ?? false
  const applied = history.filter((h) => h.status === 'applied')

  return (
    <section className="cleaning" aria-label="Data checks and cleaning">
      {profile.warnings.length > 0 && (
        <ul className="warnings" aria-label="Data warnings">
          {profile.warnings.map((w) => (
            <li key={w.code + w.message}>
              <code>{w.code}</code> {w.message}
              {w.examples && <small> (line {w.examples.map((x) => x.line).join(', ')})</small>}
              {w.fixes && w.fixes.length > 0 && (
                <span className="fixes">
                  {w.fixes.map((f) => (
                    <button key={f.label} type="button" disabled={busy} onClick={() => choose(f)}>{f.label}</button>
                  ))}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}

      {busy && <p className="working"><ThinkingOrb state="working" size={20} theme="light" aria-label="Working" /> Working…</p>}
      {error && <p className="error" role="alert">{error}</p>}

      {fix && preview && (
        <div className="preview" role="dialog" aria-label="Preview change">
          <h3>Preview: {fix.label}</h3>
          <p>
            Rows {preview.rows_in.toLocaleString('en-IN')} → {preview.rows_out.toLocaleString('en-IN')}
            {preview.rows_changed !== undefined && <> · values changed {preview.rows_changed.toLocaleString('en-IN')}</>}
            {preview.values_lost !== undefined && <> · values that become empty {preview.values_lost.toLocaleString('en-IN')}</>}
          </p>
          {preview.columns && <p className="muted">Columns: {preview.columns.join(' · ')}</p>}
          {preview.examples.length > 0 && (
            <table>
              <caption>Before → after (examples)</caption>
              <tbody>{preview.examples.map((e, i) => <tr key={i}><td>{e.before ?? '—'}</td><td>→</td><td>{e.after ?? '(empty)'}</td></tr>)}</tbody>
            </table>
          )}
          {preview.failed_examples && preview.failed_examples.length > 0 && (
            <p className="muted">Not readable: {preview.failed_examples.join(' · ')}</p>
          )}
          {preview.guards.map((g) => (
            <label key={g.code} className="guard">
              <input type="checkbox" checked={overrides.includes(g.code)}
                onChange={(e) => setOverrides((o) => (e.target.checked ? [...o, g.code] : o.filter((x) => x !== g.code)))} />
              <code>{g.code}</code> {g.message} Apply anyway.
            </label>
          ))}
          <div className="row">
            <button type="button" disabled={busy || blocked} onClick={applyFix}>Apply</button>
            <button type="button" className="secondary" onClick={() => { setFix(null); setPreview(null) }}>Cancel</button>
          </div>
          <p className="muted">The original file is never changed. You can undo this step.</p>
        </div>
      )}

      {history.length > 0 && (
        <div className="history">
          <h3>Cleaning steps</h3>
          <ol>
            {history.map((h) => (
              <li key={h.id} className={h.status}>
                {OP_LABEL[h.operation] ?? h.operation} <small className="muted">{JSON.stringify(h.args)}</small>
                {h.status === 'undone' && <small> (undone)</small>}
                {h.status === 'superseded' && <small> (replayed on new data)</small>}
              </li>
            ))}
          </ol>
          <div className="row">
            <button type="button" className="secondary" disabled={busy || applied.length === 0} onClick={undo}>Undo last step</button>
            <button type="button" className="secondary" disabled={busy || applied.length === 0} onClick={checkReplay}>Check replay</button>
          </div>
          {replay && <p className="muted">{replay}</p>}
        </div>
      )}
    </section>
  )
}
