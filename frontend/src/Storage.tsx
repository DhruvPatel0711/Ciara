import { useState } from 'react'
import { api, type Retention } from './api'
import { Busy } from './Busy'

const mb = (b: number) => `${(b / 2 ** 20).toLocaleString('en-IN', { maximumFractionDigits: 1 })} MB`

/** Remove old run reports and unused derived files. Raw uploads and files a dataset still reads are never removed. */
export function Storage() {
  const [days, setDays] = useState(30)
  const [found, setFound] = useState<Retention | null>(null)
  const [done, setDone] = useState<Retention | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function act(fn: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try { await fn() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <section aria-labelledby="storage-h">
      <h2 id="storage-h">Storage clean-up</h2>
      <p>Removes run reports and unused cache files older than the age you pick. Raw uploads, cleaning steps and files a dataset still reads stay.</p>
      <label>
        Older than (days){' '}
        <input type="number" min={1} max={3650} value={days} onChange={(e) => { setDays(Number(e.target.value)); setFound(null); setDone(null) }} />
      </label>{' '}
      <button type="button" disabled={busy} onClick={() => act(async () => { setDone(null); setFound(await api.retention(days)) })}>Find old files</button>
      {busy && <p className="working"><Busy activity="storage" /></p>}
      {found && (
        <p role="status">
          {found.runs} run{found.runs === 1 ? '' : 's'} and {found.derived_files} cache file{found.derived_files === 1 ? '' : 's'} ({mb(found.bytes)}).{' '}
          {found.runs + found.derived_files > 0 && (
            <button type="button" disabled={busy} onClick={() => act(async () => { setDone(await api.removeOld(days)); setFound(null) })}>
              Delete them (cannot be undone)
            </button>
          )}
        </p>
      )}
      {done && <p role="status">Deleted {done.runs} runs and {done.derived_files} cache files, {mb(done.bytes)} freed.</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  )
}
