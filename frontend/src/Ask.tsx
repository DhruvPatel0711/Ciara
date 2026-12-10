import { useState } from 'react'
import { ThinkingOrb } from 'thinking-orbs'
import { api, type Analysis } from './api'
import { Chart } from './Chart'

const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })

export function Ask({ datasetId, suggestions = [] }: { datasetId: string; suggestions?: string[] }) {
  const [question, setQuestion] = useState(suggestions[0] ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [run, setRun] = useState<Analysis | null>(null)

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

  const metricId = run?.result.metadata.metric_id
  const group = run?.result.columns[0]

  return (
    <section className="ask" aria-label="Ask a question">
      <form onSubmit={ask}>
        <label htmlFor="q">Ask about this file</label>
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

      {run && metricId && group && (
        <div className="result">
          <p className="answer">{run.sentence}</p>
          <table>
            <caption>{run.chart.spec.title}</caption>
            <thead>
              <tr><th>{group}</th><th className="n">{run.result.metadata.metric} (₹)</th><th className="n">Rows</th></tr>
            </thead>
            <tbody>
              {run.result.rows.map((r) => (
                <tr key={String(r[group])}>
                  <td>{r[group]}</td>
                  <td className="n">{inr.format(Number(r[metricId]))}</td>
                  <td className="n">{Number(r.row_count).toLocaleString('en-IN')}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Chart data={run.chart.figure.data} layout={run.chart.figure.layout} alt={run.chart.spec.alt_text} />
          <ul className="checks">
            {Object.entries(run.checks).map(([k, ok]) => (
              <li key={k} className={ok ? 'ok' : 'bad'}>{ok ? '✓' : '✗'} {k}</li>
            ))}
          </ul>
          <ul className="muted">{run.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
          {run.report_url ? (
            <a className="report" href={run.report_url} target="_blank" rel="noreferrer">Open HTML report</a>
          ) : (
            <p className="error">Report blocked: {run.errors.map((e) => e.code).join(', ')}</p>
          )}
        </div>
      )}
    </section>
  )
}
