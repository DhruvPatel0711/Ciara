import { useState } from 'react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { NumberInput } from '@astryxdesign/core/NumberInput'
import { SelectableCard } from '@astryxdesign/core/SelectableCard'
import { SelectableCardGroup } from '@astryxdesign/core/SelectableCardGroup'
import { Selector } from '@astryxdesign/core/Selector'
import { TextArea } from '@astryxdesign/core/TextArea'
import { TextInput } from '@astryxdesign/core/TextInput'
import { api, type Code, type CodebookDraft, type Profile, type Run } from './api'
import { Busy } from './Busy'
import { Result } from './Results'

const NUMERIC = /INT|DOUBLE|FLOAT|DECIMAL|REAL|NUMERIC/i
export type Tool = 'compare' | 'cohort' | 'decompose' | 'bayes' | 'did' | 'codebook'
export const TOOLS: [Tool, string, string][] = [
  ['compare', 'Compare groups', 'Do the groups differ, and by how much?'],
  ['cohort', 'Cohort retention', 'How many customers buy again, month by month'],
  ['decompose', 'Price and volume', 'Why revenue changed between two periods'],
  ['bayes', 'A/B conversion', 'Chance that one variant converts better'],
  ['did', 'Before and after a change', 'Changed units against the rest'],
  ['codebook', 'Text themes', 'Count themes in free-text answers'],
]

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
  return optional
    ? <Selector label={label} options={options} value={value || null} hasClear isOptional placeholder="None" onChange={(v) => onChange(v ?? '')} />
    : <Selector label={label} options={options} value={value || undefined} placeholder="Pick one" onChange={(v) => onChange(v ?? '')} />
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

/** With onRun (V6, in the chat) the result goes to the thread as a message; without it the result shows here. */
export function Tools({ datasetId, profile, initial = 'compare', onRun, onClose }:
  { datasetId: string; profile: Profile; initial?: Tool; onRun?: (run: Run, label: string) => void; onClose?: () => void }) {
  const cols = profile.columns.filter((c) => !profile.masked_columns?.includes(c.name))
  const numeric = cols.filter((c) => NUMERIC.test(c.physical_type) && c.semantic_type !== 'identifier').map((c) => c.name)
  const groups = cols.filter((c) => c.semantic_type !== 'identifier' && c.role !== 'timestamp').map((c) => c.name)
  // ratios and distinct counts have no per-row value; prices and rates do not add up to revenue
  const sums = profile.candidate_metrics.filter((m) => (m.kind ?? 'sum') === 'sum').map((m) => m.id)
  const measures = [...sums, ...numeric]
  const revenues = [...sums, ...numeric.filter((n) => cols.find((c) => c.name === n)?.additive === 'additive')]
  const [tool, setTool] = useState<Tool>(initial)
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
      const r = tool === 'compare' ? await api.compare(datasetId, { outcome, group, segment: segment || undefined, expected_split: parseSplit(split) })
        : tool === 'cohort' ? await api.cohort(datasetId, months)
        : tool === 'bayes' ? await api.bayesAb(datasetId, { outcome: binary, group, expected_split: parseSplit(split) })
        : tool === 'did' ? await api.did(datasetId, { outcome, unit, treated: treated.split(',').map((x) => x.trim()).filter(Boolean), start })
        : tool === 'codebook' ? await api.applyCodebook(datasetId, text, parseCodes(codes))
        : await api.decompose(datasetId, { item, qty, revenue, base, current })
      if (onRun) onRun(r, TOOLS.find(([k]) => k === tool)![1])
      else setRun(r)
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
    <section className="tools stack" aria-label="Analysis tools">
      <h3>Analysis tools</h3>
      <p className="muted">Fixed rules calculate every number on this computer. Only text themes can be drafted by the local model.</p>
      <SelectableCardGroup label="Tool" isLabelHidden value={tool} onChange={(k: string) => { setTool(k as Tool); setRun(null) }}>
        {TOOLS.map(([k, label, what]) => (
          <SelectableCard key={k} value={k} label={label} padding={3}><b>{label}</b><br /><small className="muted">{what}</small></SelectableCard>
        ))}
      </SelectableCardGroup>
      <form onSubmit={go} className="tool-form">
        {tool === 'compare' && <>
          <Pick label="Outcome" value={outcome} options={measures} onChange={setOutcome} />
          <Pick label="Group by" value={group} options={groups} onChange={setGroup} />
          <Pick label="Check within segment" value={segment} options={groups.filter((g) => g !== group)} onChange={setSegment} optional />
          <TextInput label="Expected split" description="Experiments only, e.g. A=0.5, B=0.5" value={split} onChange={setSplit} placeholder="even split" isOptional />
        </>}
        {tool === 'cohort' && (
          <NumberInput label="Months to follow" value={months} min={1} max={36} onChange={setMonths} width={140} />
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
          <TextInput label="Expected split" description="e.g. A=0.5, B=0.5" value={split} onChange={setSplit} placeholder="even split" isOptional />
        </>}
        {tool === 'did' && <>
          <Pick label="Outcome" value={outcome} options={measures} onChange={setOutcome} />
          <Pick label="Unit" value={unit} options={groups} onChange={setUnit} />
          <TextInput label="Changed units" description="Comma-separated; the rest are the comparison" value={treated} onChange={setTreated} placeholder="S01, S02" />
          <label>Change started <small className="muted">(first day of a month)</small>
            <input type="date" value={start} onChange={(e) => setStart(e.target.value)} />
          </label>
        </>}
        {tool === 'codebook' && <>
          <Pick label="Text column" value={text} options={texts} onChange={(v) => { setText(v); setDraft(null) }} />
          <Button label="Draft themes with the local model" isDisabled={!!busy || !text} onClick={propose}>{busy === 'draft' ? <Busy activity="draft" inline /> : undefined}</Button>
          {draft && <p className="muted">Drafted by {draft.envelope.model} on this computer from {draft.sample_size} masked answers. Edit before you approve.{draft.dropped_keywords.length > 0 && ` Dropped because no answer contains them: ${draft.dropped_keywords.join('; ')}.`}</p>}
          <TextArea label="Themes" description="One a line: Name: keyword, keyword" rows={6} value={codes} onChange={setCodes} placeholder={'Delivery: late, delivery\nPrice: price, cheap'} />
        </>}
        <div className="row">
          <Button type="submit" variant="primary" label={tool === 'codebook' ? 'Approve and count' : 'Run'} isDisabled={!!busy || !ready}>{busy === 'calc' ? <Busy activity="calc" inline /> : undefined}</Button>
          {!ready && !busy && <small className="muted">Fill in every field to run.</small>}
          {onClose && <Button variant="ghost" label="Close tools" onClick={onClose} />}
        </div>
      </form>
      {error && <div role="alert"><Banner status="error" title="The tool did not run" description={error} collapsible={false} /></div>}
      {run && <Result run={run} />}
    </section>
  )
}
