import { useRef, useState } from 'react'
import { AlertDialog } from '@astryxdesign/core/AlertDialog'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { api, type DatasetSummary } from './api'
import { FileIcon, iconKind } from './FileIcon'
import { Count } from './motion'
import { Icon } from './viz'

/** Your files: search by name, open one, or switch Select on to pick several and delete them for good. */
export function FileList({ datasets, activeId, onOpen, onDeleted }: { datasets: DatasetSummary[]; activeId?: string; onOpen: (d: DatasetSummary) => void; onDeleted: (id: string) => void }) {
  const [find, setFind] = useState(''), [selecting, setSelecting] = useState(false), [ticked, setTicked] = useState<string[]>([]), [asking, setAsking] = useState<DatasetSummary[] | null>(null)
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
  const box = useRef<HTMLInputElement>(null), done = () => { setSelecting(false); setTicked([]) }
  const facts = (d: DatasetSummary) => <><span className="thumb"><FileIcon filename={d.filename} /></span><span className="name">{d.filename}</span>
    <small>{iconKind(d.filename) === 'db' ? 'Table' : d.filename.split('.').pop()!.toUpperCase()} · {d.row_count != null ? <><Count>{d.row_count.toLocaleString('en-IN')}</Count> rows</> : 'rows not counted yet'}</small>
    {d.duplicate && <small className="tag" title="Another file has the same contents">Duplicate</small>}</>
  const what = asking?.length === 1 ? asking[0].filename : `${asking?.length} files`
  return <div className="stack">
    {/* the button opens the first match, as Enter does */}
    <form className="search" role="search" onSubmit={(e) => { e.preventDefault(); if (find.trim() && shown[0]) onOpen(shown[0]); else box.current?.focus() }}>
      <input ref={box} type="text" role="searchbox" aria-label="Search files" placeholder="Search files" autoComplete="off" spellCheck={false} value={find} onChange={(e) => setFind(e.target.value)} onKeyDown={(e) => { if (e.key === 'Escape') setFind('') }} />
      {find && <button type="button" className="clear" aria-label="Clear the search" onClick={() => { setFind(''); box.current?.focus() }}><Icon name="close" /></button>}
      <button type="submit" className="go" aria-label="Search" title={find.trim() && shown[0] ? `Open ${shown[0].filename}` : 'Search'}><Icon name="search" /></button>
    </form>
    <div className="file-bar">
      <span role="status" className="muted">{selecting ? `${picked.length} selected` : find.trim() ? `${shown.length} of ${datasets.length} files` : `${datasets.length} file${datasets.length === 1 ? '' : 's'}`}</span>
      {selecting && <Button size="sm" variant="ghost" label={shown.every((d) => ticked.includes(d.id)) ? 'None' : 'All'} onClick={() => setTicked(shown.every((d) => ticked.includes(d.id)) ? [] : shown.map((d) => d.id))} />}
      {selecting && <Button size="sm" variant="destructive" label="Delete" isDisabled={busy || !picked.length} onClick={() => setAsking(picked)} />}
      <button type="button" className="select-toggle" aria-pressed={selecting} onClick={() => (selecting ? done() : setSelecting(true))}><i><Icon name="tick" /></i>Select</button>
    </div>
    {error && <Banner status="error" title="Not deleted" description={error} collapsible={false} />}
    {shown.length === 0 && <p className="muted">No file has that in its name.</p>}
    <ul className="file-list plain" aria-label="Your files">
      {shown.map((d) => (
        <li key={d.id} data-ticked={(selecting && ticked.includes(d.id)) || undefined}>
          {selecting
            ? <label className="file-open"><input type="checkbox" aria-label={`Select ${d.filename}`} checked={ticked.includes(d.id)} onChange={(e) => setTicked((t) => (e.target.checked ? [...t, d.id] : t.filter((x) => x !== d.id)))} />{facts(d)}</label>
            : <><button type="button" className="file-open" aria-current={activeId === d.id ? 'true' : undefined} onClick={() => onOpen(d)}>{facts(d)}</button>
              <button type="button" className="file-bin" aria-label={`Delete ${d.filename}`} title="Delete" disabled={busy} onClick={() => setAsking([d])}>
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5" /></svg></button></>}
        </li>
      ))}
    </ul>
    {asking && <AlertDialog isOpen onOpenChange={(o) => { if (!o) setAsking(null) }} title={`Delete ${what} for good?`}
      description="Ciara's copy goes, with its cleaning steps, chat, dashboard tiles, links and watch. This cannot be undone. Your own original file is not touched, and reports you already made stay until you clean up storage."
      actionLabel="Delete for good" onAction={() => { const files = asking; setAsking(null); remove(files) }} />}
  </div>
}
