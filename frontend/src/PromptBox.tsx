import { useEffect, type KeyboardEvent, type RefObject } from 'react'
import { flushSync } from 'react-dom'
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

export function PromptBox({ value, onChange, onSend, busy, suggestions, peek, max, box }: { value: string; onChange: (v: string) => void; onSend: () => void; busy: boolean; suggestions: string[]; peek: string | null; max: number; box: Box }) {
  const ready = value.trim().length >= 3
  const key = (e: KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); if (ready && !busy) onSend() }
    else if (e.key === 'Escape' && !busy && suggestions.includes(value)) onChange('')
  }
  return <div className="viz"><div className="prompt">
    <div className="box" aria-busy={busy}><textarea ref={box} rows={2} maxLength={max} aria-label="Ask about this file" placeholder={peek ?? `e.g. ${suggestions[0] ?? 'net sales by region last quarter'}`} value={value} readOnly={busy} onChange={(e) => onChange(e.target.value)} onKeyDown={key} />
      <footer><span className="muted">{ready || busy ? 'Enter sends, Shift+Enter adds a line' : 'Type or pick a question'}</span><button type="submit" aria-label={busy ? 'Working' : 'Ask'} disabled={busy || !ready}>{busy ? <i /> : <Icon name="up" />}</button></footer></div>
  </div></div>
}
