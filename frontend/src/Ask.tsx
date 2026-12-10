import { useState } from 'react'
import { ThinkingOrb } from 'thinking-orbs'
import { api, type Run } from './api'
import { Result } from './Results'

export function Ask({ datasetId, suggestions = [] }: { datasetId: string; suggestions?: string[] }) {
  const [question, setQuestion] = useState(suggestions[0] ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [run, setRun] = useState<Run | null>(null)

  async function ask(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    setRun(null)
    try {
      setRun(await api.analyze(datasetId, question))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="ask" aria-label="Ask a question">
      <form onSubmit={ask}>
        <label htmlFor="q">Ask about this file</label>
        <small className="muted hint">e.g. "net sales by region last quarter", "do categories differ in spend?", "top 5 cities by invoices"</small>
        <div className="row">
          <input id="q" value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={300} />
          <button type="submit" disabled={busy || question.trim().length < 3}>Ask</button>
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
          <ThinkingOrb state="solving" size={20} theme="light" aria-label="Running analysis" /> Calculating…
        </p>
      )}
      {error && <p className="error" role="alert">{error}</p>}

      {run && <Result run={run} />}
    </section>
  )
}
