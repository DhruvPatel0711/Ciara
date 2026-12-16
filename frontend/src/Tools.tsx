import { useState } from 'react'
import { api, type Code, type CodebookDraft, type Profile, type Run } from './api'
import { Busy } from './Busy'
import { Result } from './Results'

const NUMERIC = /INT|DOUBLE|FLOAT|DECIMAL|REAL|NUMERIC/i
type Tool = 'compare' | 'cohort' | 'decompose' | 'bayes' | 'did' | 'codebook'

/** "A=0.5, B=0.5" → { A: 0.5, B: 0.5 }; empty → undefined (the engine assumes an even split). */
export function parseSplit(text: string): Record<string, number> | undefined {
  const parts = text.split(',').map((x) => x.trim()).filter(Boolean)
  if (!parts.length) return undefined
  return Object.fromEntries(parts.map((x) => {
    const [k, v] = x.split('=').map((y) => y.trim())
    const n = Number(v)
    if (!k || !(n > 0)) throw new Error(`Expected split: write group=share, e.g. A=0.5, B=0.5 (got "${x}")`)
    return [k, n]
  }))
}

/** One theme a line, "Name: keyword, keyword" ↔ codes. */
export function parseCodes(text: string): Code[] {
  return text.split('\n').map((l) => l.trim()).filter(Boolean).map((l) => {
    const i = l.indexOf(':')
    const keywords = i < 0 ? [] : l.slice(i + 1).split(',').map((k) => k.trim()).filter(Boolean)
    if (i < 1 || !keywords.length) throw new Error(`Write each theme as Name: keyword, keyword (got "${l}")`)
    return { name: l.slice(0, i).trim(), keywords }
  })
}
const codesText = (codes: Code[]) => codes.map((c) => `${c.name}: ${c.keywords.join(', ')}`).join('\n')

function Pick({ label, value, options, onChange, optional }: { label: string; value: string; options: string[]; onChange: (v: string) => void; optional?: boolean }) {
  return (
    <label>
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {optional && <option value="">(none)</option>}
        {options.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    </label>
  )
}

function DateRange({ label, value, onChange }: { label: string; value: [string, string]; onChange: (v: [string, string]) => void }) {
  return (
    <fieldset>
      <legend>{label} <small className="muted">(end not included)</small></legend>
      <label>From <input type="date" aria-label={`${label} from`} value={value[0]} onChange={(e) => onChange([e.target.value, value[1]])} /></label>
      <label>To <input type="date" aria-label={`${label} to`} value={value[1]} onChange={(e) => onChange([value[0], e.target.value])} /></label>
    </fieldset>
  )
}

export function Tools({ datasetId, profile }: { datasetId: string; profile: Profile }) {
  const cols = profile.columns.filter((c) => !profile.masked_columns?.includes(c.name))
  const numeric = cols.filter((c) => NUMERIC.test(c.physical_type) && c.semantic_type !== 'identifier').map((c) => c.name)
  const groups = cols.filter((c) => c.semantic_type !== 'identifier' && c.role !== 'timestamp').map((c) => c.name)
  // ratios and distinct counts have no per-row value; prices and rates do not add up to revenue
  const sums = profile.candidate_metrics.filter((m) => (m.kind ?? 'sum') === 'sum').map((m) => m.id)
  const measures = [...sums, ...numeric]
  const revenues = [...sums, ...numeric.filter((n) => cols.find((c) => c.name === n)?.additive === 'additive')]
  const [tool, setTool] = useState<Tool>('compare')
  const [outcome, setOutcome] = useState(measures[0] ?? '')
  const [revenue, setRevenue] = useState(revenues[0] ?? '')
  const [group, setGroup] = useState(groups.find((g) => !numeric.includes(g)) ?? groups[0] ?? '')
  const [segment, setSegment] = useState('')
  const [split, setSplit] = useState('')
  const [months, setMonths] = useState(12)
  const [item, setItem] = useState(groups.find((g) => !numeric.includes(g)) ?? '')
  const [qty, setQty] = useState(numeric.find((n) => /qty|quantity|units/i.test(n)) ?? numeric[0] ?? '')
  const [base, setBase] = useState<[string, string]>(['', ''])
  const [current, setCurrent] = useState<[string, string]>(['', ''])
  const [binary, setBinary] = useState(cols[0]?.name ?? '')
  const [unit, setUnit] = useState(groups.find((g) => !numeric.includes(g)) ?? '')
  const [treated, setTreated] = useState('')
  const [start, setStart] = useState('')
  const texts = cols.filter((c) => /VARCHAR/i.test(c.physical_type) && c.semantic_type !== 'identifier').map((c) => c.name)
  const [text, setText] = useState(texts.find((t) => cols.find((c) => c.name === t)?.semantic_type === 'free_text') ?? texts[0] ?? '')
  const [codes, setCodes] = useState('')
  const [draft, setDraft] = useState<CodebookDraft | null>(null)
  const [busy, setBusy] = useState<'calc' | 'draft' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [run, setRun] = useState<Run | null>(null)

  async function go(e: React.FormEvent) {
    e.preventDefault()
    setBusy('calc')
    setError(null)
    setRun(null)
    try {
      if (tool === 'compare') setRun(await api.compare(datasetId, { outcome, group, segment: segment || undefined, expected_split: parseSplit(split) }))
      else if (tool === 'cohort') setRun(await api.cohort(datasetId, months))
      else if (tool === 'bayes') setRun(await api.bayesAb(datasetId, { outcome: binary, group, expected_split: parseSplit(split) }))
      else if (tool === 'did') setRun(await api.did(datasetId, { outcome, unit, treated: treated.split(',').map((x) => x.trim()).filter(Boolean), start }))
      else if (tool === 'codebook') setRun(await api.applyCodebook(datasetId, text, parseCodes(codes)))
      else setRun(await api.decompose(datasetId, { item, qty, revenue, base, current }))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(null)
    }
  }

  async function propose() {
    setBusy('draft')
    setError(null)
    try {
      const d = await api.proposeCodebook(datasetId, text)
      setDraft(d)
      setCodes(codesText(d.draft.codes))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(null)
    }
  }

  const ready = tool === 'compare' ? outcome && group : tool === 'cohort' ? true : tool === 'bayes' ? binary && group
    : tool === 'did' ? outcome && unit && treated.trim() && start : tool === 'codebook' ? text && codes.trim()
    : item && qty && revenue && [...base, ...current].every(Boolean)
  return (
    <section className="tools" aria-label="Analysis tools">
      <h3>Analysis tools <small className="muted">(rules only; text themes can be drafted by the local model)</small></h3>
      <div className="chips" role="radiogroup" aria-label="Tool">
        {([['compare', 'Compare groups'], ['cohort', 'Cohort retention'], ['decompose', 'Price and volume'],
          ['bayes', 'Bayesian A/B'], ['did', 'Before and after (DiD)'], ['codebook', 'Text themes']] as const).map(([k, label]) => (
          <button key={k} type="button" role="radio" aria-checked={tool === k} className={`chip ${tool === k ? 'active' : ''}`} onClick={() => { setTool(k); setRun(null) }}>{label}</button>
        ))}
      </div>
      <form onSubmit={go} className="tool-form">
        {tool === 'compare' && <>
          <Pick label="Outcome" value={outcome} options={measures} onChange={setOutcome} />
          <Pick label="Group by" value={group} options={groups} onChange={setGroup} />
          <Pick label="Check within segment" value={segment} options={groups.filter((g) => g !== group)} onChange={setSegment} optional />
          <label>Expected split <small className="muted">(experiments, e.g. A=0.5, B=0.5)</small>
            <input value={split} onChange={(e) => setSplit(e.target.value)} placeholder="even split" />
          </label>
        </>}
        {tool === 'cohort' && (
          <label>Months to follow <input type="number" min={1} max={36} value={months} onChange={(e) => setMonths(Number(e.target.value))} /></label>
        )}
        {tool === 'decompose' && <>
          <Pick label="Item" value={item} options={groups} onChange={setItem} />
          <Pick label="Quantity" value={qty} options={numeric} onChange={setQty} />
          <Pick label="Revenue" value={revenue} options={revenues} onChange={setRevenue} />
          <DateRange label="Base period" value={base} onChange={setBase} />
          <DateRange label="Current period" value={current} onChange={setCurrent} />
        </>}
        {tool === 'bayes' && <>
          <Pick label="Converted (0/1 or true/false)" value={binary} options={cols.map((c) => c.name)} onChange={setBinary} />
          <Pick label="Variant" value={group} options={groups} onChange={setGroup} />
          <label>Expected split <small className="muted">(e.g. A=0.5, B=0.5)</small>
            <input value={split} onChange={(e) => setSplit(e.target.value)} placeholder="even split" />
          </label>
        </>}
        {tool === 'did' && <>
          <Pick label="Outcome" value={outcome} options={measures} onChange={setOutcome} />
          <Pick label="Unit" value={unit} options={groups} onChange={setUnit} />
          <label>Treated units <small className="muted">(comma-separated; the rest are the comparison)</small>
            <input value={treated} onChange={(e) => setTreated(e.target.value)} placeholder="S01, S02" />
          </label>
          <label>Change started <small className="muted">(first day of a month)</small>
            <input type="date" value={start} onChange={(e) => setStart(e.target.value)} />
          </label>
        </>}
        {tool === 'codebook' && <>
          <Pick label="Text column" value={text} options={texts} onChange={(v) => { setText(v); setDraft(null) }} />
          <button type="button" disabled={!!busy || !text} onClick={propose}>{busy === 'draft' ? <Busy activity="draft" inline /> : 'Draft themes with the local model'}</button>
          {draft && <p className="muted">Drafted by {draft.envelope.model} on this computer from {draft.sample_size} masked answers. Edit before you approve.{draft.dropped_keywords.length > 0 && ` Dropped because no answer contains them: ${draft.dropped_keywords.join('; ')}.`}</p>}
          <label>Themes <small className="muted">(one a line: Name: keyword, keyword)</small>
            <textarea rows={6} value={codes} onChange={(e) => setCodes(e.target.value)} placeholder={'Delivery: late, delivery\nPrice: price, cheap'} />
          </label>
        </>}
        <button type="submit" disabled={!!busy || !ready}>{busy === 'calc' ? <Busy activity="calc" inline /> : tool === 'codebook' ? 'Approve and count' : 'Run'}</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      {run && <Result run={run} />}
    </section>
  )
}
