import type { Analysis, CohortRun, CompareRun, DecompositionRun, Guard, NoteRun, Planner, ReportRun, Run, SqlRun, Stop } from './api'
import { useState } from 'react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { CodeBlock } from '@astryxdesign/core/CodeBlock'
import { Collapsible } from '@astryxdesign/core/Collapsible'
import { Table, TableBody, TableCell as Td, TableHeader, TableHeaderCell as Th, TableRow as Tr } from '@astryxdesign/core/Table'
import { api } from './api'
import { Busy } from './Busy'
import { Chart, toModel } from './Chart'
import { Count, Reveal } from './motion'
import { Scroll } from './Scroll'
import { BatteryColumns, ChatSheet, IconCapsules, OverlapBlocks, RouteMap, SegmentRing, StepFunnel, money, type Cell } from './viz'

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
  const e = planner.envelope, groups = e.sent.groups ?? []
  return (
    <p className="planner" title={`Columns sent: ${e.sent.columns.join(', ')}${groups.length ? `. With group names: ${groups.join(', ')}` : ''}`}>
      Planned by AI ({e.provider} · {e.model}) · {e.provider === 'ollama' ? 'read on this computer' : `sent column names, statistics${groups.length ? ', group names and totals' : ''}, no rows`}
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
  return <Scroll axis="x" label={`${label}, scrolls sideways`}>{children}</Scroll>
}

function Method({ title = 'How this was calculated', open, children }: { title?: string; open?: boolean; children: React.ReactNode }) {
  return <Collapsible className="stats-detail" trigger={title} defaultIsOpen={open}><div className="stack">{children}</div></Collapsible>
}

function AggregateView({ run }: { run: Analysis }) {
  const meta = run.result.metadata, metricId = meta.metric_id
  const group = run.result.columns[0]
  const style = meta.format ?? 'inr'  // a count or an average score is not money
  const change = meta.pct_change  // period change: % of the current period against each earlier one
  const forecast = meta.model != null  // A2: history rows, then forecast rows with a 95% range
  const rows = run.result.rows
  const cells = rows.map((r): Cell[] => [
    { text: `${r[group] ?? '—'}${r.kind === 'forecast' ? ' (forecast)' : ''}` },
    { text: cell(r[metricId], style), value: r[metricId], n: true },
    ...(change ? [{ text: r.key === 'current' || change[String(r.key)] == null ? '—' : pct.format(change[String(r.key)]!), value: change[String(r.key)], n: true }] : []),
    ...(forecast ? [{ text: r.lo == null ? '—' : `${cell(r.lo, style)} to ${cell(r.hi, style)}`, n: true }] : []),
    { text: r.row_count == null ? '—' : Number(r.row_count).toLocaleString('en-IN'), n: true },
  ])
  // a forecast's total is its forecast months only; an overall average or distinct count is no sum of rows, so it points at none
  const whole = meta.rows_in_scope == null || rows.reduce((n, r) => n + Number(r.row_count ?? 0), 0) === meta.rows_in_scope  // a top 5 does not add up to the total
  const total = meta.additive === false || !whole ? [] : rows.flatMap((r, i) => (!forecast || r.kind === 'forecast' ? [i] : []))
  const values = rows.map((r) => Number(r[metricId])), few = !change && !forecast && toModel(run.chart?.figure.data ?? [])?.kind !== 'line' && rows.length >= 2 && rows.length <= 6 && values.every((x) => x > 0)
  const pie = meta.chart === 'pie' && meta.shares ? meta.shares : null  // the engine says when the groups are parts of a whole
  const led = run.spans?.find((s) => s.token === 'top_value')?.value, title = run.chart?.spec.title ?? meta.metric
  return (
    <>
      <ChatSheet title={title} sentence={run.sentence} spans={run.spans} rows={cells} lead={{ column: 1, row: values.indexOf(typeof led === 'number' ? led : Math.max(...values)), total }}
        columns={[group, style === 'inr' ? `${meta.metric} (₹)` : meta.metric, ...(change ? ['Current vs this period'] : []), ...(forecast ? ['95% range'] : []), 'Rows']} />
      <Warnings items={run.warnings ?? []} />
      {run.about && <div><h3 className="sub">About this file</h3><ul className="plain">{run.about.map((x) => <li key={x}>{x}</li>)}</ul></div>}
      {pie && <div className="viz"><SegmentRing label={`${title}, share of the total`} start="Percent" rest={{ name: meta.metric, text: money(meta.total ?? 0, style) }}
        parts={rows.map((r) => ({ name: String(r[group]), text: money(Number(r[metricId]), style), share: pie[String(r[group])] ?? 0 }))} /></div>}
      {few && !pie && <IconCapsules label={title} format={style} rows={rows.map((r, i) => ({ name: String(r[group] ?? '—'), value: values[i] }))} />}
      {run.chart && !pie && !few && <Chart data={run.chart.figure.data} layout={run.chart.figure.layout} alt={run.chart.spec.alt_text} />}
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
  const groups = groupKey && r.gaps && r.describe!.length >= 2 && r.describe!.length <= 8 ? r.describe!.map((d) => ({ name: String(d[groupKey]), value: Number(d.median) })) : null
  const medians = groups?.every((g) => g.value > 0) ? groups : null  // a level cannot show a zero or negative median
  return (
    <>
      <p className="answer"><Reveal text={run.sentence} /></p>
      {run.plain && <p>{run.plain}</p>}
      {medians && <div><h3 className="sub">Median by {groupKey}</h3><BatteryColumns label={`Median by ${groupKey}`} rows={medians} gaps={r.gaps!} format={run.unit === 'INR' ? 'inr' : 'num'} /></div>}
      {run.chart && <Chart data={run.chart.figure.data} layout={run.chart.figure.layout} alt={run.chart.spec.alt_text} />}
      <Method title="How this was tested" open>
        <p>
          Method: <b>{METHOD[run.method] ?? run.method}</b>
          {run.rejected.map((x) => <span key={x.method} className="muted"> · not {METHOD[x.method] ?? x.method}: {x.why}</span>)}
        </p>
        <Table>
          <caption>Test result</caption>
          <TableBody>
            <Tr><Th scope="row">Rows used</Th><Td className="n"><Count>{r.n.toLocaleString('en-IN')}{r.n_dropped_missing_or_suppressed ? ` (${r.n_dropped_missing_or_suppressed.toLocaleString('en-IN')} left out)` : ''}{r.sampled ? ' · sampled' : ''}</Count></Td></Tr>
            <Tr><Th scope="row">Gap ({e.kind.replace(/_/g, ' ')})</Th><Td className="n"><Count>{e.value === null ? '—' : money.format(e.value)}{e.ci_low !== undefined && ` (95% range ${money.format(e.ci_low)} to ${money.format(e.ci_high!)})`}</Count></Td></Tr>
            {e.standardized && <Tr><Th scope="row">{SIZE[e.standardized.name] ?? e.standardized.name.replace(/_/g, ' ')}</Th><Td className="n"><Count>{e.standardized.value === null ? '—' : e.standardized.value.toFixed(2)}</Count></Td></Tr>}
            <Tr><Th scope="row">{P_WORDS} ({r.test.name} p-value)</Th><Td className="n"><Count>{p(r.test.p)}</Count></Td></Tr>
          </TableBody>
        </Table>
        {r.describe && groupKey && (
          <Table>
            <caption>By group</caption>
            <TableHeader><Tr><Th>{groupKey}</Th><Th className="n">Rows</Th><Th className="n">Median</Th><Th className="n">Mean</Th><Th className="n">Middle half (Q1–Q3)</Th></Tr></TableHeader>
            <TableBody>
              {r.describe.map((d) => (
                <Tr key={String(d[groupKey])}>
                  <Td>{d[groupKey]}</Td><Td className="n"><Count>{Number(d.n).toLocaleString('en-IN')}</Count></Td><Td className="n"><Count>{money.format(Number(d.median))}</Count></Td>
                  <Td className="n"><Count>{money.format(Number(d.mean))}</Count></Td><Td className="n"><Count>{money.format(Number(d.q1))}–{money.format(Number(d.q3))}</Count></Td>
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
                  <Td>{x.segment}</Td><Td className="n"><Count>{money.format(x.mean_a)}</Count></Td><Td className="n"><Count>{money.format(x.mean_b)}</Count></Td>
                  <Td className="n"><Count>{money.format(x.difference)}</Count></Td><Td className="n"><Count>{x.n.toLocaleString('en-IN')}</Count></Td>
                </Tr>
              ))}
            </TableBody>
          </Table>
        )}
        {r.posthoc && r.posthoc.length > 0 && (
          <Table>
            <caption>Pairwise comparisons (p-values, Holm-adjusted)</caption>
            <TableBody>{r.posthoc.map((x) => <Tr key={x.a + x.b}><Td>{x.a} vs {x.b}</Td><Td className="n"><Count>{p(x.p)} → adjusted {p(x.p_adjusted)}</Count></Td></Tr>)}</TableBody>
          </Table>
        )}
      </Method>
      <Warnings items={run.warnings} />
      <Exports url={run.report_url} errors={run.errors} />
    </>
  )
}

const COUNTED = 40  // rows of a long table that count up; the rest are below the fold and show at once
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
              <Tr key={i}>{r.columns.map((c) => <Td key={c} className={typeof row[c] === 'number' ? 'n' : undefined}>{typeof row[c] !== 'number' ? (row[c] ?? '—') : i < COUNTED ? <Count>{num.format(row[c] as number)}</Count> : num.format(row[c] as number)}</Td>)}</Tr>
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
  const months = r.columns.filter((c) => c.startsWith('month_')), later = r.pooled.filter((x) => x.month > 0).slice(0, 4)
  return (
    <>
      <p className="answer">Share of each monthly cohort still buying in each later month.</p>
      <p className="muted"><Count>{r.total_customers.toLocaleString('en-IN')}</Count> customers · data to {r.last_month}</p>
      {later.length > 1 && <div><h3 className="sub">Who came back, by month</h3><OverlapBlocks rows={later} /></div>}
      {r.repeat && r.repeat.length > 1 && <div><h3 className="sub">Where customers stop buying</h3><StepFunnel steps={r.repeat} /></div>}
      <Wide label="Retention by cohort">
        <Table>
          <caption>Retention by cohort (share of the cohort active)</caption>
          <TableHeader><Tr><Th>Cohort</Th><Th className="n">Customers</Th>{months.map((m) => <Th key={m} className="n">Month {m.slice(6)}</Th>)}</Tr></TableHeader>
          <TableBody>
            {r.rows.map((row) => (
              <Tr key={row.cohort}>
                <Td>{row.cohort}</Td><Td className="n"><Count>{Number(row.customers).toLocaleString('en-IN')}</Count></Td>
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
            <Tr key={x.month}><Td>{x.month}</Td><Td className="n"><Count>{x.at_risk.toLocaleString('en-IN')}</Count></Td><Td className="n"><Count>{x.active.toLocaleString('en-IN')}</Count></Td><Td className="n"><Count>{pct.format(x.retention)}</Count></Td></Tr>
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
          <Tr><Th scope="row">Base period</Th><Td className="n"><Count>{inr.format(t.base)}</Count></Td></Tr>
          {EFFECTS.map((k) => <Tr key={k}><Th scope="row">{cap(k)}</Th><Td className="n"><Count>{signed(t[k])}</Count></Td></Tr>)}
          <Tr><Th scope="row">Current period</Th><Td className="n"><Count>{inr.format(t.current)}</Count></Td></Tr>
          <Tr><Th scope="row">Total change</Th><Td className="n"><Count>{signed(t.change)}</Count></Td></Tr>
        </TableBody>
      </Table>
      <Wide label="By item">
        <Table>
          <caption>By item</caption>
          <TableHeader><Tr><Th>Item</Th><Th className="n">Base</Th><Th className="n">Current</Th>{EFFECTS.map((k) => <Th key={k} className="n">{cap(k)}</Th>)}<Th className="n">Change</Th></Tr></TableHeader>
          <TableBody>
            {r.rows.map((x) => (
              <Tr key={x.item}>
                <Td>{x.item}</Td><Td className="n"><Count>{inr.format(x.revenue_base)}</Count></Td><Td className="n"><Count>{inr.format(x.revenue_current)}</Count></Td>
                {EFFECTS.map((k) => <Td key={k} className="n">{signed(x[k])}</Td>)}<Td className="n"><Count>{signed(x.change)}</Count></Td>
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
  return style === 'inr' ? inr.format(v) : style === 'pct' ? pct.format(v) : style === 'pct100' ? pct.format(v / 100) : num.format(v)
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
            <TableBody>{t.rows.map((row, i) => <Tr key={i}>{t.columns.map((c) => <Td key={c.key} className={c.style === 'text' ? undefined : 'n'}>{c.style === 'text' || i >= COUNTED ? cell(row[c.key], c.style) : <Count>{cell(row[c.key], c.style)}</Count>}</Td>)}</Tr>)}</TableBody>
          </Table>
        </Wide>
      ))}
      <Method>{r.method.lines.map((l) => <p key={l}>{l}</p>)}{r.assumptions.length > 0 && <ul>{r.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>}</Method>
      <Checks items={Object.entries(r.checks)} />
      <Exports url={run.report_url} errors={[]} />
    </>
  )
}

/** Where the answer came from: asked for only when opened. */
function Route({ runId }: { runId: string }) {
  const [stops, setStops] = useState<Stop[] | null>(null), [error, setError] = useState<string | null>(null)
  const load = (open: boolean) => { if (open && !stops) { setError(null); api.route(runId).then((x) => setStops(x.stops)).catch((e) => setError((e as Error).message)) } }
  return <Collapsible className="stats-detail" trigger="Where this answer came from" defaultIsOpen={false} onOpenChange={load}>
    {stops ? <RouteMap stops={stops} /> : error ? <p className="muted">{error}</p> : <p className="working"><Busy activity="check" /></p>}
  </Collapsible>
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

/** Questions to press; one press asks it. */
export function Options({ label, items, onPick, off }: { label: string; items: string[]; onPick?: (q: string) => void; off?: boolean }) {
  return <div className="row options" role="group" aria-label={label}>{items.map((q) => <Button key={q} size="sm" label={q} isDisabled={off || !onPick} onClick={() => onPick?.(q)} />)}</div>
}

const OPEN: Record<string, string> = { board: 'Open the Dashboard', links: 'Open Links', files: 'See the data card' }
function NoteView({ run, onAsk, onTool }: { run: NoteRun; onAsk?: (q: string) => void; onTool?: (tool: string) => void }) {
  const tool = run.go?.startsWith('tool:') ? run.go.slice(5) : null
  return <>
    <h3 className="sub">{run.title}</h3>
    <ul className="plain">{run.lines.map((x) => <li key={x}>{x}</li>)}</ul>
    {run.links.length > 0 && <p className="exports">{run.links.map((l) => <a key={l.url} className="report" href={l.url} download>{l.label}</a>)}</p>}
    {tool && onTool ? <Button label="Group into themes" variant="primary" onClick={() => onTool(tool)} /> : run.go && OPEN[run.go] && <p><a className="report" href={`#/${run.go}`}>{OPEN[run.go]}</a></p>}
    {run.options.length > 0 && <Options label="Questions you can press" items={run.options} onPick={onAsk} />}
  </>
}

/** `pinned` and `onPinned` let a chat thread remember the pin when the message is drawn again. */
export function Result({ run, pinned, onPinned, onAsk, onTool }: { run: Run; pinned?: boolean; onPinned?: () => void; onAsk?: (q: string) => void; onTool?: (tool: string) => void }) {
  if (run.kind === 'note') return <div className="result stack"><NoteView run={run} onAsk={onAsk} onTool={onTool} /></div>
  const blocked = 'errors' in run && run.errors.length > 0
  return (
    <div className="result stack">
      <PlannerBadge planner={run.planner ?? null} />
      {!blocked && <Pin key={run.run_id} runId={run.run_id} pinned={pinned} onPinned={onPinned} />}
      {run.kind === 'compare' ? <CompareView run={run} /> : run.kind === 'sql' ? <SqlView run={run} />
        : run.kind === 'cohort' ? <CohortView run={run} /> : run.kind === 'decomposition' ? <DecompositionView run={run} />
        : run.kind === 'report' ? <ReportView run={run} /> : <AggregateView run={run} />}
      {run.kind === 'aggregate' && run.more?.map((m) => (
        <section key={m.run_id} className="stack" aria-label={m.answers ?? (m.kind === 'compare' ? 'Also checked' : `Also checked: ${m.result.metadata.metric}`)}>
          <h3 className="sub">{m.answers ?? (run.more_by === 'rules' ? 'Also in this file' : 'The AI also checked')}</h3>
          <Pin runId={m.run_id} />
          {m.kind === 'compare' ? <CompareView run={m} /> : <AggregateView run={m} />}
        </section>
      ))}
      <Route key={`route ${run.run_id}`} runId={run.run_id} />
    </div>
  )
}
