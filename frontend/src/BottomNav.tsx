import type { CSSProperties, KeyboardEvent } from 'react'
import { SCREENS, type Screen } from './route'

// One nav, two shapes in CSS: a sidebar from 64rem, a bar at the bottom below it. Labels always show; the pill slides by transform.
const ICONS: Record<Screen, string> = {
  chat: 'M5 5h14a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-8l-4 3v-3H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z',
  files: 'M4 7a1 1 0 0 1 1-1h4l2 2h8a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1z',
  board: 'M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z',
  links: 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
  settings: 'M4 7h10M18 7h2M4 17h4M12 17h8M16 5v4M10 15v4',
}

export function BottomNav({ current }: { current: Screen }) {
  const at = SCREENS.findIndex((s) => s.id === current)
  // arrows move focus along the bar, Home and End jump to its ends
  function onKeyDown(e: KeyboardEvent<HTMLElement>) {
    const links = [...e.currentTarget.querySelectorAll('a')]
    const i = links.indexOf(document.activeElement as HTMLAnchorElement)
    const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: links.length - 1 }[e.key]
    if (i < 0 || next === undefined) return
    e.preventDefault()
    links[(next + links.length) % links.length].focus()
  }
  return (
    <nav className="bottom-nav" aria-label="Screens" onKeyDown={onKeyDown}>
      <span className="nav-pill" style={{ '--at': at } as CSSProperties} aria-hidden="true" />
      {SCREENS.map((s) => (
        <a key={s.id} href={`#/${s.id}`} aria-current={s.id === current ? 'page' : undefined}>
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d={ICONS[s.id]} /></svg>
          {s.label}
        </a>
      ))}
    </nav>
  )
}
