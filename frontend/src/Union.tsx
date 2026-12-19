import { useState } from 'react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { CheckboxInput } from '@astryxdesign/core/CheckboxInput'
import { Table, TableBody, TableCell as Td, TableHeader, TableHeaderCell as Th, TableRow as Tr } from '@astryxdesign/core/Table'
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
    <section aria-label="Combine files" className="stack">
      <h2>Combine files</h2>
      <p className="muted">Stack monthly or regional files with the same layout into one new dataset. The source files are not changed; a <code>source_file</code> column records each row's file. The first file ticked sets the column names.</p>
      <ul className="picks">
        {datasets.map((d) => (
          <li key={d.id}>
            <CheckboxInput label={d.filename} description={`${d.row_count?.toLocaleString('en-IN') ?? '?'} rows`} value={picked.includes(d.id)} onChange={(on) => toggle(d.id, on)} />
          </li>
        ))}
      </ul>
      <Button label={picked.length < 2 ? 'Tick at least two files' : 'Preview column mapping'} variant="primary" isDisabled={busy || picked.length < 2}
        onClick={async () => { const p = await act(() => api.unionPreview(picked)); if (p) setPreview(p) }} />
      {busy && <p className="working"><Busy activity="combine" /></p>}
      {error && <Banner status="error" title="Could not combine" description={error} collapsible={false} />}
      {preview && <>
        {preview.files.map((f) => (
          <Table key={f.dataset_id}>
            <caption>{f.filename} → {preview.base}{f.missing.length > 0 && ` · missing: ${f.missing.join(', ')}`}</caption>
            <TableHeader><Tr><Th>Column</Th><Th>Becomes</Th><Th>Match</Th></Tr></TableHeader>
            <TableBody>
              {f.columns.map((c) => (
                <Tr key={c.column}>
                  <Td>{c.column}</Td><Td>{c.target}</Td>
                  <Td>{c.status === 'suggested'
                    ? <CheckboxInput size="sm" label={`Rename ${c.column} → ${c.target}`} description={c.why} value={ok[f.dataset_id]?.[c.column] === c.target} onChange={(on) => confirm(f.dataset_id, c.column, c.target, on)} />
                    : STATUS[c.status]}</Td>
                </Tr>
              ))}
            </TableBody>
          </Table>
        ))}
        <Button label={pending ? 'Confirm every suggested rename first' : 'Combine into a new dataset'} variant="primary" isDisabled={busy || pending}
          onClick={async () => { const d = await act(() => api.union(picked, ok)); if (d) onCreated(d) }} />
      </>}
    </section>
  )
}
