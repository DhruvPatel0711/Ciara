import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { RunProgress } from './RunProgress'

class FakeSource {
  static last: FakeSource
  listeners: ((m: { data: string }) => void)[] = []
  closed = false
  url: string
  constructor(url: string) { this.url = url; FakeSource.last = this }
  addEventListener(_: string, fn: (m: { data: string }) => void) { this.listeners.push(fn) }
  close() { this.closed = true }
  send(seq: number, state: string, pct: number | null = null, message: string | null = null) {
    act(() => this.listeners.forEach((fn) => fn({ data: JSON.stringify({ seq, state, pct, message, at: '' }) })))
  }
}
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

test('shows each state once, moves the profiling percentage, and closes the stream at the end', () => {
  vi.stubGlobal('EventSource', FakeSource)
  const onEnd = vi.fn()
  render(<RunProgress runId="r1" onEnd={onEnd} />)
  const s = FakeSource.last
  expect(s.url).toBe('/api/runs/r1/events')
  s.send(1, 'queued')
  s.send(2, 'profiling', 10)
  s.send(3, 'profiling', 60)
  const items = () => screen.getAllByRole('listitem').map((li) => li.textContent)
  expect(items()).toEqual(['Queued', 'Profiling 60%'])
  expect(screen.getByText('Profiling 60%').className).toBe('current')
  expect(screen.getByRole('progressbar', { name: 'Profiling' }).getAttribute('aria-valuenow')).toBe('60')
  s.send(3, 'profiling', 60)  // a replayed event after a reconnect is ignored
  s.send(4, 'complete', null, 'Data card ready')
  expect(items()).toEqual(['Queued', 'Profiling 60%', 'Done'])
  expect(screen.queryByRole('progressbar')).toBeNull()  // gone once profiling ends
  expect(s.closed).toBe(true)
  expect(onEnd).toHaveBeenCalledWith(expect.objectContaining({ state: 'complete' }))
})

test('a failed run shows its reason', () => {
  vi.stubGlobal('EventSource', FakeSource)
  render(<RunProgress runId="r2" />)
  FakeSource.last.send(1, 'running')
  FakeSource.last.send(2, 'failed', null, 'DATE_AMBIGUOUS: confirm the format')
  expect(screen.getAllByRole('listitem')[1].className).toBe('failed')
  expect(screen.getByText(/DATE_AMBIGUOUS/)).toBeTruthy()
})
