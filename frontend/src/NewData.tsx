import { useEffect, useRef, useState } from 'react'
import { api, type NewDataMode, type NewDataPreview, type Profile, type Watch } from './api'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { FileInput } from '@astryxdesign/core/FileInput'
import { RadioList, RadioListItem } from '@astryxdesign/core/RadioList'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Busy } from './Busy'
import { Fold } from './Fold'
import { Count } from './motion'
import { RunProgress } from './RunProgress'

const n = (x: number) => x.toLocaleString('en-IN')

/** New data for this dataset: preview replace or append (duplicate rows dropped), then apply. Cleaning steps replay
 * on the new version and dashboard tiles refresh, unless something needs you first. */
export function NewData({ datasetId, onProfile, open, onOpen }: { datasetId: string; onProfile: (p: Profile) => void; open?: boolean; onOpen?: (open: boolean) => void }) {
  const [follows, setFollows] = useState<Watch | null>(null)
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
    <Fold title="New data" summary={follows ? `follows ${follows.path}` : 'add rows, or follow a file or folder'} open={open} onOpen={onOpen}><section className="newdata" aria-labelledby="newdata-h">
      <h3 id="newdata-h">Add new data</h3>
      <FileInput label="New file for this dataset" accept=".csv,.tsv,.txt,.parquet,.json" value={file}
        onChange={(f) => { setFile(Array.isArray(f) ? f[0] ?? null : f); reset() }} />
      <RadioList label="What to do with it" size="sm" orientation="horizontal" value={mode} onChange={(m) => { setMode(m as NewDataMode); reset() }}>
        <RadioListItem value="append" label="Append" description="Rows already here are skipped" />
        <RadioListItem value="replace" label="Replace all rows" />
      </RadioList>
      <Button label={file ? 'Preview' : 'Choose a file first'} isDisabled={!file || busy}
        onClick={() => act(async () => { setDone(null); setPreview(await api.previewNewData(datasetId, file!, mode)) })} />
      {busy && <p className="working"><Busy activity="newRows" /></p>}
      {preview && (
        <div role="region" aria-label="New data preview">
          <p>
            <Count>{preview.mode === 'append'
              ? `${n(preview.rows.upload)} rows in the file: ${n(preview.rows.duplicates)} already here, ${n(preview.rows.added)} new.`
              : `${n(preview.rows.upload)} rows replace the current ${n(preview.rows.current)}.`}
            {' '}After cleaning: {n(preview.rows.after)} rows (now {n(preview.rows.current)}).</Count>
          </p>
          {(preview.columns.missing.length > 0 || preview.columns.added.length > 0 || preview.columns.retyped.length > 0) && (
            <p className="muted">
              {preview.columns.missing.length > 0 && <>Missing columns: {preview.columns.missing.join(', ')}. </>}
              {preview.columns.added.length > 0 && <>New columns: {preview.columns.added.join(', ')}. </>}
              {preview.columns.retyped.map((r) => `${r.column} is now ${r.now} (was ${r.was}). `)}
            </p>
          )}
          {preview.pauses.length > 0 && (
            <Banner status={preview.blocked ? 'error' : 'warning'} collapsible={false}
              title={preview.blocked ? 'Blocked: fix this before the data can change' : 'The dashboard refresh will wait for you'}>
              <ul className="plain" aria-label={preview.blocked ? 'Blocked' : 'Dashboard refresh will wait'}>
                {preview.pauses.map((p) => <li key={p.code + p.message}><code>{p.code}</code> {p.message}</li>)}
              </ul>
            </Banner>
          )}
          {!preview.blocked && !done && (
            <Button variant="primary" label={preview.mode === 'append' ? 'Append these rows' : 'Replace the data'} isDisabled={busy} onClick={() => act(async () => {
              const r = await api.applyNewData(datasetId, preview.upload_sha256, preview.mode)
              onProfile(r.profile)
              setDone({ rows: r.profile.row_count, refresh: r.refresh_run_id, paused: r.pauses.length > 0 })
            })} />
          )}
        </div>
      )}
      {done && (
        <p role="status">
          Data updated: <Count>{n(done.rows)}</Count> rows. Cleaning steps replayed.{' '}
          {done.paused ? 'Dashboard tiles wait for you: open the dashboard and press Refresh.' : done.refresh ? 'Refreshing dashboard tiles:' : ''}
        </p>
      )}
      {done?.refresh && <RunProgress runId={done.refresh} />}
      {error && <Banner status="error" title="Could not add the data" description={error} collapsible={false} />}
      <WatchSource datasetId={datasetId} onProfile={onProfile} onWatch={setFollows} />
    </section></Fold>
  )
}

const POLL_MS = 5000 // shortcut: polls the watch status; the watcher itself runs in the backend whether or not this page is open

/** Follow a local file or a folder where new exports land. The mode is asked once here, so a dropped file needs no click. */
export function WatchSource({ datasetId, onProfile, onWatch }: { datasetId: string; onProfile: (p: Profile) => void; onWatch?: (w: Watch | null) => void }) {
  const [watch, setWatch] = useState<Watch | null>(null)
  const [path, setPath] = useState('')
  const [mode, setMode] = useState<NewDataMode>('append')
  const [error, setError] = useState<string | null>(null)
  useEffect(() => onWatch?.(watch), [watch])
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
          <div className="row">
            <Button label="Check now" onClick={() => act(async () => setWatch(await api.checkWatch(datasetId)))} />
            <Button label="Stop watching" variant="ghost" onClick={() => act(async () => { await api.stopWatch(datasetId); setWatch(null) })} />
          </div>
        </>
      ) : (
        <>
          <TextInput label="Full path of a file or folder" value={path} placeholder="D:\exports\sales" width={420} onChange={setPath} />
          <RadioList label="When a new or changed file arrives" size="sm" value={mode} onChange={(m) => setMode(m as NewDataMode)}>
            <RadioListItem value="append" label="Add each new file's rows" description="Rows already here are skipped" />
            <RadioListItem value="replace" label="Each new file replaces all rows" />
          </RadioList>
          <Button label={path.trim() ? 'Start watching' : 'Type a path first'} isDisabled={!path.trim()}
            onClick={() => act(async () => setWatch(await api.startWatch(datasetId, path, mode)))} />
        </>
      )}
      {error && <Banner status="error" title="Watch failed" description={error} collapsible={false} />}
    </div>
  )
}
