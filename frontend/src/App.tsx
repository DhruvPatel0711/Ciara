import { useEffect, useMemo, useState } from 'react'
import { Badge } from '@astryxdesign/core/Badge'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { FileInput } from '@astryxdesign/core/FileInput'
import { Selector } from '@astryxdesign/core/Selector'
import { SideNav, SideNavItem, SideNavSection } from '@astryxdesign/core/SideNav'
import { StatusDot } from '@astryxdesign/core/StatusDot'
import { TopNav } from '@astryxdesign/core/TopNav'
import { Table, TableBody, TableCell as Td, TableHeader, TableHeaderCell as Th, TableRow as Tr } from '@astryxdesign/core/Table'
import { cellText, typeText } from './format'
import { api, type DatasetSummary, type Health, type Profile } from './api'
import { Busy } from './Busy'
import { Ask } from './Ask'
import { Chart } from './Chart'
import { Cleaning } from './Cleaning'
import { Dashboard } from './Dashboard'
import { DbImport } from './DbImport'
import { NewData } from './NewData'
import { Relationships } from './Relationships'
import { RunProgress } from './RunProgress'
import { Tools } from './Tools'
import { setMode, setPalette, useMode, usePalette } from './mode'
import { PALETTES } from './palettes'
import { Storage } from './Storage'
import { Union } from './Union'
import { CountUp, DecryptedText } from './motion'
import { Figure } from './Figure'

const rowsText = (x: number) => Math.round(x).toLocaleString('en-IN')

export default function App() {
  const mode = useMode()
  const palette = usePalette()
  const swatches = (PALETTES.find((p) => p.id === palette) ?? PALETTES[0]).swatches  // the golden rule's four colours
  const [health, setHealth] = useState<Health | null | undefined>(undefined)  // undefined: still asking
  const [datasets, setDatasets] = useState<DatasetSummary[]>([])
  const [listed, setListed] = useState(false)  // the file list came back, so an empty one means a first run
  const [active, setActive] = useState<DatasetSummary | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [busy, setBusy] = useState(false)
  const [version, setVersion] = useState(0)  // bumped when new data replaces the dataset's rows
  const [error, setError] = useState<string | null>(null)
  const [view, setView] = useState<'dataset' | 'dashboard' | 'relationships' | 'union' | 'storage'>('dataset')

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null))
    api.datasets().then((ds) => { setDatasets(ds); setListed(true) }).catch(() => {})
  }, [])

  async function open(d: DatasetSummary) {
    setView('dataset')
    setActive(d)
    setError(null)
    setProfile(null)
    try {
      setProfile(await api.profile(d.id))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function onUpload(file: File | undefined) {
    if (!file) return
    setBusy(true)
    setError(null)
    try {
      const d = await api.upload(file)
      setDatasets((ds) => [d, ...ds])
      setActive(d)
      setProfile(d.profile)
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

  const nullChart = useMemo(() => {
    if (!profile || profile.stage) return null
    const cols = [...profile.columns].sort((a, b) => b.null_pct - a.null_pct)
    return {
      data: [{ type: 'bar', x: cols.map((c) => c.name), y: cols.map((c) => c.null_pct) }] as Plotly.Data[],
      layout: { title: { text: 'Missing values by column (%)' }, yaxis: { range: [0, 100], title: { text: '% missing' } } } as Partial<Plotly.Layout>,
      alt: `Bar chart of missing values per column. Highest: ${cols[0]?.name} at ${cols[0]?.null_pct.toFixed(1)}%.`,
    }
  }, [profile])

  return (
    <div className="app">
      <a className="skip" href="#main">Skip to the data card</a>
      <header>
        <TopNav label="Ciara" heading={<h1 aria-label="Ciara"><DecryptedText text="Ciara" /></h1>} endContent={<>
          <span className="status" role={health === undefined ? undefined : 'status'}>
            {health === undefined ? <Busy activity="startup" /> : <>
              <StatusDot variant={health?.db === 'ok' ? 'success' : 'error'} label={health ? 'Connected' : 'Offline'} />
              {health ? `API ok · DB ${health.db} · LLM ${health.llm_provider}` : 'API offline'}
            </>}
          </span>
          <span className="swatches" aria-hidden>{Object.values(swatches).map((c) => <i key={c} style={{ background: c }} />)}</span>
          <Selector label="Colour palette" isLabelHidden size="sm" variant="ghost" value={palette}
            options={PALETTES.map((p) => ({ value: p.id, label: p.name }))} onChange={(v) => v && setPalette(v)} />
          <Button size="sm" variant="ghost" label={mode === 'dark' ? 'Light mode' : 'Dark mode'} onClick={() => setMode(mode === 'dark' ? 'light' : 'dark')} />
        </>} />
      </header>

      <aside className="left" aria-label="Files">
        <SideNav topContent={<div className="intake">
          <FileInput label="Upload a file" mode="dropzone" accept=".csv,.tsv,.txt,.xlsx,.parquet,.json" value={null}
            isLoading={busy} description="CSV, TSV, Excel, Parquet or JSON" onChange={(f) => onUpload(Array.isArray(f) ? f[0] : f ?? undefined)} />
          {busy && <p className="working"><Busy activity="upload" /></p>}
          <DbImport onImported={(d) => { setDatasets((ds) => [d, ...ds]); setView('dataset'); setActive(d); setProfile(d.profile) }} />
        </div>}>
          <SideNavSection title="Files">
            {datasets.map((d) => (
              <SideNavItem key={d.id} label={d.filename} isSelected={view === 'dataset' && active?.id === d.id} onClick={() => open(d)}
                endContent={<small>{d.row_count?.toLocaleString('en-IN')} rows</small>} />
            ))}
          </SideNavSection>
          <SideNavSection title="Across files">
            <SideNavItem label="Dashboard" isSelected={view === 'dashboard'} onClick={() => setView('dashboard')} />
            <SideNavItem label="Relationships between files" isSelected={view === 'relationships'} onClick={() => setView('relationships')} />
            <SideNavItem label="Combine files" isSelected={view === 'union'} onClick={() => setView('union')} />
            <SideNavItem label="Storage clean-up" isSelected={view === 'storage'} onClick={() => setView('storage')} />
          </SideNavSection>
        </SideNav>
      </aside>

      <main className="centre" id="main" tabIndex={-1}>
        {view === 'relationships' && <Relationships />}
        {view === 'storage' && <Storage />}
        {view === 'dashboard' && <Dashboard />}
        {view === 'union' && <Union datasets={datasets} onCreated={(d) => { setDatasets((ds) => [d, ...ds]); open(d) }} />}
        {view === 'dataset' && error && <div className="failed"><Figure name="slip" /><Banner status="error" title="Could not read the file" description={error} collapsible={false} /></div>}
        {view === 'dataset' && !profile && !error && (active ? <p className="working"><Busy activity="upload" /></p>
          : listed && datasets.length === 0 ? (
            <section className="first-run" aria-labelledby="first-run">
              <Figure name="drawer" />
              <h2 id="first-run">Start with one sales file</h2>
              <p className="muted">Ciara builds its data card, cleans only what you approve, and ties every number in a report to the rows behind it.</p>
              <FileInput label="Upload your first file" mode="dropzone" accept=".csv,.tsv,.txt,.xlsx,.parquet,.json" value={null}
                isLoading={busy} description="CSV, TSV, Excel, Parquet or JSON" onChange={(f) => onUpload(Array.isArray(f) ? f[0] : f ?? undefined)} />
              <ol>
                <li>Check the data card</li>
                <li>Ask a question in plain words</li>
                <li>Export the report with its evidence</li>
              </ol>
            </section>
          ) : <EmptyState title="No file open" description="Upload a file to see its data card." headingLevel={2} icon={<Figure name="drawer" />} />)}
        {view === 'dataset' && profile?.stage && active && (
          <>
            <h2>{active.filename} · about {profile.row_count.toLocaleString('en-IN')} rows</h2>
            {profile.stage === 'preview'
              ? <>
                  <p className="muted">First look from the start of the file.</p>
                  {profile.run_id && <RunProgress key={profile.run_id} runId={profile.run_id} onEnd={() => fullCardReady(active.id)} />}
                </>
              : <Banner status="error" title="The full data card could not be built" description={profile.error?.message} collapsible={false} />}
            <Table>
              <caption>First rows</caption>
              <TableHeader><Tr>{profile.columns.map((c) => <Th key={c.name}>{c.name} <small className="muted">{typeText(c.physical_type)}</small></Th>)}</Tr></TableHeader>
              <TableBody>
                {profile.preview.map((r, i) => <Tr key={i}>{profile.columns.map((c) => <Td key={c.name}>{cellText(r[c.name], c.unit)}</Td>)}</Tr>)}
              </TableBody>
            </Table>
          </>
        )}
        {view === 'dataset' && profile && !profile.stage && active && (
          <>
            <h2>{active.filename} · <CountUp value={profile.row_count} format={rowsText} /> rows</h2>
            {profile.workbook && (
              <p className="muted">
                Table {profile.table_id} of {profile.workbook.tables.length} found:{' '}
                {profile.workbook.tables.map((t) => `${t.id}${t.hidden ? ' (hidden)' : ''}`).join(' · ')}
              </p>
            )}
            <Cleaning key={`${active.id}:${version}`} datasetId={active.id} profile={profile} onProfile={setProfile} />
            <NewData key={'n' + active.id} datasetId={active.id} onProfile={(p) => {
              setProfile(p)
              setVersion((v) => v + 1)
              setDatasets((ds) => ds.map((d) => (d.id === active.id ? { ...d, row_count: p.row_count } : d)))
            }} />
            {profile.candidate_metrics.length > 0 && (
              <div className="metrics">
                <h3>Suggested metrics <small>(working definitions, not certified)</small></h3>
                <ul>
                  {profile.candidate_metrics.map((m) => (
                    <li key={m.id}><b>{m.name}</b> = <code>{m.formula}</code> <small className="muted">{m.rationale}</small></li>
                  ))}
                </ul>
              </div>
            )}
            {nullChart && (profile.columns.some((c) => c.null_pct > 0) ? <Chart {...nullChart} /> : <p className="muted">No missing values in any column.</p>)}
            <Table>
              <caption>Column profile</caption>
              <TableHeader><Tr><Th>Column</Th><Th>Meaning</Th><Th>Role</Th><Th>Type</Th><Th>% missing</Th><Th>Distinct</Th><Th>Min</Th><Th>Median</Th><Th>Max</Th></Tr></TableHeader>
              <TableBody>
                {profile.columns.map((c) => (
                  <Tr key={c.name}>
                    <Td>{c.name}{profile.masked_columns?.includes(c.name) && <Badge variant="purple" label="Masked" />}</Td>
                    <Td><span title={c.evidence.join('; ')}>{c.semantic_type.replace('_', ' ')}{c.unit ? ` (${c.unit})` : ''}</span></Td>
                    <Td>
                      {c.role.replace('_', ' ')}
                      {c.needs_confirmation && <> <Badge variant="warning" label="check this" /></>}
                    </Td>
                    <Td>{typeText(c.physical_type)}</Td><Td className="n">{c.null_pct.toFixed(1)}</Td>
                    <Td className="n">{c.distinct.toLocaleString('en-IN')}</Td><Td className="n">{cellText(c.min, c.unit)}</Td><Td className="n">{cellText(c.q50, c.unit)}</Td><Td className="n">{cellText(c.max, c.unit)}</Td>
                  </Tr>
                ))}
              </TableBody>
            </Table>
            {!!profile.masked_columns?.length && <p className="muted">Masked: personal data. Values stay hidden here and are never sent to a cloud model.</p>}
            <Tools key={'t' + profile.reader.read_path} datasetId={active.id} profile={profile} />
            <Ask key={profile.reader.read_path} datasetId={active.id} suggestions={profile.candidate_questions} />
          </>
        )}
      </main>

      <aside className="right" aria-label="Context">
        <h3>Context</h3>
        <p className="muted">Definitions, filters, warnings and evidence will appear here.</p>
      </aside>
    </div>
  )
}
