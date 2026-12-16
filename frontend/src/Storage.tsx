import { useState } from 'react'
import { AlertDialog } from '@astryxdesign/core/AlertDialog'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { NumberInput } from '@astryxdesign/core/NumberInput'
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
  const [asking, setAsking] = useState(false)

  async function act(fn: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try { await fn() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <section aria-labelledby="storage-h">
      <h2 id="storage-h">Storage clean-up</h2>
      <p>Removes run reports and unused cache files older than the age you pick. Raw uploads, cleaning steps and files a dataset still reads stay.</p>
      <div className="row">
        <NumberInput label="Older than" units="days" min={1} max={3650} isIntegerOnly width={160} value={days}
          onChange={(v) => { setDays(v); setFound(null); setDone(null) }} />
        <Button label="Find old files" isDisabled={busy} onClick={() => act(async () => { setDone(null); setFound(await api.retention(days)) })} />
      </div>
      {busy && <p className="working"><Busy activity="storage" /></p>}
      {found && (
        <p role="status">
          {found.runs} run{found.runs === 1 ? '' : 's'} and {found.derived_files} cache file{found.derived_files === 1 ? '' : 's'} ({mb(found.bytes)}).{' '}
          {found.runs + found.derived_files > 0 && <Button label="Delete them" variant="destructive" isDisabled={busy} onClick={() => setAsking(true)} />}
        </p>
      )}
      {found && (
        <AlertDialog isOpen={asking} onOpenChange={setAsking} title="Delete old files?"
          description={`${found.runs} run reports and ${found.derived_files} cache files (${mb(found.bytes)}) are removed for good. This cannot be undone.`}
          actionLabel="Delete for good" onAction={() => { setAsking(false); act(async () => { setDone(await api.removeOld(days)); setFound(null) }) }} />
      )}
      {done && <p role="status">Deleted {done.runs} runs and {done.derived_files} cache files, {mb(done.bytes)} freed.</p>}
      {error && <Banner status="error" title="Could not finish" description={error} collapsible={false} />}
    </section>
  )
}
