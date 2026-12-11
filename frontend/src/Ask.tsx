import { useState } from 'react'
import { ThinkingOrb } from 'thinking-orbs'
import { api, type Plan, type Run } from './api'
import { PlannerBadge, Result } from './Results'
import { RunProgress } from './RunProgress'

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

  return (
    <section className="ask" aria-label="Ask a question">
      <form onSubmit={ask}>
        <label htmlFor="q">Ask about this file</label>
        <small className="muted hint">e.g. "net sales by region last quarter", "do categories differ in spend?", "top 5 cities by invoices"</small>
        <div className="row">
          <input id="q" value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={300} />
          <button type="submit" disabled={busy !== null || question.trim().length < 3}>Ask</button>
        </div>
        <label className="toggle">
          <input type="checkbox" checked={askFirst} onChange={(e) => toggleAskFirst(e.target.checked)} />
          Ask me first <small className="muted">(always show the plan before anything runs)</small>
        </label>
        {suggestions.length > 0 && (
          <div className="chips" aria-label="Suggested questions">
            {suggestions.map((sq) => (
              <button type="button" key={sq} className="chip" onClick={() => setQuestion(sq)}>{sq}</button>
            ))}
          </div>
        )}
      </form>

      {busy && (
        <p className="working">
          <ThinkingOrb state="solving" size={20} theme="light" aria-label={busy === 'planning' ? 'Planning' : 'Running analysis'} />
          {busy === 'planning' ? ' Planning…' : ' Calculating…'}
        </p>
      )}
      {running && <RunProgress runId={running} />}
      {error && <p className="error" role="alert">{error}</p>}

      {plan && (
        <div className="plan" role="region" aria-label="Plan to approve">
          <PlannerBadge planner={plan.planner} />
          <p><b>Here is what I will do.</b> Nothing is calculated until you press Run.</p>
          <ol>{plan.steps.map((s) => <li key={s}>{s}</li>)}</ol>
          {editing !== null
            ? (plan.action.action === 'sql'
                ? <textarea aria-label="SQL" className="sql" rows={6} value={editing} onChange={(e) => setEditing(e.target.value)} />
                : <input aria-label="Question" value={editing} maxLength={300} onChange={(e) => setEditing(e.target.value)} />)
            : plan.action.action === 'sql' && <pre className="sql">{plan.action.sql}</pre>}
          {plan.assumptions.length > 0 && <ul className="muted">{plan.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>}
          <div className="row">
            {editing === null
              ? <>
                  <button type="button" onClick={approve} disabled={busy !== null}>Run</button>
                  <button type="button" className="secondary" disabled={busy !== null}
                    onClick={() => setEditing(plan.action.action === 'sql' ? plan.action.sql : question)}>Edit</button>
                </>
              : <>
                  <button type="button" onClick={saveEdit} disabled={busy !== null || editing.trim().length < 3}>Save plan</button>
                  <button type="button" className="secondary" onClick={() => setEditing(null)}>Keep this plan</button>
                </>}
            <button type="button" className="secondary" onClick={cancel} disabled={busy !== null}>Cancel</button>
          </div>
        </div>
      )}

      {run && <Result run={run} />}
    </section>
  )
}
