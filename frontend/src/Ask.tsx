import { useState } from 'react'
import { ThinkingOrb } from 'thinking-orbs'
import { api, type Plan, type Run } from './api'
import { PlannerBadge, Result } from './Results'

export function Ask({ datasetId, suggestions = [] }: { datasetId: string; suggestions?: string[] }) {
  const [question, setQuestion] = useState(suggestions[0] ?? '')
  const [busy, setBusy] = useState<'planning' | 'running' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [plan, setPlan] = useState<Plan | null>(null)
  const [run, setRun] = useState<Run | null>(null)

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
    const p = await step('planning', () => api.plan(datasetId, question))
    if (p) setPlan(p)
  }

  async function approve() {
    if (!plan) return
    const r = await step('running', () => api.approve(plan.plan_id))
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
      {error && <p className="error" role="alert">{error}</p>}

      {plan && (
        <div className="plan" role="region" aria-label="Plan to approve">
          <PlannerBadge planner={plan.planner} />
          <p><b>Here is what I will do.</b> Nothing is calculated until you press Run.</p>
          <ol>{plan.steps.map((s) => <li key={s}>{s}</li>)}</ol>
          {plan.action.action === 'sql' && <pre className="sql">{plan.action.sql}</pre>}
          {plan.assumptions.length > 0 && <ul className="muted">{plan.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>}
          <div className="row">
            <button type="button" onClick={approve} disabled={busy !== null}>Run</button>
            <button type="button" className="secondary" onClick={cancel} disabled={busy !== null}>Cancel</button>
          </div>
          <small className="muted">To change the plan, edit the question and ask again.</small>
        </div>
      )}

      {run && <Result run={run} />}
    </section>
  )
}
