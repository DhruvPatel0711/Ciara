import { useEffect, useRef, useState, useSyncExternalStore, type DragEvent } from 'react'
import { flushSync } from 'react-dom'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Drawer, DrawerHeader } from '@astryxdesign/core/Drawer'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { FileInput } from '@astryxdesign/core/FileInput'
import { Table, TableBody, TableCell as Td, TableHeader, TableHeaderCell as Th, TableRow as Tr } from '@astryxdesign/core/Table'
import { cellText, typeText } from './format'
import { api, Refusal, type DatasetSummary, type Health, type Profile, type Twin } from './api'
import { Busy } from './Busy'
import { Ask, MAX, type Msg } from './Ask'
import { Composer } from './PromptBox'
import { Cleaning } from './Cleaning'
import { Dashboard } from './Dashboard'
import { DataCard } from './DataCard'
import { DbImport } from './DbImport'
import { Icon } from './viz'
import { NewData } from './NewData'
import { Links } from './Links'
import { RunProgress } from './RunProgress'
import { SameFile } from './SameFile'
import { TOOLS, Tools, whyNot, type Tool } from './Tools'
import { Settings } from './Settings'
import { Count, CountUp } from './motion'
import { Overview } from './Overview'
import { RowQuality } from './RowQuality'
import { Bar, Scroll } from './Scroll'
import { YourWork } from './YourWork'
import { Figure } from './Figure'
import { FileList } from './FileList'
import { BottomNav } from './BottomNav'
import { parseHash, type Screen } from './route'
import { TopBar } from './TopBar'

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
  // one chat per file, kept on this computer (user decision 2026-12-18) until the user deletes it
  const [threads, setThreads] = useState<Record<string, Msg[]>>({})
  const loaded = useRef(new Set<string>()), saved = useRef<Record<string, Msg[]>>({}), saving = useRef(Promise.resolve<unknown>(null))
  const [sheet, setSheet] = useState(false)
  const [cardOpen, setCardOpen] = useState(() => localStorage.getItem('ciara.dataCard') !== 'off')
  const foldCard = (open: boolean) => { setCardOpen(open); localStorage.setItem('ciara.dataCard', open ? 'on' : 'off') }
  const [twin, setTwin] = useState<Twin | null>(null)  // an upload you already have: it waits for your choice
  const [over, setOver] = useState(false)  // a file is being dragged over the chat
  const chooser = useRef<HTMLInputElement>(null), early = useRef<HTMLTextAreaElement>(null)
  const [dbOpen, setDbOpen] = useState(false)
  const [draft, setDraft] = useState('')  // a question sent back from the Board
  const [stamp, setStamp] = useState(0)  // bumped when the Board's tiles refresh, so the figures around them do too
  const [boardPick, setBoardPick] = useState<string | null>(null)  // none: the Dashboard follows the open file
  const [newData, setNewData] = useState(false)  // the New data part on Files is open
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
    setBoardPick(null)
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
    api.datasets().then(setDatasets).catch(() => {})  // which files are now copies of each other
    setActive(d)
    setError(null)
    setProfile(d.profile)
  }

  async function adding(fn: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      await fn()
      setTwin(null)
    } catch (e) {
      const t = e instanceof Refusal ? e.twin : undefined
      if (t) setTwin(t); else setError(String((e as Error).message))
    } finally {
      setBusy(false)
    }
  }
  const onUpload = (file: File | undefined) => { if (file) { setTwin(null); adding(async () => added(await api.upload(file))) } }
  const update = (t: Twin) => adding(async () => {
    const r = await api.applyNewData(t.existing.id, t.upload_sha256, 'replace')
    const d = { ...t.existing, row_count: r.profile.row_count }
    setDatasets((ds) => ds.map((x) => (x.id === d.id ? d : x)))
    setActive(d)
    setProfile(r.profile)
    setVersion((v) => v + 1)
  })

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
  const shut = () => { setActive(null); setProfile(null); setError(null) }
  /** Take the file out of the question box. The file and its chat are kept; the words typed wait for the next file. */
  const removeFromChat = (typed: string) => { flushSync(() => { setDraft(typed); shut() }); early.current?.focus(); early.current?.setSelectionRange(typed.length, typed.length) }
  /** A deleted file leaves every screen; the labels of its copies are read again. */
  function gone(id: string) {
    setDatasets((ds) => ds.filter((d) => d.id !== id))
    setThreads(({ [id]: _, ...rest }) => rest)
    loaded.current.delete(id)
    if (active?.id === id) shut()
    if (boardPick === id) setBoardPick(null)
    api.datasets().then(setDatasets).catch(() => {})
  }
  const picker = <input ref={chooser} type="file" accept={ACCEPT} hidden aria-label="Add a file to ask about" onChange={(e) => { onUpload(e.target.files?.[0]); e.target.value = '' }} />
  /** The question box before there is a file to ask: what is typed waits in the box. */
  const typeAhead = (hint: string) => <>{picker}<Composer value={draft} onChange={(v) => setDraft(v.slice(0, MAX))} placeholder={hint} max={MAX} box={early} filename={active?.filename} onRemove={removeFromChat} onAdd={() => chooser.current?.click()} onFile={onUpload} adding={busy} /></>
  const connect = <Button label="Connect a database" icon={<Icon name="base" />} onClick={() => setDbOpen(true)} />
  /** A file may be dropped anywhere on the Files and Chat screens. */
  const drop = { 'data-over': over || undefined,
    onDragOver: (e: DragEvent) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setOver(true) } },
    onDragLeave: (e: DragEvent) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false) },
    onDrop: (e: DragEvent) => { if (!e.dataTransfer.files.length) return; e.preventDefault(); setOver(false); onUpload(e.dataTransfer.files[0]) } }
  const asksAgain = twin && <SameFile twin={twin} busy={busy} onOpen={() => { setTwin(null); open(twin.existing, screen) }} onUpdate={() => update(twin)}
    onKeep={() => adding(async () => added(await api.keepBoth(twin.upload_sha256, twin.filename)))} onCancel={() => setTwin(null)} />
  const failed = error && <div className="failed"><Figure name="slip" /><Banner status="error" title="Could not read the file" description={error} collapsible={false} /></div>
  const chatId = active?.id
  useEffect(() => {
    if (!chatId || loaded.current.has(chatId)) return
    api.chat<Msg>(chatId).then(({ messages }) => {
      loaded.current.add(chatId)
      if (messages?.length) setThreads((t) => ({ ...t, [chatId]: saved.current[chatId] = [...messages, ...(t[chatId] ?? [])] }))
    }).catch(() => {})  // the chat still works; it is only not kept
  }, [chatId])
  useEffect(() => {
    for (const [id, msgs] of Object.entries(threads)) {
      if (!loaded.current.has(id) || saved.current[id] === msgs) continue
      saved.current[id] = msgs
      saving.current = saving.current.then(() => api.saveChat(id, msgs.slice(-60))).catch(() => {})  // one after another, so an older copy never wins
    }
  }, [threads])
  const deleteChat = (id: string) => {
    setThreads((t) => ({ ...t, [id]: saved.current[id] = [] }))
    saving.current = saving.current.then(() => api.deleteChat(id)).catch((e) => setError((e as Error).message))
  }
  const full = profile && !profile.stage && active ? profile : null
  const boardFile = datasets.find((d) => d.id === boardPick) ?? active ?? datasets[0]  // the open file, or the newest one
  const picked = boardPick === 'all' ? undefined : boardFile  // none: every file's tiles
  const askChat = (id: string, question: string) => { const d = datasets.find((x) => x.id === id); if (d) { setDraft(question); open(d) } }
  const here = screen === 'board' ? boardFile : screen === 'chat' || screen === 'files' ? active : null  // Links and Settings are not about one file

  useEffect(() => {  // the form is on the page only once the file's card is
    if (!toWatch || screen !== 'files' || !full) return
    if (!newData) return setNewData(true)  // opened first: a folded form takes no focus
    const h = document.getElementById('watch-h')
    h?.scrollIntoView?.({ block: 'center' })
    h?.parentElement?.querySelector<HTMLElement>('input, button')?.focus({ preventScroll: true })
    setToWatch(false)
  }, [toWatch, screen, full, newData])

  return (
    <div className="app">
      <a className="skip" href="#main">Skip to the main content</a>
      <TopBar screen={screen} filename={here?.filename}>
        {health === undefined && <Busy activity="startup" />}
      </TopBar>

      <BottomNav current={screen} />

      <main className="centre" id="main" tabIndex={-1} ref={pane}>
        {screen === 'files' && (
          <section className="files stack" aria-label="Files" {...drop}>
            {/* no upload box until the list answers: swapping to the first-run view would drop a file chosen meanwhile */}
            {listed === undefined ? null : listed && datasets.length === 0 && !active ? (
              <div className="first-run">
                <Figure name="drawer" />
                <h2>Start with one sales file</h2>
                <p className="muted">Ciara builds its data card, cleans only what you approve, and ties every number in a report to the rows behind it.</p>
                {dropzone('Upload your first file')}
                <p>{connect}</p>
                {busy && <p className="working"><Busy activity="upload" /></p>}
                {failed}
                <ol>
                  <li>Check the data card</li>
                  <li>Ask a question in plain words</li>
                  <li>Export the report with its evidence</li>
                </ol>
              </div>
            ) : <>
              <div className="files-top"><h2>Files</h2>
                <div className="row">{connect}<Button variant="primary" label="Upload a file" icon={<Icon name="up" />} isDisabled={busy} onClick={() => chooser.current?.click()} />{picker}</div></div>
              <div className="files-panes" data-open={active ? "" : undefined}>
              <div className="files-side stack">
              {busy && <p className="working"><Busy activity="upload" /></p>}
              {asksAgain}
              {datasets.length > 0 && (
                <FileList datasets={datasets} activeId={active?.id} onOpen={open} onDeleted={gone} />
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
                  <Scroll axis="x" label="First rows">
                    <Table>
                      <caption>First rows</caption>
                      <TableHeader><Tr>{profile.columns.map((c) => <Th key={c.name}>{c.name} <small className="muted">{typeText(c.physical_type)}</small></Th>)}</Tr></TableHeader>
                      <TableBody>
                        {profile.preview.map((r, i) => <Tr key={i}>{profile.columns.map((c) => <Td key={c.name}>{cellText(r[c.name], c.unit)}</Td>)}</Tr>)}
                      </TableBody>
                    </Table>
                  </Scroll>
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
                  <NewData key={'n' + active.id} datasetId={active.id} open={newData} onOpen={setNewData} onProfile={(p) => {
                    setProfile(p)
                    setVersion((v) => v + 1)
                    setDatasets((ds) => ds.map((d) => (d.id === active.id ? { ...d, row_count: p.row_count } : d)))
                  }} />
                  <DataCard profile={full} ownScroll />
                </div>
              )}
              </div>
              </div>
            </>}
            <Drawer isOpen={dbOpen} onOpenChange={setDbOpen} label="Connect a database" width={480}>
              <DrawerHeader title="Connect a database" subtitle="Import a table and keep it in sync" onOpenChange={setDbOpen} />
              <div className="sheet-body"><DbImport onImported={(d) => { setDbOpen(false); added(d) }} /></div>
            </Drawer>
          </section>
        )}
        {screen === 'board' && <div className="board-page">
          <Dashboard onRefreshed={() => setStamp((x) => x + 1)} onAsk={askChat} files={datasets} only={picked} onOnly={(id) => setBoardPick(id ?? 'all')} />
          {boardFile && <Overview key={`${boardFile.id} ${stamp}`} datasetId={boardFile.id} filename={boardFile.filename} onAsk={askChat} />}
          {boardFile && <YourWork file={boardFile} onWatch={() => { setToWatch(true); open(boardFile, 'files') }} onAsk={askChat} />}
        </div>}
        {screen === 'links' && <Links datasets={datasets} onCreated={(d) => { setDatasets((ds) => [d, ...ds]); open(d) }} />}
        {screen === 'settings' && <Settings health={health} />}
        {screen === 'chat' && (!active
          ? <section className="chat stack" aria-label="Chat" {...drop}><div className="chat-start stack">
              <EmptyState title="Ask about a file" description="Press + in the box below, drop a file anywhere here, or open one on the Files screen." headingLevel={2} icon={<Figure name="drawer" />} />
              {busy && <p className="working"><Busy activity="upload" /></p>}
              {asksAgain}{failed}
            </div>{typeAhead('Add a file, then ask about it')}</section>
          : <section className={wide && full && cardOpen ? 'chat with-pane' : 'chat stack'} aria-label="Chat" {...drop}>
              {error && !full ? <>{failed}{typeAhead('Add another file, then ask about it')}</>
                : !full ? <>
                    <h2>{active.filename}</h2>
                    {profile?.stage === 'preview' && profile.run_id ? <RunProgress key={profile.run_id} runId={profile.run_id} onEnd={() => fullCardReady(active.id)} /> : profile?.stage === 'failed'
                      ? <Banner status="error" title="The full data card could not be built" description={profile.error?.message} collapsible={false} />
                      : <p className="working"><Busy activity="upload" /></p>}
                    <p className="muted">You can ask as soon as every row is read.</p>
                    {typeAhead('Type your question while the file is read')}
                  </>
                : <>
                  <div className="thread-col stack">
                    {picker}
                    {busy && <p className="working"><Busy activity="upload" /></p>}
                    {asksAgain}{failed}
                    <Ask key={full.reader.read_path} datasetId={active.id} draft={draft} onDraft={() => setDraft('')} suggestions={full.ready_questions ?? full.candidate_questions} onDelete={() => deleteChat(active.id)} filename={active.filename} onRemove={removeFromChat}
                      heading={<><h2>{active.filename} · <Count>{rowsText(full.row_count)}</Count> rows</h2>{!(wide && cardOpen) && <Button size="sm" label="Data card" onClick={() => (wide ? foldCard(true) : setSheet(true))} />}</>}
                      onAdd={() => chooser.current?.click()} onFile={onUpload} adding={busy}
                      thread={threads[active.id] ?? []} onThread={(f) => setThreads((t) => ({ ...t, [active.id]: f(t[active.id] ?? []) }))}
                      tools={TOOLS.map(([k, label]) => [k, label, whyNot(k, full)])}
                      tool={(t, done, close) => <Tools key={t} datasetId={active.id} profile={full} initial={t as Tool} onRun={done} onClose={close} />} />
                  </div>
                    {wide ? cardOpen && <aside className="card-pane" aria-labelledby="pane-h"><div className="card-head"><h2 id="pane-h">Data card</h2><Button size="sm" variant="ghost" label="Hide" onClick={() => foldCard(false)} /></div><Scroll label="Data card details"><DataCard profile={full} /></Scroll></aside>
                    : <Drawer isOpen={sheet} onOpenChange={setSheet} label="Data card" width={720}>
                      <DrawerHeader title="Data card" subtitle={active.filename} onOpenChange={setSheet} />
                      <div className="sheet-body stack"><DataCard profile={full} /></div>
                    </Drawer>}
                  </>}
            </section>)}
      </main>
      <Bar page target={pane} />
    </div>
  )
}
