import { useEffect, useState } from 'react'
import type { RunEvent, RunState } from './api'

const LABEL: Record<RunState, string> = {
  queued: 'Queued', profiling: 'Profiling', waiting_for_user: 'Waiting for your approval', running: 'Running',
  validating: 'Checking', complete: 'Done', failed: 'Failed', cancelled: 'Cancelled',
}
const END: RunState[] = ['complete', 'failed', 'cancelled']

/** Live state of one run from GET /api/runs/{id}/events; calls onEnd once the run completes, fails or is cancelled. */
export function RunProgress({ runId, onEnd }: { runId: string; onEnd?: (e: RunEvent) => void }) {
  const [events, setEvents] = useState<RunEvent[]>([])

  useEffect(() => {
    setEvents([])
    const source = new EventSource(`/api/runs/${runId}/events`)
    source.addEventListener('state', (m) => {
      const e = JSON.parse((m as MessageEvent).data) as RunEvent
      setEvents((es) => (es.some((x) => x.seq === e.seq) ? es : [...es, e]))
      if (END.includes(e.state)) {
        source.close()  // otherwise EventSource reconnects after the server ends the stream
        onEnd?.(e)
      }
    })
    return () => source.close()
  }, [runId])  // onEnd left out on purpose: a new callback each render must not reopen the stream

  // one line per state; repeated profiling events only move the percentage
  const steps = events.filter((e, i) => events[i + 1]?.state !== e.state)
  return (
    <ol className="progress" aria-label="Run progress" aria-live="polite">
      {steps.map((e, i) => (
        <li key={e.seq} className={i === steps.length - 1 && !END.includes(e.state) ? 'current' : e.state}>
          {LABEL[e.state]}{e.pct != null && e.state === 'profiling' ? ` ${e.pct}%` : ''}
          {e.message && e.state !== 'complete' && <small className="muted"> · {e.message}</small>}
        </li>
      ))}
    </ol>
  )
}
