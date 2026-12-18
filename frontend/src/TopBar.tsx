import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import type { DatasetSummary } from './api'
import { LogoMark } from './Logo'
import { DecryptedText } from './motion'
import { SCREENS, type Screen } from './route'
import { Scroll } from './Scroll'
import { Icon, on } from './viz'

type Item = { key: string; text: string; note?: string; current: boolean; go: () => void }

/** A word in the path that opens a short menu. Arrows walk it, Home and End jump, Escape closes and gives the focus back. */
function Crumb({ label, text, items, strong }: { label: string; text: string; items: Item[]; strong?: boolean }) {
  const [open, setOpen] = useState(false), box = useRef<HTMLDivElement>(null), id = useId()
  const links = () => [...box.current!.querySelectorAll<HTMLElement>('[role=menuitemradio]')]
  useEffect(() => {
    if (!open) return
    (links().find((x) => x.getAttribute('aria-checked') === 'true') ?? links()[0])?.focus({ preventScroll: false })
    const away = (e: PointerEvent) => { if (!box.current!.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('pointerdown', away)
    return () => document.removeEventListener('pointerdown', away)
  }, [open])
  const close = () => { setOpen(false); box.current!.querySelector('button')!.focus() }
  const key = (e: KeyboardEvent) => {
    if (!open) { if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true) } return }
    if (e.key === 'Escape') { e.preventDefault(); return close() }
    if (e.key === 'Tab') return setOpen(false)
    const all = links(), i = all.indexOf(document.activeElement as HTMLElement), to = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: all.length - 1 }[e.key]
    if (to !== undefined) { e.preventDefault(); all[(to + all.length) % all.length].focus() }
  }
  return <div className="crumb" ref={box} onKeyDown={key}>
    <button type="button" aria-label={`${label}: ${text}`} aria-haspopup="menu" aria-expanded={open} aria-controls={id} title={text} data-strong={on(strong)} onClick={() => setOpen(!open)}><span>{text}</span><Icon name="down" /></button>
    {open && <div className="crumb-menu"><Scroll><div id={id} role="menu" aria-label={label}>{items.map((x) => <button key={x.key} type="button" role="menuitemradio" aria-checked={x.current} tabIndex={-1} onClick={() => { close(); x.go() }}><span>{x.text}</span>{x.note && <small>{x.note}</small>}</button>)}</div></Scroll></div>}
  </div>
}

/** The line at the top: the logo goes to Chat, the screen and the file are menus. It does the same jobs as the bar below from
 *  where you are reading, and it is the only place that switches the file without leaving the screen. */
export function TopBar({ screen, go, file, files, openFile, children }: { screen: Screen; go: (s: Screen) => void; file: DatasetSummary | null; files: DatasetSummary[]; openFile: (d: DatasetSummary) => void; children?: ReactNode }) {
  return (
    <header className="topbar">
      <h1 aria-label="Ciara"><a href="#/chat" aria-label="Ciara, go to Chat"><LogoMark /><DecryptedText text="Ciara" /></a></h1>
      <div className="viz path">
        <i aria-hidden="true">›</i>
        <Crumb label="Screen" text={SCREENS.find((s) => s.id === screen)!.label} items={SCREENS.map((s) => ({ key: s.id, text: s.label, current: s.id === screen, go: () => go(s.id) }))} />
        {file && <><i aria-hidden="true">›</i>
          <Crumb strong label="File" text={file.filename} items={files.map((d) => ({ key: d.id, text: d.filename, note: d.row_count != null ? `${d.row_count.toLocaleString('en-IN')} rows` : undefined, current: d.id === file.id, go: () => openFile(d) }))} /></>}
      </div>
      {children}
    </header>
  )
}
