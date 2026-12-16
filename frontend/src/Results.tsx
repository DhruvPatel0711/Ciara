import type { Analysis, CohortRun, CompareRun, DecompositionRun, Planner, ReportRun, Run, SqlRun } from './api'
import { useState } from 'react'
import { api } from './api'
import { Busy } from './Busy'
import { Chart } from './Chart'

const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
const num = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })
const METHOD: Record<string, string> = {
  welch_t: 'Welch t-test', mann_whitney: 'Mann–Whitney U', welch_anova: 'Welch ANOVA', kruskal_wallis: 'Kruskal–Wallis',
  chi_square: 'Chi-square', correlation: 'Correlation (Pearson + Spearman)', student_t: 'Student t-test', one_way_anova: 'one-way ANOVA', ols: 'regression',
}
const pct = new Intl.NumberFormat('en-IN', { style: 'percent', maximumFractionDigits: 1 })
const signed = (x: number) => (x > 0 ? '+' : '') + inr.format(x)
const p = (x: number) => (x < 0.001 ? '< 0.001' : x.toFixed(3))

export function PlannerBadge({ planner }: { planner: Planner }) {
  if (!planner) return null
  const e = planner.envelope
  return (
    <p className="planner" title={`Columns sent: ${e.sent.columns.join(', ')}`}>
      Planned by AI ({e.provider} · {e.model}) · sent column names and statistics only, no cell values
    </p>
  )
}

function Warnings({ items }: { items: { code: string; message: string }[] }) {
  if (!items.length) return null
  return <ul className="warnings">{items.map((w) => <li key={w.code + w.message}><code>{w.code}</code> {w.message}</li>)}</ul>
}

function Exports({ url, errors }: { url: string | null; errors: { code: string }[] }) {
  if (!url) return <p className="error">Report blocked: {errors.map((e) => e.code).join(', ') || 'checks did not pass'}</p>
  const base = url.replace(/\.html$/, '')
  return (
    <p className="exports">
      <a className="report" href={url} target="_blank" rel="noreferrer">Open HTML report</a>
      <a className="report" href={`${base}.pdf`} download>Download PDF</a>
      <a className="report" href={`${base}.xlsx`} download>Download Excel</a>
      <a className="report" href={`${base}.docx`} download>Download Word</a>
    </p>
  )
}

function AggregateView({ run }: { run: Analysis }) {
  const metricId = run.result.metadata.metric_id
  const group = run.result.columns[0]
  const change = run.result.metadata.pct_change  // period change: % of the current period against each earlier one
  const forecast = run.result.metadata.model != null  // A2: history rows, then forecast rows with a 95% range
  return (
    <>
      <p className="answer">{run.sentence}</p>
      <Warnings items={run.warnings ?? []} />
      <table>
        <caption>{run.chart.spec.title}</caption>
        <thead><tr><th>{group}</th><th className="n">{run.result.metadata.metric} (₹)</th>{change && <th className="n">Current vs this period</th>}
          {forecast && <th className="n">95% range</th>}<th className="n">Rows</th></tr></thead>
        <tbody>
          {run.result.rows.map((r) => (
            <tr key={String(r[group])}>
              <td>{r[group]}{r.kind === 'forecast' ? ' (forecast)' : ''}</td><td className="n">{r[metricId] === null ? '—' : inr.format(Number(r[metricId]))}</td>
              {change && <td className="n">{r.key === 'current' || change[String(r.key)] == null ? '—' : pct.format(change[String(r.key)]!)}</td>}
              {forecast && <td className="n">{r.lo == null ? '—' : `${inr.format(Number(r.lo))} to ${inr.format(Number(r.hi))}`}</td>}
              <td className="n">{r.row_count == null ? '—' : Number(r.row_count).toLocaleString('en-IN')}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <Chart data={run.chart.figure.data} layout={run.chart.figure.layout} alt={run.chart.spec.alt_text} />
      <ul className="checks">
        {Object.entries(run.checks).map(([k, ok]) => <li key={k} className={ok ? 'ok' : 'bad'}>{ok ? '✓' : '✗'} {k}</li>)}
      </ul>
      <ul className="muted">{run.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
      <Exports url={run.report_url} errors={run.errors} />
    </>
  )
}

function CompareView({ run }: { run: CompareRun }) {
  const r = run.result
  const e = r.effect
  const groupKey = r.describe?.[0] ? Object.keys(r.describe[0]).find((k) => !['n', 'mean', 'sd', 'median', 'q1', 'q3'].includes(k)) : undefined
  return (
    <>
      <p className="answer">{run.sentence}</p>
      {run.chart && <Chart data={run.chart.figure.data} layout={run.chart.figure.layout} alt={run.chart.spec.alt_text} />}
      <details className="stats-detail" open>
        <summary>How this was tested</summary>
        <p>
          Method: <b>{METHOD[run.method] ?? run.method}</b>
          {run.rejected.map((x) => <span key={x.method} className="muted"> · not {METHOD[x.method] ?? x.method}: {x.why}</span>)}
        </p>
        <table>
          <tbody>
            <tr><th>Rows used</th><td className="n">{r.n.toLocaleString('en-IN')}{r.n_dropped_missing_or_suppressed ? ` (${r.n_dropped_missing_or_suppressed.toLocaleString('en-IN')} left out)` : ''}{r.sampled ? ' · sampled' : ''}</td></tr>
            <tr><th>Effect ({e.kind.replace('_', ' ')})</th><td className="n">{e.value === null ? '—' : num.format(e.value)}{e.ci_low !== undefined && ` (95% CI ${num.format(e.ci_low)} to ${num.format(e.ci_high!)})`}</td></tr>
            {e.standardized && <tr><th>{e.standardized.name.replace('_', ' ')}</th><td className="n">{e.standardized.value === null ? '—' : e.standardized.value.toFixed(2)}</td></tr>}
            <tr><th>{r.test.name}</th><td className="n">p {p(r.test.p)}</td></tr>
          </tbody>
        </table>
        {r.describe && groupKey && (
          <table>
            <caption>By group</caption>
            <thead><tr><th>{groupKey}</th><th className="n">n</th><th className="n">Median</th><th className="n">Mean</th><th className="n">Q1–Q3</th></tr></thead>
            <tbody>
              {r.describe.map((d) => (
                <tr key={String(d[groupKey])}>
                  <td>{d[groupKey]}</td><td className="n">{Number(d.n).toLocaleString('en-IN')}</td><td className="n">{num.format(Number(d.median))}</td>
                  <td className="n">{num.format(Number(d.mean))}</td><td className="n">{num.format(Number(d.q1))}–{num.format(Number(d.q3))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {r.srm && (
          <p className="ok">✓ Groups split as designed (sample-ratio check p {p(r.srm.p)}: {Object.entries(r.srm.observed).map(([g, n]) => `${g} ${n.toLocaleString('en-IN')} vs ${Math.round(r.srm!.expected[g]).toLocaleString('en-IN')} expected`).join(', ')})</p>
        )}
        {r.segments && r.segments.length > 0 && (
          <table>
            <caption>Within each segment</caption>
            <thead><tr><th>Segment</th><th className="n">Mean {r.segments[0].a}</th><th className="n">Mean {r.segments[0].b}</th><th className="n">Difference</th><th className="n">n</th></tr></thead>
            <tbody>
              {r.segments.map((x) => (
                <tr key={x.segment}>
                  <td>{x.segment}</td><td className="n">{num.format(x.mean_a)}</td><td className="n">{num.format(x.mean_b)}</td>
                  <td className="n">{num.format(x.difference)}</td><td className="n">{x.n.toLocaleString('en-IN')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {r.posthoc && r.posthoc.length > 0 && (
          <table>
            <caption>Pairwise comparisons (Holm-adjusted)</caption>
            <tbody>{r.posthoc.map((x) => <tr key={x.a + x.b}><td>{x.a} vs {x.b}</td><td className="n">p {p(x.p)} → adjusted {p(x.p_adjusted)}</td></tr>)}</tbody>
          </table>
        )}
      </details>
      <Warnings items={[...run.warnings, ...run.errors]} />
      <Exports url={run.report_url} errors={run.errors} />
    </>
  )
}

function SqlView({ run }: { run: SqlRun }) {
  const r = run.result
  return (
    <>
      <Warnings items={run.warnings} />
      <table>
        <thead><tr>{r.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>
          {r.rows.map((row, i) => (
            <tr key={i}>{r.columns.map((c) => <td key={c} className={typeof row[c] === 'number' ? 'n' : ''}>{typeof row[c] === 'number' ? num.format(row[c] as number) : (row[c] ?? '—')}</td>)}</tr>
          ))}
        </tbody>
      </table>
      {r.truncated && <p className="muted">Showing the first {r.rows.length.toLocaleString('en-IN')} rows.</p>}
      <details><summary>SQL</summary><pre className="sql">{r.sql}</pre></details>
    </>
  )
}

function CohortView({ run }: { run: CohortRun }) {
  const r = run.result
  const months = r.columns.filter((c) => c.startsWith('month_'))
  return (
    <>
      <p className="answer">Share of each monthly cohort still buying in each later month.</p>
      <p className="muted">{r.total_customers.toLocaleString('en-IN')} customers · data to {r.last_month}</p>
      <div className="scroll" tabIndex={0} role="region" aria-label="Retention by cohort, scrolls sideways">
        <table>
          <caption>Retention by cohort (share of the cohort active)</caption>
          <thead><tr><th>Cohort</th><th className="n">Customers</th>{months.map((m) => <th key={m} className="n">Month {m.slice(6)}</th>)}</tr></thead>
          <tbody>
            {r.rows.map((row) => (
              <tr key={row.cohort}>
                <td>{row.cohort}</td><td className="n">{Number(row.customers).toLocaleString('en-IN')}</td>
                {months.map((m) => <td key={m} className="n">{row[m] === undefined ? '' : pct.format(Number(row[m]))}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <table>
        <caption>Pooled retention (customers at risk only)</caption>
        <thead><tr><th>Month</th><th className="n">At risk</th><th className="n">Active</th><th className="n">Retention</th></tr></thead>
        <tbody>
          {r.pooled.map((x) => (
            <tr key={x.month}><td>{x.month}</td><td className="n">{x.at_risk.toLocaleString('en-IN')}</td><td className="n">{x.active.toLocaleString('en-IN')}</td><td className="n">{pct.format(x.retention)}</td></tr>
          ))}
        </tbody>
      </table>
      <details className="stats-detail"><summary>How this was calculated</summary><p>{r.method}</p></details>
      <ul className="checks">
        <li className="ok">✓ retention shown only for months inside the data</li>
        <li className="ok">✓ pooled rate divides by customers at risk</li>
      </ul>
      <Exports url={run.report_url} errors={[]} />
    </>
  )
}

const EFFECTS = ['volume', 'price', 'new', 'lost'] as const

function DecompositionView({ run }: { run: DecompositionRun }) {
  const r = run.result
  const t = r.totals
  return (
    <>
      <p className="answer">The change between the two periods splits into volume, price, new and lost items; the parts add up to the total change exactly.</p>
      <table>
        <caption>Bridge from base to current</caption>
        <tbody>
          <tr><th>Base period</th><td className="n">{inr.format(t.base)}</td></tr>
          {EFFECTS.map((k) => <tr key={k}><th>{k[0].toUpperCase() + k.slice(1)}</th><td className="n">{signed(t[k])}</td></tr>)}
          <tr><th>Current period</th><td className="n">{inr.format(t.current)}</td></tr>
          <tr><th>Total change</th><td className="n">{signed(t.change)}</td></tr>
        </tbody>
      </table>
      <div className="scroll" tabIndex={0} role="region" aria-label="By item, scrolls sideways">
        <table>
          <caption>By item</caption>
          <thead><tr><th>Item</th><th className="n">Base</th><th className="n">Current</th>{EFFECTS.map((k) => <th key={k} className="n">{k[0].toUpperCase() + k.slice(1)}</th>)}<th className="n">Change</th></tr></thead>
          <tbody>
            {r.rows.map((x) => (
              <tr key={x.item}>
                <td>{x.item}</td><td className="n">{inr.format(x.revenue_base)}</td><td className="n">{inr.format(x.revenue_current)}</td>
                {EFFECTS.map((k) => <td key={k} className="n">{signed(x[k])}</td>)}<td className="n">{signed(x.change)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <details className="stats-detail"><summary>How this was calculated</summary><p>{r.method}</p></details>
      <ul className="checks"><li className={r.reconciled ? 'ok' : 'bad'}>{r.reconciled ? '✓' : '✗'} volume + price + new + lost equals the total change</li></ul>
      <Exports url={run.report_url} errors={[]} />
    </>
  )
}

function cell(v: string | number | null | undefined, style: string) {
  if (v === null || v === undefined) return '—'
  if (typeof v !== 'number') return v
  return style === 'inr' ? inr.format(v) : style === 'pct' ? pct.format(v) : num.format(v)
}

/** A3 tools: every number is in an engine table; the sentence holds none. */
function ReportView({ run }: { run: ReportRun }) {
  const r = run.report
  return (
    <>
      <p className="answer">{r.sentence}</p>
      <p className="muted">{r.scope}</p>
      <Warnings items={run.warnings} />
      {r.tables.map((t) => (
        <div key={t.caption} className="scroll" tabIndex={0} role="region" aria-label={`${t.caption}, scrolls sideways`}>
          <table>
            <caption>{t.caption}</caption>
            <thead><tr>{t.columns.map((c) => <th key={c.key} className={c.style === 'text' ? undefined : 'n'}>{c.label}</th>)}</tr></thead>
            <tbody>{t.rows.map((row, i) => <tr key={i}>{t.columns.map((c) => <td key={c.key} className={c.style === 'text' ? undefined : 'n'}>{cell(row[c.key], c.style)}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ))}
      <details className="stats-detail"><summary>How this was calculated</summary>{r.method.lines.map((l) => <p key={l}>{l}</p>)}<ul>{r.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></details>
      <ul className="checks">{Object.entries(r.checks).map(([k, ok]) => <li key={k} className={ok ? 'ok' : 'bad'}>{ok ? '✓' : '✗'} {k}</li>)}</ul>
      <Exports url={run.report_url} errors={[]} />
    </>
  )
}

/** Pin a finished run to the dashboard; the server re-runs it once and refuses it if it cannot replay. */
function Pin({ runId }: { runId: string }) {
  const [state, setState] = useState<'idle' | 'busy' | 'pinned'>('idle')
  const [error, setError] = useState<string | null>(null)
  async function pin() {
    setState('busy')
    setError(null)
    try {
      await api.pin(runId)
      setState('pinned')
    } catch (e) {
      setError((e as Error).message)
      setState('idle')
    }
  }
  return (
    <p className="pin">
      <button type="button" disabled={state !== 'idle'} onClick={pin}>{state === 'pinned' ? 'Pinned to dashboard' : state === 'busy' ? <Busy activity="pin" inline /> : 'Pin to dashboard'}</button>
      {error && <span className="error" role="alert"> {error}</span>}
    </p>
  )
}

export function Result({ run }: { run: Run }) {
  const blocked = 'errors' in run && run.errors.length > 0
  return (
    <div className="result">
      <PlannerBadge planner={run.planner ?? null} />
      {!blocked && run.kind !== 'report' && <Pin key={run.run_id} runId={run.run_id} />}
      {run.kind === 'compare' ? <CompareView run={run} /> : run.kind === 'sql' ? <SqlView run={run} />
        : run.kind === 'cohort' ? <CohortView run={run} /> : run.kind === 'decomposition' ? <DecompositionView run={run} />
        : run.kind === 'report' ? <ReportView run={run} /> : <AggregateView run={run} />}
    </div>
  )
}
