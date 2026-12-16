import { useEffect, useState } from 'react'
import { ProgressBar } from '@astryxdesign/core/ProgressBar'
import type { RunEvent, RunState } from './api'
import { Orb, type Activity } from './Busy'

const LABEL: Record<RunState, string> = {
  queued: 'Queued', profiling: 'Profiling', waiting_for_user: 'Waiting for your approval', running: 'Running',
  validating: 'Checking', complete: 'Done', failed: 'Failed', cancelled: 'Cancelled',
}
const END: RunState[] = ['complete', 'failed', 'cancelled']
// every live stage has an orb; the end states have none
const ORB: Partial<Record<RunState, Activity>> = { queued: 'queued', profiling: 'fullCard', waiting_for_user: 'approval', running: 'calc', validating: 'check' }

/** Live state of one run from GET /api/runs/{id}/events; calls onEnd once the run completes, fails or is cancelled. */
export function RunProgress({ runId, onEnd, size = 20 }: { runId: string; onEnd?: (e: RunEvent) => void; size?: 20 | 64 }) {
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
  const last = steps.at(-1)
  return (
    <>
    <ol className="progress" aria-label="Run progress" aria-live="polite">
      {steps.map((e, i) => {
        const orb = i === steps.length - 1 && ORB[e.state]
        return (
        <li key={e.seq} className={orb ? 'current' : e.state}>
          {orb && <Orb activity={orb} size={size} />}{LABEL[e.state]}{e.pct != null && e.state === 'profiling' ? ` ${e.pct}%` : ''}
          {e.message && e.state !== 'complete' && <small className="muted"> · {e.message}</small>}
        </li>
        )
      })}
    </ol>
    {last?.state === 'profiling' && last.pct != null && <ProgressBar label="Profiling" isLabelHidden value={last.pct} />}
    </>
  )
}
