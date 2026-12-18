import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Drawer, DrawerHeader } from '@astryxdesign/core/Drawer'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { FileInput } from '@astryxdesign/core/FileInput'
import { Table, TableBody, TableCell as Td, TableHeader, TableHeaderCell as Th, TableRow as Tr } from '@astryxdesign/core/Table'
import { cellText, typeText } from './format'
import { api, type DatasetSummary, type Health, type Profile } from './api'
import { Busy } from './Busy'
import { Ask, type Msg } from './Ask'
import { Cleaning } from './Cleaning'
import { Dashboard } from './Dashboard'
import { DataCard } from './DataCard'
import { DbImport } from './DbImport'
import { NewData } from './NewData'
import { Links } from './Links'
import { RunProgress } from './RunProgress'
import { TOOLS, Tools, type Tool } from './Tools'
import { Settings } from './Settings'
import { Count, CountUp, DecryptedText } from './motion'
import { Overview } from './Overview'
import { RowQuality } from './RowQuality'
import { Bar } from './Scroll'
import { YourWork } from './YourWork'
import { Figure } from './Figure'
import { FileIcon } from './FileIcon'
import { LogoMark } from './Logo'
import { BottomNav } from './BottomNav'
import { parseHash, SCREENS, type Screen } from './route'

const rowsText = (x: number) => Math.round(x).toLocaleString('en-IN')
const ACCEPT = '.csv,.tsv,.txt,.xlsx,.parquet,.json,.zip'


// W6: wide screens show the data card beside the chat; narrower ones keep it in a sheet
const WIDE = '(min-width: 85rem)'
function useWide() {
  return useSyncExternalStore((on) => {
    if (typeof matchMedia !== 'function') return () => {}
    const m = matchMedia(WIDE)
    m.addEventListener('change', on)
    addEventListener('resize', on)  // some emulated resizes skip the media 'change' event
    return () => { m.removeEventListener('change', on); removeEventListener('resize', on) }
  }, () => typeof matchMedia === 'function' && matchMedia(WIDE).matches)
}
export default function App() {
  const [health, setHealth] = useState<Health | null | undefined>(undefined)  // undefined: still asking
  const [datasets, setDatasets] = useState<DatasetSummary[]>([])
  const [listed, setListed] = useState<boolean | undefined>(undefined)  // undefined: still asking; true: it came back, so an empty one means a first run
  const [active, setActive] = useState<DatasetSummary | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [busy, setBusy] = useState(false)
  const [version, setVersion] = useState(0)  // bumped when new data replaces the dataset's rows
  const [error, setError] = useState<string | null>(null)
  // one chat thread per file, in memory for this session only (saving threads would be a data-handling change)
  const [threads, setThreads] = useState<Record<string, Msg[]>>({})
  const [sheet, setSheet] = useState(false)
  const [draft, setDraft] = useState('')  // a question sent back from the Board
  const [stamp, setStamp] = useState(0)  // bumped when the Board's tiles refresh, so the figures around them do too
  const [toWatch, setToWatch] = useState(false)  // the Board's callout asked for the watch form
  const pane = useRef<HTMLElement>(null)
  const wide = useWide()
  const [screen, setScreen] = useState<Screen>(() => parseHash(location.hash) ?? 'chat')
  const go = (s: Screen) => { setScreen(s); location.hash = `/${s}` }

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null))
    api.datasets().then((ds) => {
      setDatasets(ds)
      setListed(true)
      if (!ds.length && !parseHash(location.hash)) setScreen('files')  // first run: the Files screen greets
    }).catch(() => setListed(false))
    const onHash = () => { const s = parseHash(location.hash); if (s) setScreen(s) }
    addEventListener('hashchange', onHash)
    return () => removeEventListener('hashchange', onHash)
  }, [])

  /** Make a file the chat's file. Upload and import stay on Files, where its data card is built and checked. */
  async function open(d: DatasetSummary, to: Screen = 'chat') {
    go(to)
    setActive(d)
    setError(null)
    setProfile(null)
    try {
      setProfile(await api.profile(d.id))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  function added(d: DatasetSummary & { profile: Profile }) {
    setDatasets((ds) => [d, ...ds])
    setActive(d)
    setError(null)
    setProfile(d.profile)
  }

  async function onUpload(file: File | undefined) {
    if (!file) return
    setBusy(true)
    setError(null)
    try {
      added(await api.upload(file))
    } catch (e) {
      setError(String((e as Error).message))
    } finally {
      setBusy(false)
    }
  }

  async function fullCardReady(id: string) {
    const p = await api.profile(id).catch(() => null)
    if (!p) return
    setProfile((cur) => (cur && active?.id === id ? p : cur))
    setDatasets((ds) => ds.map((d) => (d.id === id ? { ...d, row_count: p.row_count } : d)))
  }

  const dropzone = (label: string) => (
    <FileInput label={label} mode="dropzone" accept={ACCEPT} value={null} isLoading={busy}
      description="CSV, TSV, Excel, Parquet or JSON, or a zip of them" onChange={(f) => onUpload(Array.isArray(f) ? f[0] : f ?? undefined)} />
  )
  const failed = error && <div className="failed"><Figure name="slip" /><Banner status="error" title="Could not read the file" description={error} collapsible={false} /></div>
  const full = profile && !profile.stage && active ? profile : null
  const boardFile = active ?? datasets[0]  // the open file, or the newest one
  const here = screen === 'board' ? boardFile : screen === 'chat' || screen === 'files' ? active : null  // Links and Settings are not about one file

  useEffect(() => {  // the form is on the page only once the file's card is
    if (!toWatch || screen !== 'files' || !full) return
    const h = document.getElementById('watch-h')
    h?.scrollIntoView?.({ block: 'center' })
    h?.parentElement?.querySelector<HTMLElement>('input, button')?.focus({ preventScroll: true })
    setToWatch(false)
  }, [toWatch, screen, full])

  return (
    <div className="app">
      <a className="skip" href="#main">Skip to the main content</a>
      <header className="topbar">
        <h1 aria-label="Ciara"><LogoMark /><DecryptedText text="Ciara" /></h1>
        <p className="path"><i aria-hidden="true">›</i><span>{SCREENS.find((s) => s.id === screen)?.label}</span>
          {here && <><i aria-hidden="true">›</i><b title={here.filename}>{here.filename}</b></>}</p>
        {health === undefined && <Busy activity="startup" />}
      </header>

      <BottomNav current={screen} />

      <main className="centre" id="main" tabIndex={-1} ref={pane}>
        {screen === 'files' && (
          <section className="files stack" aria-label="Files">
            {/* no upload box until the list answers: swapping to the first-run view would drop a file chosen meanwhile */}
            {listed === undefined ? null : listed && datasets.length === 0 && !active ? (
              <div className="first-run">
                <Figure name="drawer" />
                <h2>Start with one sales file</h2>
                <p className="muted">Ciara builds its data card, cleans only what you approve, and ties every number in a report to the rows behind it.</p>
                {dropzone('Upload your first file')}
                <DbImport onImported={added} />
                {busy && <p className="working"><Busy activity="upload" /></p>}
                {failed}
                <ol>
                  <li>Check the data card</li>
                  <li>Ask a question in plain words</li>
                  <li>Export the report with its evidence</li>
                </ol>
              </div>
            ) : <>
              <h2>Files</h2>
              <div className="files-panes" data-open={active ? "" : undefined}>
              <div className="files-side stack">
              <div className="intake">
                {dropzone('Upload a file')}
                <DbImport onImported={added} />
              </div>
              {busy && <p className="working"><Busy activity="upload" /></p>}
              {datasets.length > 0 && (
                <ul className="file-list plain" aria-label="Your files">
                  {datasets.map((d) => (
                    <li key={d.id}>
                      <button type="button" aria-current={active?.id === d.id ? 'true' : undefined} onClick={() => open(d)}
                        title="Open in Chat">
                        <FileIcon filename={d.filename} /><span>{d.filename}</span> <small>{d.row_count != null ? <><Count>{d.row_count.toLocaleString('en-IN')}</Count> rows</> : 'rows not counted yet'}</small>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {failed}
              </div>
              <div className="files-main stack">
              {active && !profile && !error && <p className="working"><Busy activity="upload" /></p>}
              {profile?.stage && active && (
                <div className="card-stage stack">
                  <h2>{active.filename} · {profile.row_count > 0 ? `about ${profile.row_count.toLocaleString('en-IN')} rows` : 'counting rows'}</h2>
                  {profile.stage === 'preview'
                    ? <>
                        <p className="muted">First look from the start of the file.</p>
                        {profile.run_id && <RunProgress key={profile.run_id} runId={profile.run_id} onEnd={() => fullCardReady(active.id)} />}
                      </>
                    : <Banner status="error" title="The full data card could not be built" description={profile.error?.message} collapsible={false} />}
                  <div className="scroll">
                    <Table>
                      <caption>First rows</caption>
                      <TableHeader><Tr>{profile.columns.map((c) => <Th key={c.name}>{c.name} <small className="muted">{typeText(c.physical_type)}</small></Th>)}</Tr></TableHeader>
                      <TableBody>
                        {profile.preview.map((r, i) => <Tr key={i}>{profile.columns.map((c) => <Td key={c.name}>{cellText(r[c.name], c.unit)}</Td>)}</Tr>)}
                      </TableBody>
                    </Table>
                  </div>
                </div>
              )}
              {full && active && (
                <div className="card-full stack">
                  <div className="card-head">
                    <h2>{active.filename} · <CountUp value={full.row_count} format={rowsText} /> rows</h2>
                    <Button variant="primary" label="Ask about this file" onClick={() => go('chat')} />
                  </div>
                  <RowQuality key={`q${active.id}:${version}:${full.reader.read_path}`} datasetId={active.id} />
                  {full.workbook && (
                    <p className="muted">
                      Table {full.table_id} of {full.workbook.tables.length} found:{' '}
                      {full.workbook.tables.map((t) => `${t.id}${t.hidden ? ' (hidden)' : ''}`).join(' · ')}
                    </p>
                  )}
                  <Cleaning key={`${active.id}:${version}`} datasetId={active.id} profile={full} onProfile={setProfile} />
                  <NewData key={'n' + active.id} datasetId={active.id} onProfile={(p) => {
                    setProfile(p)
                    setVersion((v) => v + 1)
                    setDatasets((ds) => ds.map((d) => (d.id === active.id ? { ...d, row_count: p.row_count } : d)))
                  }} />
                  <DataCard profile={full} />
                </div>
              )}
              </div>
              </div>
            </>}
          </section>
        )}
        {screen === 'board' && <div className="board-page">
          <Dashboard onRefreshed={() => setStamp((x) => x + 1)} />
          {boardFile && <Overview key={`${boardFile.id} ${stamp}`} datasetId={boardFile.id} filename={boardFile.filename} />}
          {boardFile && <YourWork file={boardFile} onWatch={() => { setToWatch(true); open(boardFile, 'files') }}
            onAsk={(id, question) => { const d = datasets.find((x) => x.id === id); if (d) { setDraft(question); open(d) } }} />}
        </div>}
        {screen === 'links' && <Links datasets={datasets} onCreated={(d) => { setDatasets((ds) => [d, ...ds]); open(d) }} />}
        {screen === 'settings' && <Settings health={health} />}
        {screen === 'chat' && (!active
          ? <EmptyState title="No file open" description="Open or upload a file on the Files screen." headingLevel={2} icon={<Figure name="drawer" />} />
          : <section className={wide && full ? 'chat with-pane' : 'chat stack'} aria-label="Chat">
              {error ? failed
                : !full ? <>
                    <h2>{active.filename}</h2>
                    <p className="working"><Busy activity="upload" /></p>
                    <p className="muted">The data card is still being built on the Files screen.</p>
                  </>
                : <>
                  <div className="thread-col stack">
                    <div className="card-head">
                      <h2>{active.filename} · <Count>{rowsText(full.row_count)}</Count> rows</h2>
                      {!wide && <Button label="Data card" onClick={() => setSheet(true)} />}
                    </div>
                    <Ask key={full.reader.read_path} datasetId={active.id} draft={draft} onDraft={() => setDraft('')} suggestions={full.candidate_questions} filename={active.filename}
                      thread={threads[active.id] ?? []} onThread={(f) => setThreads((t) => ({ ...t, [active.id]: f(t[active.id] ?? []) }))}
                      tools={TOOLS.map(([k, label]) => [k, label])}
                      tool={(t, done, close) => <Tools key={t} datasetId={active.id} profile={full} initial={t as Tool} onRun={done} onClose={close} />} />
                  </div>
                    {wide ? <aside className="card-pane stack" aria-labelledby="pane-h"><h2 id="pane-h">Data card</h2><DataCard profile={full} /></aside>
                    : <Drawer isOpen={sheet} onOpenChange={setSheet} label="Data card" width={720}>
                      <DrawerHeader title="Data card" subtitle={active.filename} onOpenChange={setSheet} />
                      <div className="sheet-body stack"><DataCard profile={full} /></div>
                    </Drawer>}
                  </>}
            </section>)}
      </main>
      <div className="viz page-bar"><Bar key={`${screen} ${active?.id} ${!!full}`} kind="page" target={pane} /></div>
    </div>
  )
}
