import { useState } from 'react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { CodeBlock } from '@astryxdesign/core/CodeBlock'
import { Switch } from '@astryxdesign/core/Switch'
import { TextArea } from '@astryxdesign/core/TextArea'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Busy } from './Busy'
import { api, type Plan, type Run } from './api'
import { PlannerBadge, Result } from './Results'
import { RunProgress } from './RunProgress'

const MAX = 300  // the question box limit; TextInput has no maxLength prop
const short = (s: string) => s.slice(0, MAX)

export function Ask({ datasetId, suggestions = [] }: { datasetId: string; suggestions?: string[] }) {
  const [question, setQuestion] = useState(suggestions[0] ?? '')
  const [busy, setBusy] = useState<'planning' | 'running' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [plan, setPlan] = useState<Plan | null>(null)
  const [run, setRun] = useState<Run | null>(null)
  const [askFirst, setAskFirst] = useState(() => localStorage.getItem('ciara.askFirst') !== 'off')
  const [editing, setEditing] = useState<string | null>(null)
  const [running, setRunning] = useState<string | null>(null)

  async function step<T>(kind: 'planning' | 'running', fn: () => Promise<T>): Promise<T | undefined> {
    setBusy(kind)
    setError(null)
    try {
      return await fn()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(null)
    }
  }

  async function ask(e: React.FormEvent) {
    e.preventDefault()
    if (busy !== null || question.trim().length < 3) return
    setRun(null)
    setPlan(null)
    setEditing(null)
    if (askFirst) {
      const p = await step('planning', () => api.plan(datasetId, question))
      if (p) setPlan(p)
      return
    }
    const r = await step('running', () => api.ask(datasetId, question))
    if (r && r.kind === 'plan') setPlan(r)  // personal data read by the AI: the server always stops at the plan
    else if (r) setRun(r)
  }

  function toggleAskFirst(on: boolean) {
    setAskFirst(on)
    localStorage.setItem('ciara.askFirst', on ? 'on' : 'off')
  }

  async function saveEdit() {
    if (!plan || editing === null) return
    const change = plan.action.action === 'sql' ? { sql: editing } : { question: editing }
    const p = await step('planning', () => api.edit(plan.plan_id, change))
    if (p) {
      setPlan(p)
      setEditing(null)
      if (!('sql' in change)) setQuestion(editing)
    }
  }

  async function approve() {
    if (!plan) return
    setRunning(plan.plan_id)
    const r = await step('running', () => api.approve(plan.plan_id))
    setRunning(null)
    if (r) {
      setPlan(null)
      setRun(r)
    }
  }

  async function cancel() {
    if (!plan) return
    await step('running', () => api.cancel(plan.plan_id))
    setPlan(null)
  }

  const waitsFor = busy !== null ? null : question.trim().length < 3 ? 'Type a question first' : null
  return (
    <section className="ask stack" aria-label="Ask a question">
      <form onSubmit={ask} className="stack">
        <div className="row ask-row">
          <TextInput label="Ask about this file" value={question} onChange={(v) => setQuestion(short(v))} width="100%"
            placeholder="e.g. net sales by region last quarter" />
          <span className="star-border" data-off={busy !== null || !!waitsFor || undefined}>
            <Button type="submit" variant="primary" label={waitsFor ?? 'Ask'} isDisabled={busy !== null || !!waitsFor} />
          </span>
        </div>
        {suggestions.length > 0 && (
          <div className="chips" role="group" aria-label="Suggested questions">
            {suggestions.map((sq) => <Button key={sq} size="sm" label={sq} onClick={() => setQuestion(short(sq))} />)}
          </div>
        )}
        <Switch label="Ask me first" description="Always show the plan before anything runs" size="sm" value={askFirst} onChange={toggleAskFirst} />
      </form>

      {busy && !running && <p className="working"><Busy activity={busy === 'planning' ? 'plan' : 'calc'} /></p>}
      {running && <RunProgress runId={running} size={64} />}
      {error && <div role="alert"><Banner status="error" title="That did not work" description={error} collapsible={false} /></div>}

      {plan && (
        <div className="plan stack" role="region" aria-label="Plan to approve">
          <PlannerBadge planner={plan.planner} />
          <p><b>Here is what I will do.</b> Nothing is calculated until you press Run.</p>
          <ol>{plan.steps.map((s) => <li key={s}>{s}</li>)}</ol>
          {editing !== null
            ? (plan.action.action === 'sql'
                ? <TextArea label="SQL" rows={6} value={editing} onChange={setEditing} hasSpellCheck={false} />
                : <TextInput label="Question" value={editing} onChange={(v) => setEditing(short(v))} width="100%" />)
            : plan.action.action === 'sql' && <CodeBlock code={plan.action.sql} language="sql" isWrapped width="100%" hasLanguageLabel={false} />}
          {plan.assumptions.length > 0 && <ul className="muted">{plan.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>}
          <div className="row">
            {editing === null
              ? <>
                  <Button variant="primary" label="Run" onClick={approve} isDisabled={busy !== null} />
                  <Button label="Edit" isDisabled={busy !== null}
                    onClick={() => setEditing(plan.action.action === 'sql' ? plan.action.sql : question)} />
                </>
              : <>
                  <Button variant="primary" label="Save plan" onClick={saveEdit} isDisabled={busy !== null || editing.trim().length < 3} />
                  <Button label="Keep this plan" onClick={() => setEditing(null)} />
                </>}
            <Button variant="ghost" label="Cancel" onClick={cancel} isDisabled={busy !== null} />
          </div>
        </div>
      )}

      {run && <Result run={run} />}
    </section>
  )
}
