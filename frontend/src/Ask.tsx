import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { CodeBlock } from '@astryxdesign/core/CodeBlock'
import { TextArea } from '@astryxdesign/core/TextArea'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Busy } from './Busy'
import { MIN_WORK_MS, pause } from './motion'
import { api, Refusal, type Plan, type Run } from './api'
import { Options, PlannerBadge, Result } from './Results'
import { RunProgress } from './RunProgress'
import { Composer, Suggestions, type ToolItem } from './PromptBox'

export const MAX = 300  // the question box limit; TextInput has no maxLength prop
const short = (s: string) => s.slice(0, MAX)

/** One chat message. App keeps each file's thread on this computer, until the user deletes it. */
export type Msg =
  | { id: string; role: 'user'; text: string }
  | { id: string; role: 'plan'; plan: Plan; state: 'open' | 'ran' | 'cancelled' }
  | { id: string; role: 'run'; run: Run; pinned?: boolean }
  | { id: string; role: 'error'; text: string; options?: string[] }  // options: the server said no and offers questions that work
type Update = (f: (m: Msg[]) => Msg[]) => void
let nextId = 1
type New<T> = T extends unknown ? Omit<T, 'id'> : never
const msg = (m: New<Msg>) => ({ ...m, id: `${Date.now().toString(36)}-${nextId++}` }) as Msg

// Chat (21st "Message Thread", "AI Suggestions" and "Assistant Composer" structure, ported to Astryx and CSS):
// question, plan with Run, run progress and the result are messages; the composer sits under the thread.
// V6: the analysis tools are composer actions; `tool` draws one tool's form inline in the thread, and its run returns
// through `done` as a message.
type ToolForm = (tool: string, done: (run: Run, label: string) => void, close: () => void) => ReactNode
export function Ask({ datasetId, suggestions = [], filename, thread, onThread, tools = [], tool, draft = '', onDraft, onDelete, heading, onRemove, onAdd, onFile, adding }:
  { datasetId: string; suggestions?: string[]; filename?: string; thread?: Msg[]; onThread?: Update; tools?: ToolItem[]; tool?: ToolForm; draft?: string; onDraft?: () => void; onDelete?: () => void; heading?: ReactNode; onRemove?: (typed: string) => void; onAdd?: () => void; onFile?: (f: File) => void; adding?: boolean }) {
  const [own, setOwn] = useState<Msg[]>([])
  const msgs = thread ?? own
  const update: Update = onThread ?? ((f) => setOwn(f))
  const [question, setQuestion] = useState(short(draft))  // "Ask again" on the Board brings its question along
  useEffect(() => { if (draft) onDraft?.() }, [])  // used once, so coming back later starts empty
  const [busy, setBusy] = useState<'planning' | 'running' | null>(null)
  const [askFirst, setAskFirst] = useState(() => localStorage.getItem('ciara.askFirst') !== 'off')
  const [editing, setEditing] = useState<string | null>(null)
  const [running, setRunning] = useState<string | null>(null)
  const [form, setForm] = useState<string | null>(null)
  const [leaving, setLeaving] = useState(false)  // Delete chat asks once more
  const [waiting, setWaiting] = useState<string[]>([])  // sent while a question was being worked on
  const job = useRef(0)  // Stop moves it on, so an answer that still comes is not shown
  const end = useRef<HTMLDivElement>(null), box = useRef<HTMLTextAreaElement>(null)
  const [peek, setPeek] = useState<string | null>(null), ready = suggestions.slice(0, 3)
  const open = msgs.findLast((m) => m.role === 'plan' && m.state === 'open') as Extract<Msg, { role: 'plan' }> | undefined
  const last = msgs.findLast((m) => m.role === 'plan' || m.role === 'run')
  const after = last?.role === 'run' ? last.run.run_id : last?.role === 'plan' ? last.plan.plan_id : undefined  // what 'now by city' changes
  const past = [...new Set(msgs.flatMap((m) => (m.role === 'user' ? [m.text] : [])).reverse())]  // newest first
  const asked = msgs.findLast((m) => m.role === 'user')?.text ?? question

  const add = (...ms: New<Msg>[]) => {
    update((cur) => [...cur, ...ms.map(msg)])
    requestAnimationFrame(() => end.current?.scrollIntoView?.({ block: 'nearest' }))
  }
  const setPlan = (id: string, change: Partial<Extract<Msg, { role: 'plan' }>>) =>
    update((cur) => cur.map((m) => (m.id === id && m.role === 'plan' ? { ...m, ...change } : m)))

  async function step<T>(kind: 'planning' | 'running', fn: () => Promise<T>, late?: (out: T) => void): Promise<T | undefined> {
    const mine = ++job.current
    setBusy(kind)
    try {
      const [out] = await Promise.all([fn(), pause(MIN_WORK_MS)])  // W3: the working state is seen, not flashed
      if (mine === job.current) return out
      late?.(out)
    } catch (err) {
      if (mine === job.current) add(err instanceof Refusal ? { role: 'error', text: err.said, options: err.options ?? [] } : { role: 'error', text: (err as Error).message })
    } finally {
      if (mine === job.current) setBusy(null)
    }
  }

  /** Ciara stops waiting. A calculation already sent to the server may still end there, so the words say where to find it. */
  function stop() {
    job.current++
    if (running && open) setPlan(open.id, { state: 'ran' })
    add({ role: 'error', text: busy === 'planning' ? 'Stopped. Nothing was calculated.' : 'Stopped. If the calculation still finishes, it is listed on the Dashboard under Your questions.', options: [] })
    setBusy(null)
    setRunning(null)
  }

  function openTool(k: string) {
    setForm(k)
    requestAnimationFrame(() => end.current?.scrollIntoView?.({ block: 'nearest' }))
  }

  function send() {
    const q = question.trim()
    setQuestion('')
    if (busy === null) ask(q)
    else setWaiting((w) => [...w, q])
  }
  // what waits is asked once the last answer is in; a plan that needs your yes is never pushed aside
  useEffect(() => {
    if (busy !== null || open || waiting.length === 0) return
    const t = setTimeout(() => { setWaiting(waiting.slice(1)); ask(waiting[0]) })  // a moment later, so a plan that just came in is seen first
    return () => clearTimeout(t)
  }, [busy, open, waiting])

  async function ask(text: string) {
    const q = text.trim()
    if (busy !== null || q.length < 3) return
    if (open) setPlan(open.id, { state: 'cancelled' })  // a new question replaces an unanswered plan
    setEditing(null)
    add({ role: 'user', text: q })
    if (askFirst) {
      const p = await step('planning', () => api.plan(datasetId, q, after), (late) => { api.cancel(late.plan_id).catch(() => {}) })
      if (p) add({ role: 'plan', plan: p, state: 'open' })
      return
    }
    const r = await step('running', () => api.ask(datasetId, q, after))
    if (r && r.kind === 'plan') add({ role: 'plan', plan: r, state: 'open' })  // personal data read by the AI: the server always stops at the plan
    else if (r) add({ role: 'run', run: r })
  }

  function toggleAskFirst(on: boolean) {
    setAskFirst(on)
    localStorage.setItem('ciara.askFirst', on ? 'on' : 'off')
  }

  async function saveEdit() {
    if (!open || editing === null) return
    const change = open.plan.action.action === 'sql' ? { sql: editing } : { question: editing }
    const p = await step('planning', () => api.edit(open.plan.plan_id, change), (late) => setPlan(open.id, { plan: late }))
    if (p) {
      setPlan(open.id, { plan: p })
      setEditing(null)
    }
  }

  async function approve() {
    if (!open) return
    const mine = job.current + 1
    setRunning(open.plan.plan_id)
    const r = await step('running', () => api.approve(open.plan.plan_id))
    if (r || job.current === mine) setRunning(null)
    if (r) {
      setPlan(open.id, { state: 'ran' })
      add({ role: 'run', run: r })
    }
  }

  async function cancel() {
    if (!open) return
    await step('running', () => api.cancel(open.plan.plan_id))
    setPlan(open.id, { state: 'cancelled' })
    setEditing(null)
  }

  function planView(m: Extract<Msg, { role: 'plan' }>) {
    const { plan } = m
    if (m.state !== 'open') {
      return (
        <div className="bubble ciara">
          <p className="muted">{m.state === 'ran' ? 'Plan run' : 'Plan cancelled'}: {plan.steps.join(' ')}</p>
        </div>
      )
    }
    return (
      <div className="bubble ciara plan stack" role="region" aria-label="Plan to approve">
        <PlannerBadge planner={plan.planner} />
        <p><b>Here is what I will do.</b> Nothing is calculated until you press Run.</p>
        <ol className="paced">{plan.steps.map((s, i) => <li key={s} style={{ animationDelay: `${i * 250}ms` }}>{s}</li>)}</ol>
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
                  onClick={() => setEditing(plan.action.action === 'sql' ? plan.action.sql : asked)} />
              </>
            : <>
                <Button variant="primary" label="Save plan" onClick={saveEdit} isDisabled={busy !== null || editing.trim().length < 3} />
                <Button label="Keep this plan" onClick={() => setEditing(null)} />
              </>}
          <Button variant="ghost" label="Cancel" onClick={cancel} isDisabled={busy !== null} />
        </div>
      </div>
    )
  }

  return (
    <section className="ask chat-thread stack" aria-label="Ask a question">
      <div className="card-head">{heading}
        {onDelete && msgs.length > 0 && (leaving
          ? <span className="row" role="group" aria-label="Delete this chat for good?">
              <Button size="sm" variant="destructive" label="Delete for good" isDisabled={busy !== null} onClick={() => { setLeaving(false); onDelete() }} />
              <Button size="sm" label="Keep it" onClick={() => setLeaving(false)} />
            </span>
          : <Button size="sm" variant="ghost" label="Delete chat" onClick={() => setLeaving(true)} />)}
      </div>
      {msgs.length > 0 && (
        <ol className="thread plain" aria-label="Conversation">
          {msgs.map((m) => (
            <li key={m.id} className={`msg ${m.role === 'user' ? 'from-you' : 'from-ciara'}`}>
              {m.role === 'user' && <p className="bubble you"><span className="sr-only">You asked: </span>{m.text}</p>}
              {m.role === 'plan' && planView(m)}
              {m.role === 'run' && (
                <div className="bubble ciara">
                  <Result run={m.run} pinned={m.pinned} onAsk={busy === null ? ask : undefined} onTool={openTool}
                    onPinned={() => update((cur) => cur.map((x) => (x.id === m.id ? { ...x, pinned: true } : x)))} />
                </div>
              )}
              {m.role === 'error' && m.options && (
                <div role="status" className="bubble ciara stack"><p>{m.text}</p>
                  {m.options.length > 0 && <Options label="Try one of these" items={m.options} onPick={ask} off={busy !== null} />}</div>
              )}
              {m.role === 'error' && !m.options && <div role="alert" className="bubble ciara"><Banner status="error" title="That did not work" description={m.text} collapsible={false} /></div>}
            </li>
          ))}
        </ol>
      )}
      {form && tool && (
        <div className="bubble ciara tool-sheet">
          {tool(form, (run, label) => { setForm(null); add({ role: 'user', text: `Ran ${label}` }, { role: 'run', run }) }, () => setForm(null))}
        </div>
      )}
      {busy && !running && <p className="working"><Busy activity={busy === 'planning' ? 'plan' : 'calc'} /></p>}
      {running && <RunProgress runId={running} size={64} />}
      {ready.length > 0 && <Suggestions items={ready} value={question} onChange={(v) => setQuestion(short(v))} onPeek={setPeek} busy={false} box={box} />}
      <div ref={end} />

      <Composer value={question} onChange={(v) => setQuestion(short(v))} onSend={send} busy={busy !== null} onStop={stop} waiting={waiting} onUnqueue={(i) => setWaiting(waiting.filter((_, k) => k !== i))}
        suggestions={ready} past={past} placeholder={peek ?? undefined} max={MAX} box={box} tools={tool ? tools : []} onTool={openTool} filename={filename} onRemove={onRemove}
        onAdd={() => onAdd?.()} onFile={(f) => onFile?.(f)} adding={adding} askFirst={askFirst} onAskFirst={toggleAskFirst} />
    </section>
  )
}
