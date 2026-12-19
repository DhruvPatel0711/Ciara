import { useState } from 'react'
import { AlertDialog } from '@astryxdesign/core/AlertDialog'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { TextInput } from '@astryxdesign/core/TextInput'
import { api, type DatasetSummary } from './api'
import { FileIcon } from './FileIcon'
import { Count } from './motion'

/** Your files: find one by name, open it, tick several, delete them for good. */
export function FileList({ datasets, activeId, onOpen, onDeleted }: { datasets: DatasetSummary[]; activeId?: string; onOpen: (d: DatasetSummary) => void; onDeleted: (id: string) => void }) {
  const [find, setFind] = useState(''), [ticked, setTicked] = useState<string[]>([]), [asking, setAsking] = useState<DatasetSummary[] | null>(null)
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null)
  const shown = datasets.filter((d) => d.filename.toLowerCase().includes(find.trim().toLowerCase()))
  const picked = datasets.filter((d) => ticked.includes(d.id))
  async function remove(files: DatasetSummary[]) {
    setBusy(true)
    setError(null)
    try {
      for (const d of files) { await api.deleteDataset(d.id); setTicked((t) => t.filter((x) => x !== d.id)); onDeleted(d.id) }
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const what = asking?.length === 1 ? asking[0].filename : `${asking?.length} files`
  return <div className="stack">
    {datasets.length > 1 && <TextInput label="Find a file" type="search" placeholder="Part of its name" value={find} onChange={setFind} width="100%" />}
    <div className="file-bar" role="status">{picked.length > 0 ? <><span>{picked.length} ticked</span>
      <Button size="sm" variant="destructive" label="Delete ticked" isDisabled={busy} onClick={() => setAsking(picked)} /><Button size="sm" variant="ghost" label="Untick all" onClick={() => setTicked([])} /></>
      : <span className="muted">{find.trim() ? `${shown.length} of ${datasets.length} files` : `${datasets.length} file${datasets.length === 1 ? '' : 's'}`}</span>}</div>
    {error && <Banner status="error" title="Not deleted" description={error} collapsible={false} />}
    <ul className="file-list plain" aria-label="Your files">
      {shown.map((d) => (
        <li key={d.id} data-ticked={ticked.includes(d.id) || undefined}>
          <button type="button" className="file-open" aria-current={activeId === d.id ? 'true' : undefined} onClick={() => onOpen(d)} title="Open in Chat">
            <FileIcon filename={d.filename} /><span>{d.filename}</span> <small>{d.row_count != null ? <><Count>{d.row_count.toLocaleString('en-IN')}</Count> rows</> : 'rows not counted yet'}</small>
            {d.duplicate && <small className="tag" title="Another file has the same contents">Duplicate</small>}
          </button>
          <input type="checkbox" aria-label={`Tick ${d.filename}`} checked={ticked.includes(d.id)} onChange={(e) => setTicked((t) => (e.target.checked ? [...t, d.id] : t.filter((x) => x !== d.id)))} />
          <button type="button" className="file-bin" aria-label={`Delete ${d.filename}`} title="Delete" disabled={busy} onClick={() => setAsking([d])}>
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5" /></svg></button>
        </li>
      ))}
    </ul>
    {asking && <AlertDialog isOpen onOpenChange={(o) => { if (!o) setAsking(null) }} title={`Delete ${what} for good?`}
      description="Ciara's copy goes, with its cleaning steps, chat, dashboard tiles, links and watch. This cannot be undone. Your own original file is not touched, and reports you already made stay until you clean up storage."
      actionLabel="Delete for good" onAction={() => { const files = asking; setAsking(null); remove(files) }} />}
  </div>
}
