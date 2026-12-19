import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Collapsible } from '@astryxdesign/core/Collapsible'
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

type Column = Profile['columns'][number]
const isDate = (c: Column) => /^(DATE|TIMESTAMP)/i.test(c.physical_type)
const isText = (c: Column) => /VARCHAR/i.test(c.physical_type) && c.semantic_type !== 'identifier' && (c.semantic_type === 'free_text' || !(c.distinct <= 50))  // a few repeated labels are groups, not written answers
const isYesNo = (c: Column) => /BOOL/i.test(c.physical_type) || [c.min, c.max].every((v) => v != null && /^(0|1|0\.0|1\.0|true|false)$/i.test(String(v)))
const isKey = (c: Column) => /key/.test(c.role) || c.semantic_type === 'identifier'
const columnsOf = (profile: Profile) => profile.columns.filter((c) => !profile.masked_columns?.includes(c.name))
const numbersOf = (cols: Column[]) => cols.filter((c) => NUMERIC.test(c.physical_type) && c.semantic_type !== 'identifier')
const groupsOf = (cols: Column[]) => cols.filter((c) => c.semantic_type !== 'identifier' && c.role !== 'timestamp')
/** Who the customers are, when the file makes it clear; otherwise the user picks. */
const customerOf = (profile: Profile) => profile.candidate_metrics.find((m) => m.id === 'customers')?.formula.match(/^count\(distinct (.+)\)$/)?.[1]
  ?? profile.columns.find((c) => isKey(c) && /cust|client|buyer/i.test(c.name))?.name

/** Why a tool cannot work on this file, in plain words; null when it can. */
export function whyNot(tool: Tool, profile: Profile): string | null {
  const cols = columnsOf(profile), dates = profile.columns.some(isDate), numbers = numbersOf(cols).length > 0, groups = groupsOf(cols).some((c) => !NUMERIC.test(c.physical_type) || c.role !== 'measure')
  const noDate = 'This file has no date column', noNumber = 'This file has no column of numbers', noGroup = 'This file has no column to group by'
  if (tool === 'compare') return !numbers ? noNumber : !groups ? noGroup : null
  if (tool === 'cohort') return !dates ? noDate : !customerOf(profile) && !profile.columns.some(isKey) ? 'This file has no column that tells customers apart' : null
  if (tool === 'decompose') return !dates ? noDate : !numbers ? noNumber : !groups ? noGroup : null
  if (tool === 'bayes') return !cols.some(isYesNo) ? 'This file has no yes/no column' : !groups ? noGroup : null
  if (tool === 'did') return !dates ? noDate : !numbers ? noNumber : !groups ? noGroup : null
  return cols.some(isText) ? null : 'This file has no column of written answers'
}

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

/** One plain question with its control. `ok` is falsy until it has an answer. */
type Step = { ask: string; help: string; body: ReactNode; ok: unknown }

/** Asks one question at a time, with the likely answer already picked from the file. With onRun (in the chat) the tool is
 *  chosen in the menu and the result goes to the thread; without it the tool cards and the result show here. */
export function Tools({ datasetId, profile, initial, onRun, onClose }:
  { datasetId: string; profile: Profile; initial?: Tool; onRun?: (run: Run, label: string) => void; onClose?: () => void }) {
  const cols = columnsOf(profile)
  const numeric = numbersOf(cols).map((c) => c.name)
  const groups = groupsOf(cols).map((c) => c.name)
  const dates = profile.columns.filter(isDate).map((c) => c.name), yesNo = cols.filter(isYesNo).map((c) => c.name)
  const people = [...profile.columns.filter(isKey), ...profile.columns.filter((c) => !isKey(c) && !isDate(c) && c.role !== 'measure')].map((c) => c.name)
  // ratios and distinct counts have no per-row value; prices and rates do not add up to revenue
  const sums = profile.candidate_metrics.filter((m) => (m.kind ?? 'sum') === 'sum').map((m) => m.id)
  const measures = [...sums, ...numeric]
  const revenues = [...sums, ...numeric.filter((n) => cols.find((c) => c.name === n)?.additive === 'additive')]
  const [tool, setTool] = useState<Tool>(initial ?? TOOLS.find(([k]) => !whyNot(k, profile))?.[0] ?? 'compare')
  const [outcome, setOutcome] = useState(measures[0] ?? '')
  const [revenue, setRevenue] = useState(sums[0] ?? (revenues.length === 1 ? revenues[0] : ''))  // what the file does not make clear stays empty, for the user to pick
  const [group, setGroup] = useState(groups.find((g) => !numeric.includes(g)) ?? groups[0] ?? '')
  const [segment, setSegment] = useState('')
  const [split, setSplit] = useState('')
  const [months, setMonths] = useState(12)
  const [item, setItem] = useState(groups.find((g) => !numeric.includes(g)) ?? '')
  const [qty, setQty] = useState(numeric.find((n) => /qty|quantity|units/i.test(n)) ?? '')
  const known = customerOf(profile), [customer, setCustomer] = useState(known ?? ''), [when, setWhen] = useState(dates[0] ?? '')
  const [base, setBase] = useState<[string, string]>(['', ''])
  const [current, setCurrent] = useState<[string, string]>(['', ''])
  const [binary, setBinary] = useState(yesNo.length === 1 ? yesNo[0] : '')
  const [unit, setUnit] = useState(groups.find((g) => !numeric.includes(g)) ?? '')
  const [treated, setTreated] = useState('')
  const [start, setStart] = useState('')
  const texts = cols.filter(isText).map((c) => c.name)
  const [text, setText] = useState(texts.find((t) => cols.find((c) => c.name === t)?.semantic_type === 'free_text') ?? texts[0] ?? '')
  const [codes, setCodes] = useState('')
  const [draft, setDraft] = useState<CodebookDraft | null>(null)
  const [busy, setBusy] = useState<'calc' | 'draft' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [run, setRun] = useState<Run | null>(null)

  const [at, setAt] = useState(0)
  const question = useRef<HTMLParagraphElement>(null)
  useEffect(() => { if (at) question.current?.focus() }, [at])  // a new question is read out; not on the first one, the menu still owns focus

  async function go(e: React.FormEvent) {
    e.preventDefault()
    if (!step.ok || busy) return
    if (!last) return setAt(at + 1)
    setBusy('calc')
    setError(null)
    setRun(null)
    try {
      const r = tool === 'compare' ? await api.compare(datasetId, { outcome, group, segment: segment || undefined, expected_split: parseSplit(split) })
        : tool === 'cohort' ? await api.cohort(datasetId, { max_months: months, customer, date: when })
        : tool === 'bayes' ? await api.bayesAb(datasetId, { outcome: binary, group, expected_split: parseSplit(split) })
        : tool === 'did' ? await api.did(datasetId, { outcome, unit, treated: treated.split(',').map((x) => x.trim()).filter(Boolean), start, date: when })
        : tool === 'codebook' ? await api.applyCodebook(datasetId, text, parseCodes(codes))
        : await api.decompose(datasetId, { item, qty, revenue, base, current, date: when })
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

  const more = (body: ReactNode) => <Collapsible className="stats-detail" trigger="More options" defaultIsOpen={false}><div className="stack">{body}</div></Collapsible>
  const splitInput = <TextInput label="Expected split" description="Only for experiments, e.g. A=0.5, B=0.5" value={split} onChange={setSplit} placeholder="even split" isOptional />
  // one date column needs no question; with more, the user says which one counts
  const dateStep: Step[] = dates.length > 1 ? [{ ask: 'Which date should I go by?', help: 'This file has more than one. For example the day of the order.', ok: when,
    body: <Pick label="Date column" value={when} options={dates} onChange={setWhen} /> }] : []
  const STEPS: Record<Tool, Step[]> = {
    compare: [
      { ask: 'What number do you want to compare?', help: 'For example sales, price or quantity.', ok: outcome,
        body: <Pick label="Outcome" value={outcome} options={measures} onChange={setOutcome} /> },
      { ask: 'Between which groups?', help: 'For example regions or channels. I will check if they really differ.', ok: group, body: <>
        <Pick label="Group by" value={group} options={groups} onChange={setGroup} />
        {more(<><Pick label="Check within segment" value={segment} options={groups.filter((g) => g !== group)} onChange={setSegment} optional />{splitInput}</>)}</> },
    ],
    cohort: [...(known ? [] : [{ ask: 'Which column tells your customers apart?', help: 'Pick the one with a code or a name for each customer. I could not tell from the file.', ok: customer,
      body: <Pick label="Customer column" value={customer} options={people} onChange={setCustomer} /> }]), ...dateStep, { ask: 'For how many months should I follow each customer?', help: 'I count how many come back and buy again, month by month.', ok: months,
      body: <NumberInput label="Months to follow" value={months} min={1} max={36} onChange={setMonths} width={140} /> }],
    decompose: [...dateStep,
      { ask: 'Which earlier period do we start from?', help: 'For example January to March: pick 1 January and 1 April.', ok: base.every(Boolean),
        body: <DateRange label="Base period" value={base} onChange={setBase} /> },
      { ask: 'Which later period do we compare it with?', help: 'Use the same length, so the two are fair to compare.', ok: current.every(Boolean),
        body: <DateRange label="Current period" value={current} onChange={setCurrent} /> },
      { ask: 'Did I pick the right columns?', help: 'I chose these from your file. Change any that look wrong.', ok: item && qty && revenue, body: <>
        <Pick label="Item" value={item} options={groups} onChange={setItem} />
        <Pick label="Quantity" value={qty} options={numeric} onChange={setQty} />
        <Pick label="Revenue" value={revenue} options={revenues} onChange={setRevenue} /></> },
    ],
    bayes: [
      { ask: 'Which column says if it worked?', help: 'It must hold yes/no, true/false or 0/1. For example: bought or not.', ok: binary,
        body: <Pick label="Converted (0/1 or true/false)" value={binary} options={yesNo} onChange={setBinary} /> },
      { ask: 'Which column says who saw which version?', help: 'For example A or B.', ok: group,
        body: <><Pick label="Variant" value={group} options={groups} onChange={setGroup} />{more(splitInput)}</> },
    ],
    did: [...dateStep,
      { ask: 'What number should have changed?', help: 'For example sales after a price change.', ok: outcome,
        body: <Pick label="Outcome" value={outcome} options={measures} onChange={setOutcome} /> },
      { ask: 'What did you change: a store, a region, a product?', help: 'Pick the column that holds their names.', ok: unit,
        body: <Pick label="Unit" value={unit} options={groups} onChange={setUnit} /> },
      { ask: 'Which ones did you change?', help: 'Write their names with commas. All the others are the comparison.', ok: treated.trim(),
        body: <TextInput label="Changed units" value={treated} onChange={setTreated} placeholder="S01, S02" /> },
      { ask: 'When did the change start?', help: 'Pick the first day of a month.', ok: start,
        body: <label>Change started<input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></label> },
    ],
    codebook: [
      { ask: 'Which column holds the written answers?', help: 'For example reviews or comments.', ok: text,
        body: <Pick label="Text column" value={text} options={texts} onChange={(v) => { setText(v); setDraft(null) }} /> },
      { ask: 'Which themes should I count?', help: 'Write your own, or let the model on this computer suggest some first.', ok: codes.trim(), body: <>
        <Button label="Draft themes with the local model" isDisabled={!!busy || !text} onClick={propose}>{busy === 'draft' ? <Busy activity="draft" inline /> : undefined}</Button>
        {draft && <p className="muted">Drafted by {draft.envelope.model} on this computer from {draft.sample_size} masked answers. Edit before you approve.{draft.dropped_keywords.length > 0 && ` Dropped because no answer contains them: ${draft.dropped_keywords.join('; ')}.`}</p>}
        <TextArea label="Themes" description="One a line: Name: keyword, keyword" rows={6} value={codes} onChange={setCodes} placeholder={'Delivery: late, delivery\nPrice: price, cheap'} /></> },
    ],
  }
  const steps = STEPS[tool], step = steps[at], last = at === steps.length - 1
  const [, name, what] = TOOLS.find(([k]) => k === tool)!
  return (
    <section className="tools stack" aria-label="Analysis tools">
      <h3>{initial ? name : 'Analysis tools'}</h3>
      <p className="muted">{initial ? `${what}${/[?]$/.test(what) ? '' : '.'} ` : ''}Every number is worked out on this computer.</p>
      {!initial && (
        <SelectableCardGroup label="Tool" isLabelHidden value={tool} onChange={(k: string) => { setTool(k as Tool); setAt(0); setRun(null) }}>
          {TOOLS.map(([k, label, about]) => { const no = whyNot(k, profile)
            return <SelectableCard key={k} value={k} label={label} padding={3} isDisabled={!!no}><b>{label}</b><br /><small className="muted">{no ?? about}</small></SelectableCard> })}
        </SelectableCardGroup>
      )}
      <form onSubmit={go} className="tool-form">
        {steps.length > 1 && <ol className="tool-steps" aria-label={`Question ${at + 1} of ${steps.length}`}>{steps.map((s, i) => <li key={s.ask} data-done={i <= at || undefined} />)}</ol>}
        <p className="ask-one" ref={question} tabIndex={-1}>{step.ask}</p>
        <p className="muted">{step.help}</p>
        {step.body}
        <div className="row">
          {at > 0 && <Button label="Back" isDisabled={!!busy} onClick={() => setAt(at - 1)} />}
          <Button type="submit" variant="primary" label={!last ? 'Next' : tool === 'codebook' ? 'Approve and count' : 'Run'} isDisabled={!!busy || !step.ok}>{busy === 'calc' ? <Busy activity="calc" inline /> : undefined}</Button>
          {onClose && <Button variant="ghost" label="Close tools" onClick={onClose} />}
        </div>
      </form>
      {error && <div role="alert"><Banner status="error" title="The tool did not run" description={error} collapsible={false} /></div>}
      {run && <Result run={run} />}
    </section>
  )
}
