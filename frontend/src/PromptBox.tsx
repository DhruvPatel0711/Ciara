import { useEffect, useId, useRef, useState, type KeyboardEvent, type RefObject } from 'react'
import { flushSync } from 'react-dom'
import { DropdownMenu } from '@astryxdesign/core/DropdownMenu'
import { Switch } from '@astryxdesign/core/Switch'
import { getSpeechPack, listen, speechState } from './speech'
import { Icon, usePick } from './viz'

type Box = RefObject<HTMLTextAreaElement | null>
/** 19. Ready questions. Pointing at one shows it faintly in the box; picking it fills the box and puts the cursor there.
 *  They sit in the thread, not in the docked box, which would cover the answer behind it. */
export function Suggestions({ items, value, onChange, onPeek, busy, box }: { items: string[]; value: string; onChange: (v: string) => void; onPeek: (v: string | null) => void; busy: boolean; box: Box }) {
  const p = usePick()
  useEffect(() => onPeek(p.over === null ? null : items[p.over]), [p.over])
  const fill = (x: string) => {
    if (busy) return
    const next = value === x ? '' : x
    flushSync(() => onChange(next))
    box.current!.focus()
    box.current!.setSelectionRange(next.length, next.length)
  }
  return <div className="viz"><div className="prompt"><div role="group" aria-label="Suggested questions" data-picks="">{items.map((x, i) => <button key={x} {...p.item(i)} aria-pressed={value === x} onClick={() => fill(x)}>{x}</button>)}</div></div></div>
}

export type ToolItem = [key: string, label: string, whyNot?: string | null]
type Props = {
  value: string; onChange: (v: string) => void; onSend?: () => void  // no onSend: nothing to ask yet, but you can already type
  busy?: boolean; onStop?: () => void
  waiting?: string[]; onUnqueue?: (i: number) => void  // questions sent while one is worked on
  suggestions?: string[]; past?: string[]; placeholder?: string; max: number; box: Box
  tools?: ToolItem[]; onTool?: (key: string) => void
  filename?: string; onRemove?: (typed: string) => void; onAdd: () => void; onFile: (f: File) => void; adding?: boolean
  askFirst?: boolean; onAskFirst?: (on: boolean) => void
}
/** The question box. Enter sends, Shift+Enter adds a line, / lists the tools, up and down bring back earlier questions, Esc stops.
 *  It stays open for typing while Ciara works: what you send then waits its turn. */
export function Composer({ value, onChange, onSend, busy = false, onStop, waiting = [], onUnqueue, suggestions = [], past = [], placeholder, max, box, tools = [], onTool, filename, onRemove, onAdd, onFile, adding, askFirst, onAskFirst }: Props) {
  const id = useId(), [at, setAt] = useState(0), [shut, setShut] = useState(false), [back, setBack] = useState(-1)  // back: how many questions ago, -1 for your own words
  // the mic adds what it hears to the words already in the box; it runs on this computer or not at all
  const [mic, setMic] = useState<'off' | 'on' | 'pack'>('off'), [note, setNote] = useState<string | null>(null), hush = useRef<(() => void) | null>(null)
  useEffect(() => () => hush.current?.(), [])
  async function speak() {
    if (mic === 'on') return hush.current?.()
    if (mic === 'pack') { setNote('Getting the speech pack…'); setMic('off'); if (!await getSpeechPack()) return setNote('The speech pack could not be downloaded.') }
    const state = await speechState()
    if (state === 'no') { setNote('This browser cannot turn speech into text on this computer, and Ciara does not send your voice online.'); return box.current?.focus() }
    if (state === 'download') { setMic('pack'); return setNote('Your browser needs its speech pack, one download. Press the mic again to get it. After that nothing you say leaves this computer.') }
    const before = value.trim()
    setNote(null)
    try {
      hush.current = listen((heard) => change(`${before} ${heard}`.trim()), (problem) => { hush.current = null; setMic('off'); setNote(problem ?? null); box.current?.focus() })
      setMic('on')
    } catch { setNote('The microphone did not work.') }
  }
  const command = tools.length > 0 && value.startsWith('/') && !value.includes('\n')
  const found = command ? tools.filter(([, label]) => label.toLowerCase().includes(value.slice(1).trim().toLowerCase())) : []
  const listed = command && !shut, ready = !!onSend && !command && value.trim().length >= 3
  const change = (v: string) => { setAt(0); setShut(false); setBack(-1); onChange(v) }
  const pick = (t?: ToolItem) => { if (t && !t[2]) { change(''); onTool?.(t[0]) } }
  const recall = (to: number) => { setBack(to); flushSync(() => onChange(to < 0 ? '' : past[to])); box.current!.setSelectionRange(value.length + max, value.length + max) }
  const key = (e: KeyboardEvent) => {
    if (e.nativeEvent.isComposing) return
    const step = { ArrowUp: 1, ArrowDown: -1 }[e.key]
    if (listed && step) { e.preventDefault(); if (found.length) setAt((at - step + found.length) % found.length) }
    else if (listed && (e.key === 'Enter' || e.key === 'Tab') && !e.shiftKey && found.length) { e.preventDefault(); pick(found[at]) }
    else if (listed && e.key === 'Escape') setShut(true)
    else if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); if (ready) onSend!() }
    else if (e.key === 'Escape') { if (busy) onStop?.(); else if (suggestions.includes(value)) change('') }
    else if (step && (value === '' || back >= 0) && back + step >= -1 && back + step < past.length) { e.preventDefault(); recall(back + step) }
  }
  useEffect(() => { document.getElementById(`${id}-${at}`)?.scrollIntoView?.({ block: 'nearest' }) }, [at])
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (ready) onSend!() }} className="composer viz">
      {waiting.length > 0 && <ol className="waiting plain" aria-label="Asked next">{waiting.map((q, i) => <li key={`${i}${q}`}><span>{q}</span><button type="button" aria-label={`Do not ask: ${q}`} onClick={() => onUnqueue?.(i)}>✕</button></li>)}</ol>}
      {listed && <div className="commands">
        {found.length ? <ul role="listbox" id={id} aria-label="Tools" className="plain">{found.map((t, i) => (
          <li key={t[0]} id={`${id}-${i}`} role="option" aria-selected={i === at} aria-disabled={!!t[2]} onPointerMove={() => setAt(i)} onPointerDown={(e) => { e.preventDefault(); pick(t) }}><b>{t[1]}</b>{t[2] && <small>{t[2]}</small>}</li>))}</ul>
          : <p role="status">No tool has that name.</p>}
      </div>}
      <div className="prompt"><div className="box" aria-busy={busy}>
        <textarea ref={box} rows={1} maxLength={max} aria-label="Ask about this file" placeholder={placeholder ?? `e.g. ${suggestions[0] ?? 'net sales by region last quarter'}`} value={value}
          onChange={(e) => change(e.target.value)} onKeyDown={key} onPaste={(e) => { const f = e.clipboardData?.files?.[0]; if (f) { e.preventDefault(); onFile(f) } }}
          {...(listed && found.length ? { 'aria-controls': id, 'aria-activedescendant': `${id}-${at}`, 'aria-autocomplete': 'list' as const } : {})} title="Enter sends, Shift+Enter adds a line, / lists the tools" />
        <footer>
          <button type="button" className="mini" aria-label="Add a file" title="Add a file" disabled={adding} onClick={onAdd}><Icon name="plus" /></button>
          {tools.length > 0 && <DropdownMenu button={{ label: 'Run a tool', size: 'sm', variant: 'ghost' }} hasChevron
            items={tools.map(([k, label, whyNot]) => ({ id: k, label, isDisabled: !!whyNot, description: whyNot ?? undefined, onClick: () => onTool?.(k) }))} />}
          {filename && <span className="file-chip" title="The file this chat asks about"><span>{filename}</span>
            {onRemove && <button type="button" aria-label={`Remove ${filename} from this chat`} title="Remove from this chat. The file stays in Files." onClick={() => onRemove(value)}>✕</button>}</span>}
          <span className="end">
            {onAskFirst && <Switch label="Ask me first" size="sm" value={!!askFirst} onChange={onAskFirst} />}
            <button type="button" className="mini mic" aria-label={mic === 'on' ? 'Stop listening' : 'Speak your question'} title={mic === 'on' ? 'Stop listening' : 'Speak your question'} aria-pressed={mic === 'on'} onClick={speak}><Icon name="mic" /></button>
            {busy && !ready ? <button type="button" className="send" aria-label="Stop" title="Stop (Esc)" onClick={onStop}><b /></button>
              : <button type="submit" className="send" aria-label="Ask" title={busy ? 'Ask this next' : undefined} disabled={!ready}><Icon name="up" /></button>}
          </span>
        </footer>
      </div></div>
      {(note || mic === 'on') && <p className="mic-note" role="status">{mic === 'on' ? 'Listening… press the mic to stop.' : note}</p>}
    </form>
  )
}
