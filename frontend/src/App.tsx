import { useEffect, useMemo, useState } from 'react'
import { api, type DatasetSummary, type Health, type Profile } from './api'
import { ThinkingOrb } from 'thinking-orbs'
import { Ask } from './Ask'
import { Chart } from './Chart'

export default function App() {
  const [health, setHealth] = useState<Health | null>(null)
  const [datasets, setDatasets] = useState<DatasetSummary[]>([])
  const [active, setActive] = useState<DatasetSummary | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null))
    api.datasets().then(setDatasets).catch(() => {})
  }, [])

  async function open(d: DatasetSummary) {
    setActive(d)
    setError(null)
    setProfile(await api.profile(d.id))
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

  const nullChart = useMemo(() => {
    if (!profile) return null
    const cols = [...profile.columns].sort((a, b) => b.null_pct - a.null_pct)
    return {
      data: [{ type: 'bar', x: cols.map((c) => c.name), y: cols.map((c) => c.null_pct), marker: { color: '#d4a24c' } }] as Plotly.Data[],
      layout: { title: { text: 'Missing values by column (%)' }, yaxis: { range: [0, 100], title: { text: '% missing' } } } as Partial<Plotly.Layout>,
      alt: `Bar chart of missing values per column. Highest: ${cols[0]?.name} at ${cols[0]?.null_pct.toFixed(1)}%.`,
    }
  }, [profile])

  return (
    <div className="app">
      <header>
        <h1>Ciara</h1>
        <span className={`status ${health?.db === 'ok' ? 'ok' : 'bad'}`}>
          {health ? `API ok · DB ${health.db} · LLM ${health.llm_provider}` : 'API offline'}
        </span>
      </header>

      <aside className="left" aria-label="Files">
        <label className="upload">
          {busy ? <><ThinkingOrb state="searching" size={20} theme="light" aria-label="Profiling file" /> Profiling…</> : 'Upload CSV / XLSX'}
          <input type="file" accept=".csv,.tsv,.txt,.xlsx,.parquet,.json" disabled={busy} onChange={(e) => onUpload(e.target.files?.[0])} />
        </label>
        <ul>
          {datasets.map((d) => (
            <li key={d.id}>
              <button className={active?.id === d.id ? 'active' : ''} onClick={() => open(d)}>
                {d.filename} <small>{d.row_count?.toLocaleString('en-IN')} rows</small>
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <main className="centre">
        {error && <p className="error" role="alert">{error}</p>}
        {!profile && !error && <p className="empty">Upload a file to see its data card.</p>}
        {profile && active && (
          <>
            <h2>{active.filename} · {profile.row_count.toLocaleString('en-IN')} rows</h2>
            {nullChart && <Chart {...nullChart} />}
            <table>
              <caption>Column profile</caption>
              <thead><tr><th>Column</th><th>Type</th><th>% missing</th><th>Distinct</th><th>Min</th><th>Median</th><th>Max</th></tr></thead>
              <tbody>
                {profile.columns.map((c) => (
                  <tr key={c.name}>
                    <td>{c.name}</td><td>{c.physical_type}</td><td>{c.null_pct.toFixed(1)}</td>
                    <td>{c.approx_distinct.toLocaleString('en-IN')}</td><td>{c.min ?? '—'}</td><td>{c.q50 ?? '—'}</td><td>{c.max ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Ask key={active.id} datasetId={active.id} />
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
