import { useEffect, useState } from 'react'
import { AlertDialog } from '@astryxdesign/core/AlertDialog'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { CheckboxInput } from '@astryxdesign/core/CheckboxInput'
import { Collapsible } from '@astryxdesign/core/Collapsible'
import { NumberInput } from '@astryxdesign/core/NumberInput'
import { RadioList, RadioListItem } from '@astryxdesign/core/RadioList'
import { Selector } from '@astryxdesign/core/Selector'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Busy } from './Busy'
import { api, type DatasetSummary, type DbConnection, type NewDataMode, type Profile } from './api'

type Form = DbConnection & { password: string }
const EMPTY: Form = { name: '', host: 'localhost', port: 5432, database: '', user: '', password: '', encrypted: true }
const here = (host: string) => ['localhost', '127.0.0.1', '::1'].includes(host.trim().toLowerCase())

/** Connect a PostgreSQL database, on this computer or online, and import a table from it. The password is sent once to Ciara's own
 *  server on this computer, which keeps it in Windows Credential Manager; it never comes back here. */
export function DbImport({ onImported }: { onImported: (d: DatasetSummary & { profile: Profile }) => void }) {
  const [sources, setSources] = useState<string[]>([]), [saved, setSaved] = useState<DbConnection[]>([])
  const [source, setSource] = useState(''), [tables, setTables] = useState<string[]>([]), [table, setTable] = useState('')
  const [mode, setMode] = useState<NewDataMode>('replace')
  const [form, setForm] = useState<Form | null>(null), [editing, setEditing] = useState(false), [removing, setRemoving] = useState(false)
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null), [said, setSaid] = useState<string | null>(null)

  const load = async () => { const [names, conns] = await Promise.all([api.sources(), api.connections()]); setSources(names); setSaved(conns) }
  useEffect(() => { load().catch(() => {}) }, [])

  async function act(fn: () => Promise<void>) {
    setBusy(true)
    setError(null)
    setSaid(null)
    try { await fn() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const pick = (s: string) => {
    setSource(s); setTables([]); setTable(''); setForm(null); setRemoving(false)
    if (s) act(async () => setTables(await api.tables(s)))
  }
  const change = (x: Partial<Form>) => { setSaid(null); setForm((f) => f && { ...f, ...x }) }
  const mine = saved.find((c) => c.name === source)
  const ready = form && form.name.trim() && form.host.trim() && form.database.trim() && form.user.trim()
  const waitsFor = !source ? 'Pick a connection first' : !table ? 'Pick a table first' : null
  const adding = form ?? (sources.length ? null : EMPTY)  // with nothing saved yet, the form is the whole point

  return (
    <Collapsible className="db-import" defaultIsOpen={false} trigger="Connect a database">
      <div className="stack">
        {sources.length > 0 && !form && <>
          <Selector label="Connection" placeholder="Pick one" options={sources} value={source || undefined} isDisabled={busy} onChange={(s) => pick(s ?? '')} />
          <div className="row">
            <Button size="sm" label="New connection" isDisabled={busy} onClick={() => { setEditing(false); setError(null); setForm(EMPTY) }} />
            {mine && <Button size="sm" variant="ghost" label="Edit" isDisabled={busy} onClick={() => { setEditing(true); setError(null); setForm({ ...mine, password: '' }) }} />}
            {mine && <Button size="sm" variant="ghost" label="Remove" isDisabled={busy} onClick={() => setRemoving(true)} />}
          </div>
          {tables.length > 0 && <Selector label="Table" placeholder="Pick one" options={tables} value={table || undefined} isDisabled={busy} onChange={(t) => setTable(t ?? '')} />}
          <RadioList label="When the table changes" size="sm" value={mode} onChange={(m) => setMode(m as NewDataMode)}>
            <RadioListItem value="replace" label="Replace all rows" />
            <RadioListItem value="append" label="Add new rows only" description="For tables whose rows never change" />
          </RadioList>
          <Button label={waitsFor ?? 'Import and keep in sync'} variant="primary" isDisabled={busy || !!waitsFor}
            onClick={() => act(async () => onImported(await api.importTable(source, table, mode)))}>
            {busy ? <Busy activity="dbRead" inline /> : undefined}
          </Button>
        </>}
        {adding && <form className="stack db-form" aria-label={editing ? `Edit ${adding.name}` : 'New connection'} onFocus={() => { if (!form) setForm(EMPTY) }}
          onSubmit={(e) => { e.preventDefault(); if (form && ready) act(async () => { const c = await api.saveConnection(form); await load(); pick(c.name); setSaid(`${c.name} is saved.`) }) }}>
          <p className="muted">PostgreSQL, on this computer or online. Ciara only reads from it. The password is kept in Windows Credential Manager.</p>
          <TextInput label="Name" description="What you call it here" value={adding.name} isDisabled={editing} onChange={(name) => change({ name })} placeholder="shop" width="100%" />
          <div className="db-server">
            <TextInput label="Server" value={adding.host} onChange={(host) => change({ host })} placeholder="localhost or db.example.com" width="100%" />
            <NumberInput label="Port" value={adding.port} min={1} max={65535} isIntegerOnly onChange={(port) => change({ port })} width={110} />
          </div>
          <TextInput label="Database" value={adding.database} onChange={(database) => change({ database })} width="100%" />
          <TextInput label="User" value={adding.user} onChange={(user) => change({ user })} autoComplete="off" width="100%" />
          <TextInput label="Password" type="password" value={adding.password} onChange={(password) => change({ password })} autoComplete="new-password" width="100%"
            description={editing ? 'Leave empty to keep the saved one' : undefined} />
          {!here(adding.host) && <CheckboxInput size="sm" label="Allow a connection that is not encrypted" description="Others on the network could then read your data and password. Leave this off unless the server cannot encrypt."
            value={!adding.encrypted} onChange={(open) => change({ encrypted: !open })} />}
          <div className="row">
            <Button label="Test connection" isDisabled={busy || !ready} onClick={() => act(async () => { const r = await api.testConnection(form!); setSaid(`Connected. ${r.tables} table${r.tables === 1 ? '' : 's'} to choose from.`) })} />
            <Button type="submit" variant="primary" label="Save" isDisabled={busy || !ready} />
            {sources.length > 0 && <Button variant="ghost" label="Cancel" isDisabled={busy} onClick={() => { setForm(null); setError(null) }} />}
          </div>
        </form>}
        {busy && !!adding && <p className="working"><Busy activity="dbRead" /></p>}
        {said && <p role="status" className="ok">{said}</p>}
        {error && <Banner status="error" title="That did not work" description={error} collapsible={false} />}
        {removing && mine && <AlertDialog isOpen onOpenChange={(o) => { if (!o) setRemoving(false) }} title={`Remove ${mine.name}?`}
          description="Ciara forgets this connection and its password. Files you imported from it stay as they are and stop following their tables. The database itself is not touched."
          actionLabel="Remove" onAction={() => { setRemoving(false); act(async () => { await api.removeConnection(mine.name); setSource(''); setTables([]); setTable(''); await load() }) }} />}
      </div>
    </Collapsible>
  )
}
