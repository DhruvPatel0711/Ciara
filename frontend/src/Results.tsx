import type { Analysis, CohortRun, CompareRun, DecompositionRun, Guard, Planner, ReportRun, Run, SqlRun } from './api'
import { useState } from 'react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { CodeBlock } from '@astryxdesign/core/CodeBlock'
import { Collapsible } from '@astryxdesign/core/Collapsible'
import { Table, TableBody, TableCell as Td, TableHeader, TableHeaderCell as Th, TableRow as Tr } from '@astryxdesign/core/Table'
import { api } from './api'
import { Busy } from './Busy'
import { Chart } from './Chart'
import { Reveal } from './motion'

const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
const num = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })
const METHOD: Record<string, string> = {
  welch_t: 'Welch t-test', mann_whitney: 'Mann–Whitney U', welch_anova: 'Welch ANOVA', kruskal_wallis: 'Kruskal–Wallis',
  chi_square: 'Chi-square', correlation: 'Correlation (Pearson + Spearman)', student_t: 'Student t-test', one_way_anova: 'one-way ANOVA', ols: 'regression',
}
// standardized effect sizes in plain words; the scale tells the reader how big "big" is
const SIZE: Record<string, string> = { cohen_d: 'Size of the gap in standard deviations', rank_biserial: 'Size of the gap, from −1 to 1' }
const pct = new Intl.NumberFormat('en-IN', { style: 'percent', maximumFractionDigits: 1 })
const signed = (x: number) => (x > 0 ? '+' : '') + inr.format(x)
const p = (x: number) => (x < 0.001 ? '< 0.001' : x.toFixed(3))
const P_WORDS = 'Chance of a gap this big if the groups were the same'
// what to do next, by blocking code; the §UX contract wants a recovery action next to every code
const RECOVER: Record<string, string> = {
  CLAIM_EVIDENCE_MISMATCH: 'A number in the answer has no matching cell in the result. Ask again in other words; the export opens once every number is bound.',
}

export function PlannerBadge({ planner }: { planner: Planner }) {
  if (!planner) return null
  const e = planner.envelope
  return (
    <p className="planner" title={`Columns sent: ${e.sent.columns.join(', ')}`}>
      Planned by AI ({e.provider} · {e.model}) · sent column names and statistics only, no cell values
    </p>
  )
}

function Warnings({ items }: { items: Guard[] }) {
  if (!items.length) return null
  return (
    <Banner status="warning" collapsible={false} title={`${items.length} thing${items.length === 1 ? '' : 's'} to check before you use this`}>
      <ul className="plain warning-list">{items.map((w) => <li key={w.code + w.message}><code>{w.code}</code> {w.message}</li>)}</ul>
    </Banner>
  )
}

function Checks({ items }: { items: [string, boolean][] }) {
  return <ul className="checks" aria-label="Checks">{items.map(([k, ok]) => <li key={k} className={ok ? 'ok' : 'bad'}>{ok ? '✓' : '✗'} {k}</li>)}</ul>
}

function Exports({ url, errors }: { url: string | null; errors: Guard[] }) {
  if (!url) {
    return (
      <Banner status="error" collapsible={false} title="Report blocked">
        {errors.length
          ? <ul className="plain warning-list">{errors.map((e) => <li key={e.code + e.message}><code>{e.code}</code> {e.message}. {RECOVER[e.code] ?? 'Fix this, then ask again.'}</li>)}</ul>
          : 'Some checks did not pass, so there is nothing to export. Ask again in other words.'}
      </Banner>
    )
  }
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

/** A table that scrolls sideways on its own when it is wider than the pane. */
function Wide({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="scroll" tabIndex={0} role="region" aria-label={`${label}, scrolls sideways`}>{children}</div>
}

function Method({ title = 'How this was calculated', open, children }: { title?: string; open?: boolean; children: React.ReactNode }) {
  return <Collapsible className="stats-detail" trigger={title} defaultIsOpen={open}><div className="stack">{children}</div></Collapsible>
}

function AggregateView({ run }: { run: Analysis }) {
  const metricId = run.result.metadata.metric_id
  const group = run.result.columns[0]
  const change = run.result.metadata.pct_change  // period change: % of the current period against each earlier one
  const forecast = run.result.metadata.model != null  // A2: history rows, then forecast rows with a 95% range
  return (
    <>
      <p className="answer"><Reveal text={run.sentence} /></p>
      <Warnings items={run.warnings ?? []} />
      <Table>
        <caption>{run.chart.spec.title}</caption>
        <TableHeader><Tr><Th>{group}</Th><Th className="n">{run.result.metadata.metric} (₹)</Th>{change && <Th className="n">Current vs this period</Th>}
          {forecast && <Th className="n">95% range</Th>}<Th className="n">Rows</Th></Tr></TableHeader>
        <TableBody>
          {run.result.rows.map((r) => (
            <Tr key={String(r[group])}>
              <Td>{r[group]}{r.kind === 'forecast' ? ' (forecast)' : ''}</Td><Td className="n">{r[metricId] === null ? '—' : inr.format(Number(r[metricId]))}</Td>
              {change && <Td className="n">{r.key === 'current' || change[String(r.key)] == null ? '—' : pct.format(change[String(r.key)]!)}</Td>}
              {forecast && <Td className="n">{r.lo == null ? '—' : `${inr.format(Number(r.lo))} to ${inr.format(Number(r.hi))}`}</Td>}
              <Td className="n">{r.row_count == null ? '—' : Number(r.row_count).toLocaleString('en-IN')}</Td>
            </Tr>
          ))}
        </TableBody>
      </Table>
      <Chart data={run.chart.figure.data} layout={run.chart.figure.layout} alt={run.chart.spec.alt_text} />
      <Checks items={Object.entries(run.checks)} />
      {run.assumptions.length > 0 && <ul className="muted">{run.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>}
      <Exports url={run.report_url} errors={run.errors} />
    </>
  )
}

function CompareView({ run }: { run: CompareRun }) {
  const r = run.result
  const e = r.effect
  const money = run.unit === 'INR' ? inr : num  // ₹ only when the outcome is money
  const groupKey = r.describe?.[0] ? Object.keys(r.describe[0]).find((k) => !['n', 'mean', 'sd', 'median', 'q1', 'q3'].includes(k)) : undefined
  return (
    <>
      <p className="answer"><Reveal text={run.sentence} /></p>
      {run.chart && <Chart data={run.chart.figure.data} layout={run.chart.figure.layout} alt={run.chart.spec.alt_text} />}
      <Method title="How this was tested" open>
        <p>
          Method: <b>{METHOD[run.method] ?? run.method}</b>
          {run.rejected.map((x) => <span key={x.method} className="muted"> · not {METHOD[x.method] ?? x.method}: {x.why}</span>)}
        </p>
        <Table>
          <caption>Test result</caption>
          <TableBody>
            <Tr><Th scope="row">Rows used</Th><Td className="n">{r.n.toLocaleString('en-IN')}{r.n_dropped_missing_or_suppressed ? ` (${r.n_dropped_missing_or_suppressed.toLocaleString('en-IN')} left out)` : ''}{r.sampled ? ' · sampled' : ''}</Td></Tr>
            <Tr><Th scope="row">Gap ({e.kind.replace(/_/g, ' ')})</Th><Td className="n">{e.value === null ? '—' : money.format(e.value)}{e.ci_low !== undefined && ` (95% range ${money.format(e.ci_low)} to ${money.format(e.ci_high!)})`}</Td></Tr>
            {e.standardized && <Tr><Th scope="row">{SIZE[e.standardized.name] ?? e.standardized.name.replace(/_/g, ' ')}</Th><Td className="n">{e.standardized.value === null ? '—' : e.standardized.value.toFixed(2)}</Td></Tr>}
            <Tr><Th scope="row">{P_WORDS} ({r.test.name} p-value)</Th><Td className="n">{p(r.test.p)}</Td></Tr>
          </TableBody>
        </Table>
        {r.describe && groupKey && (
          <Table>
            <caption>By group</caption>
            <TableHeader><Tr><Th>{groupKey}</Th><Th className="n">Rows</Th><Th className="n">Median</Th><Th className="n">Mean</Th><Th className="n">Middle half (Q1–Q3)</Th></Tr></TableHeader>
            <TableBody>
              {r.describe.map((d) => (
                <Tr key={String(d[groupKey])}>
                  <Td>{d[groupKey]}</Td><Td className="n">{Number(d.n).toLocaleString('en-IN')}</Td><Td className="n">{money.format(Number(d.median))}</Td>
                  <Td className="n">{money.format(Number(d.mean))}</Td><Td className="n">{money.format(Number(d.q1))}–{money.format(Number(d.q3))}</Td>
                </Tr>
              ))}
            </TableBody>
          </Table>
        )}
        {r.srm && (
          <p className="ok">✓ Groups split as designed (sample-ratio check, p-value {p(r.srm.p)}: {Object.entries(r.srm.observed).map(([g, n]) => `${g} ${n.toLocaleString('en-IN')} vs ${Math.round(r.srm!.expected[g]).toLocaleString('en-IN')} expected`).join(', ')})</p>
        )}
        {r.segments && r.segments.length > 0 && (
          <Table>
            <caption>Within each segment</caption>
            <TableHeader><Tr><Th>Segment</Th><Th className="n">Mean {r.segments[0].a}</Th><Th className="n">Mean {r.segments[0].b}</Th><Th className="n">Difference</Th><Th className="n">Rows</Th></Tr></TableHeader>
            <TableBody>
              {r.segments.map((x) => (
                <Tr key={x.segment}>
                  <Td>{x.segment}</Td><Td className="n">{money.format(x.mean_a)}</Td><Td className="n">{money.format(x.mean_b)}</Td>
                  <Td className="n">{money.format(x.difference)}</Td><Td className="n">{x.n.toLocaleString('en-IN')}</Td>
                </Tr>
              ))}
            </TableBody>
          </Table>
        )}
        {r.posthoc && r.posthoc.length > 0 && (
          <Table>
            <caption>Pairwise comparisons (p-values, Holm-adjusted)</caption>
            <TableBody>{r.posthoc.map((x) => <Tr key={x.a + x.b}><Td>{x.a} vs {x.b}</Td><Td className="n">{p(x.p)} → adjusted {p(x.p_adjusted)}</Td></Tr>)}</TableBody>
          </Table>
        )}
      </Method>
      <Warnings items={run.warnings} />
      <Exports url={run.report_url} errors={run.errors} />
    </>
  )
}

function SqlView({ run }: { run: SqlRun }) {
  const r = run.result
  return (
    <>
      <Warnings items={run.warnings} />
      <Wide label="Query result">
        <Table>
          <caption>Query result</caption>
          <TableHeader><Tr>{r.columns.map((c) => <Th key={c}>{c}</Th>)}</Tr></TableHeader>
          <TableBody>
            {r.rows.map((row, i) => (
              <Tr key={i}>{r.columns.map((c) => <Td key={c} className={typeof row[c] === 'number' ? 'n' : undefined}>{typeof row[c] === 'number' ? num.format(row[c] as number) : (row[c] ?? '—')}</Td>)}</Tr>
            ))}
          </TableBody>
        </Table>
      </Wide>
      {r.truncated && <p className="muted">Showing the first {r.rows.length.toLocaleString('en-IN')} rows.</p>}
      <Method title="SQL"><CodeBlock code={r.sql} language="sql" isWrapped width="100%" hasLanguageLabel={false} /></Method>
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
      <Wide label="Retention by cohort">
        <Table>
          <caption>Retention by cohort (share of the cohort active)</caption>
          <TableHeader><Tr><Th>Cohort</Th><Th className="n">Customers</Th>{months.map((m) => <Th key={m} className="n">Month {m.slice(6)}</Th>)}</Tr></TableHeader>
          <TableBody>
            {r.rows.map((row) => (
              <Tr key={row.cohort}>
                <Td>{row.cohort}</Td><Td className="n">{Number(row.customers).toLocaleString('en-IN')}</Td>
                {months.map((m) => <Td key={m} className="n">{row[m] === undefined ? '' : pct.format(Number(row[m]))}</Td>)}
              </Tr>
            ))}
          </TableBody>
        </Table>
      </Wide>
      <Table>
        <caption>Pooled retention (customers at risk only)</caption>
        <TableHeader><Tr><Th>Month</Th><Th className="n">At risk</Th><Th className="n">Active</Th><Th className="n">Retention</Th></Tr></TableHeader>
        <TableBody>
          {r.pooled.map((x) => (
            <Tr key={x.month}><Td>{x.month}</Td><Td className="n">{x.at_risk.toLocaleString('en-IN')}</Td><Td className="n">{x.active.toLocaleString('en-IN')}</Td><Td className="n">{pct.format(x.retention)}</Td></Tr>
          ))}
        </TableBody>
      </Table>
      <Method><p>{r.method}</p></Method>
      <Checks items={[['retention shown only for months inside the data', true], ['pooled rate divides by customers at risk', true]]} />
      <Exports url={run.report_url} errors={[]} />
    </>
  )
}

const EFFECTS = ['volume', 'price', 'new', 'lost'] as const
const cap = (k: string) => k[0].toUpperCase() + k.slice(1)

function DecompositionView({ run }: { run: DecompositionRun }) {
  const r = run.result
  const t = r.totals
  return (
    <>
      <p className="answer">The change between the two periods splits into volume, price, new and lost items; the parts add up to the total change exactly.</p>
      <Table>
        <caption>Bridge from base to current</caption>
        <TableBody>
          <Tr><Th scope="row">Base period</Th><Td className="n">{inr.format(t.base)}</Td></Tr>
          {EFFECTS.map((k) => <Tr key={k}><Th scope="row">{cap(k)}</Th><Td className="n">{signed(t[k])}</Td></Tr>)}
          <Tr><Th scope="row">Current period</Th><Td className="n">{inr.format(t.current)}</Td></Tr>
          <Tr><Th scope="row">Total change</Th><Td className="n">{signed(t.change)}</Td></Tr>
        </TableBody>
      </Table>
      <Wide label="By item">
        <Table>
          <caption>By item</caption>
          <TableHeader><Tr><Th>Item</Th><Th className="n">Base</Th><Th className="n">Current</Th>{EFFECTS.map((k) => <Th key={k} className="n">{cap(k)}</Th>)}<Th className="n">Change</Th></Tr></TableHeader>
          <TableBody>
            {r.rows.map((x) => (
              <Tr key={x.item}>
                <Td>{x.item}</Td><Td className="n">{inr.format(x.revenue_base)}</Td><Td className="n">{inr.format(x.revenue_current)}</Td>
                {EFFECTS.map((k) => <Td key={k} className="n">{signed(x[k])}</Td>)}<Td className="n">{signed(x.change)}</Td>
              </Tr>
            ))}
          </TableBody>
        </Table>
      </Wide>
      <Method><p>{r.method}</p></Method>
      <Checks items={[['volume + price + new + lost equals the total change', r.reconciled]]} />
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
      <p className="answer"><Reveal text={r.sentence} /></p>
      <p className="muted">{r.scope}</p>
      <Warnings items={run.warnings} />
      {r.tables.map((t) => (
        <Wide key={t.caption} label={t.caption}>
          <Table>
            <caption>{t.caption}</caption>
            <TableHeader><Tr>{t.columns.map((c) => <Th key={c.key} className={c.style === 'text' ? undefined : 'n'}>{c.label}</Th>)}</Tr></TableHeader>
            <TableBody>{t.rows.map((row, i) => <Tr key={i}>{t.columns.map((c) => <Td key={c.key} className={c.style === 'text' ? undefined : 'n'}>{cell(row[c.key], c.style)}</Td>)}</Tr>)}</TableBody>
          </Table>
        </Wide>
      ))}
      <Method>{r.method.lines.map((l) => <p key={l}>{l}</p>)}{r.assumptions.length > 0 && <ul>{r.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>}</Method>
      <Checks items={Object.entries(r.checks)} />
      <Exports url={run.report_url} errors={[]} />
    </>
  )
}

/** Pin a finished run to the dashboard; the server re-runs it once and refuses it if it cannot replay. */
function Pin({ runId, pinned, onPinned }: { runId: string; pinned?: boolean; onPinned?: () => void }) {
  const [state, setState] = useState<'idle' | 'busy' | 'pinned'>(pinned ? 'pinned' : 'idle')
  const [error, setError] = useState<string | null>(null)
  async function pin() {
    setState('busy')
    setError(null)
    try {
      await api.pin(runId)
      setState('pinned')
      onPinned?.()
    } catch (e) {
      setError((e as Error).message)
      setState('idle')
    }
  }
  return (
    <div className="pin stack">
      <Button label={state === 'pinned' ? 'Pinned to dashboard' : 'Pin to dashboard'} isDisabled={state !== 'idle'} onClick={pin}>
        {state === 'busy' ? <Busy activity="pin" inline /> : undefined}
      </Button>
      {error && <Banner status="error" title="Not pinned" description={error} collapsible={false} />}
    </div>
  )
}

/** `pinned` and `onPinned` let a chat thread remember the pin when the message is drawn again. */
export function Result({ run, pinned, onPinned }: { run: Run; pinned?: boolean; onPinned?: () => void }) {
  const blocked = 'errors' in run && run.errors.length > 0
  return (
    <div className="result stack">
      <PlannerBadge planner={run.planner ?? null} />
      {run.kind === 'compare' ? <CompareView run={run} /> : run.kind === 'sql' ? <SqlView run={run} />
        : run.kind === 'cohort' ? <CohortView run={run} /> : run.kind === 'decomposition' ? <DecompositionView run={run} />
        : run.kind === 'report' ? <ReportView run={run} /> : <AggregateView run={run} />}
      {!blocked && run.kind !== 'report' && <Pin key={run.run_id} runId={run.run_id} pinned={pinned} onPinned={onPinned} />}
    </div>
  )
}
