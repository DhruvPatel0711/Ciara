import { useEffect, useState } from 'react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Collapsible } from '@astryxdesign/core/Collapsible'
import { RadioList, RadioListItem } from '@astryxdesign/core/RadioList'
import { Selector } from '@astryxdesign/core/Selector'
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
  const waitsFor = !source ? 'Pick a source first' : !table ? 'Pick a table first' : null
  return (
    <Collapsible className="db-import" defaultIsOpen={false} trigger="From a database">
      <div className="stack">
      <Selector label="Source" placeholder="Pick one" options={sources} value={source || undefined} isDisabled={busy} onChange={(s) => {
        setSource(s ?? ''); setTables([]); setTable('')
        if (s) act(async () => setTables(await api.tables(s)))
      }} />
      {tables.length > 0 && <Selector label="Table" placeholder="Pick one" options={tables} value={table || undefined} isDisabled={busy} onChange={(t) => setTable(t ?? '')} />}
      <RadioList label="When the table changes" size="sm" value={mode} onChange={(m) => setMode(m as NewDataMode)}>
        <RadioListItem value="replace" label="Replace all rows" />
        <RadioListItem value="append" label="Add new rows only" description="For tables whose rows never change" />
      </RadioList>
      <Button label={waitsFor ?? 'Import and keep in sync'} variant="primary" isDisabled={busy || !!waitsFor}
        onClick={() => act(async () => onImported(await api.importTable(source, table, mode)))}>
        {busy ? <Busy activity="dbRead" inline /> : undefined}
      </Button>
      {error && <Banner status="error" title="Import failed" description={error} collapsible={false} />}
      </div>
    </Collapsible>
  )
}
