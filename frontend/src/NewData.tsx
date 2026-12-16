import { useEffect, useRef, useState } from 'react'
import { api, type NewDataMode, type NewDataPreview, type Profile, type Watch } from './api'
import { Busy } from './Busy'
import { RunProgress } from './RunProgress'

const n = (x: number) => x.toLocaleString('en-IN')

/** New data for this dataset: preview replace or append (duplicate rows dropped), then apply. Cleaning steps replay
 * on the new version and dashboard tiles refresh, unless something needs you first. */
export function NewData({ datasetId, onProfile }: { datasetId: string; onProfile: (p: Profile) => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [mode, setMode] = useState<NewDataMode>('append')
  const [preview, setPreview] = useState<NewDataPreview | null>(null)
  const [done, setDone] = useState<{ rows: number; refresh: string | null; paused: boolean } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function act(fn: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try { await fn() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const reset = () => { setPreview(null); setDone(null) }

  return (
    <section className="newdata" aria-labelledby="newdata-h">
      <h3 id="newdata-h">Add new data</h3>
      <label>New file for this dataset <input type="file" accept=".csv,.tsv,.txt,.parquet,.json" onChange={(e) => { setFile(e.target.files?.[0] ?? null); reset() }} /></label>
      <fieldset>
        <legend>What to do with it</legend>
        <label><input type="radio" name="nd-mode" checked={mode === 'append'} onChange={() => { setMode('append'); reset() }} /> Append (rows already here are skipped)</label>
        <label><input type="radio" name="nd-mode" checked={mode === 'replace'} onChange={() => { setMode('replace'); reset() }} /> Replace all rows</label>
      </fieldset>
      <button type="button" disabled={!file || busy} onClick={() => act(async () => { setDone(null); setPreview(await api.previewNewData(datasetId, file!, mode)) })}>Preview</button>
      {busy && <p className="working"><Busy activity="newRows" /></p>}
      {preview && (
        <div role="region" aria-label="New data preview">
          <p>
            {preview.mode === 'append'
              ? `${n(preview.rows.upload)} rows in the file: ${n(preview.rows.duplicates)} already here, ${n(preview.rows.added)} new.`
              : `${n(preview.rows.upload)} rows replace the current ${n(preview.rows.current)}.`}
            {' '}After cleaning: {n(preview.rows.after)} rows (now {n(preview.rows.current)}).
          </p>
          {(preview.columns.missing.length > 0 || preview.columns.added.length > 0 || preview.columns.retyped.length > 0) && (
            <p className="muted">
              {preview.columns.missing.length > 0 && <>Missing columns: {preview.columns.missing.join(', ')}. </>}
              {preview.columns.added.length > 0 && <>New columns: {preview.columns.added.join(', ')}. </>}
              {preview.columns.retyped.map((r) => `${r.column} is now ${r.now} (was ${r.was}). `)}
            </p>
          )}
          {preview.pauses.length > 0 && (
            <ul className="warnings" aria-label={preview.blocked ? 'Blocked' : 'Dashboard refresh will wait'}>
              {preview.pauses.map((p) => <li key={p.code + p.message}><code>{p.code}</code> {p.message}</li>)}
            </ul>
          )}
          {!preview.blocked && !done && (
            <button type="button" disabled={busy} onClick={() => act(async () => {
              const r = await api.applyNewData(datasetId, preview.upload_sha256, preview.mode)
              onProfile(r.profile)
              setDone({ rows: r.profile.row_count, refresh: r.refresh_run_id, paused: r.pauses.length > 0 })
            })}>{preview.mode === 'append' ? 'Append these rows' : 'Replace the data'}</button>
          )}
        </div>
      )}
      {done && (
        <p role="status">
          Data updated: {n(done.rows)} rows. Cleaning steps replayed.{' '}
          {done.paused ? 'Dashboard tiles wait for you: open the dashboard and press Refresh.' : done.refresh ? 'Refreshing dashboard tiles:' : ''}
        </p>
      )}
      {done?.refresh && <RunProgress runId={done.refresh} />}
      {error && <p className="error" role="alert">{error}</p>}
      <WatchSource datasetId={datasetId} onProfile={onProfile} />
    </section>
  )
}

const POLL_MS = 5000 // shortcut: polls the watch status; the watcher itself runs in the backend whether or not this page is open

/** Follow a local file or a folder where new exports land. The mode is asked once here, so a dropped file needs no click. */
export function WatchSource({ datasetId, onProfile }: { datasetId: string; onProfile: (p: Profile) => void }) {
  const [watch, setWatch] = useState<Watch | null>(null)
  const [path, setPath] = useState('')
  const [mode, setMode] = useState<NewDataMode>('append')
  const [error, setError] = useState<string | null>(null)
  const changed = useRef<string | null | undefined>(undefined)
  const profileCb = useRef(onProfile)
  profileCb.current = onProfile

  useEffect(() => {
    let live = true
    const load = async () => {
      const w = await api.watch(datasetId)
      if (!live) return
      if (changed.current !== undefined && w?.changed_at && w.changed_at !== changed.current) profileCb.current(await api.profile(datasetId))
      changed.current = w?.changed_at ?? null
      setWatch(w)
    }
    load().catch(() => {})
    const timer = setInterval(() => { load().catch(() => {}) }, POLL_MS)
    return () => { live = false; clearInterval(timer) }
  }, [datasetId])

  async function act(fn: () => Promise<void>) {
    setError(null)
    try { await fn() } catch (e) { setError((e as Error).message) }
  }

  return (
    <div className="watch" role="group" aria-labelledby="watch-h">
      <h4 id="watch-h">Watch a file or folder</h4>
      {watch ? (
        <>
          <p role="status">
            {watch.kind === 'postgres' ? 'Following the database table' : `Watching the ${watch.kind}`} <code>{watch.path}</code> ({watch.mode}, checked every {watch.interval_s} s).{' '}
            {watch.message ?? ({ folder: 'New files that land here are taken; files already there are not.', file: 'Changes to this file are taken.', postgres: 'Changes in the table are taken.' })[watch.kind]}
          </p>
          <button type="button" onClick={() => act(async () => setWatch(await api.checkWatch(datasetId)))}>Check now</button>{' '}
          <button type="button" onClick={() => act(async () => { await api.stopWatch(datasetId); setWatch(null) })}>Stop watching</button>
        </>
      ) : (
        <>
          <label>Full path of a file or folder <input type="text" value={path} placeholder="D:\exports\sales" onChange={(e) => setPath(e.target.value)} /></label>
          <fieldset>
            <legend>When a new or changed file arrives</legend>
            <label><input type="radio" name="w-mode" checked={mode === 'append'} onChange={() => setMode('append')} /> Add each new file's rows (rows already here are skipped)</label>
            <label><input type="radio" name="w-mode" checked={mode === 'replace'} onChange={() => setMode('replace')} /> Each new file replaces all rows</label>
          </fieldset>
          <button type="button" disabled={!path.trim()} onClick={() => act(async () => setWatch(await api.startWatch(datasetId, path, mode)))}>Start watching</button>
        </>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  )
}
