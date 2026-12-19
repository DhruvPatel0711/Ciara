import type { MouseEvent } from 'react'
import { flushSync } from 'react-dom'
import { setMode, useMode } from './mode'
import { reducedMotion } from './motion'
import { Icon } from './viz'

let spreading: ViewTransition | null = null  // a second spread on top of a running one crashes the page in Edge, so the second press switches at once

/** 18. Dark mode on or off. The new theme spreads out from the button; pointing at it shows a small piece of that theme. */
export function BlobSwitch() {
  const mode = useMode(), next = mode === 'dark' ? 'light' : 'dark'
  function flip(e: MouseEvent) {
    const r = e.currentTarget.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2
    if (spreading || !document.startViewTransition || reducedMotion()) { spreading?.skipTransition(); return setMode(next) }
    const far = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y))
    const spread = spreading = document.startViewTransition(() => flushSync(() => setMode(next)))
    spread.finished.finally(() => { spreading = null })
    spread.ready.then(() => document.documentElement.animate(
      { clipPath: [`ellipse(0px 0px at ${x}px ${y}px)`, `ellipse(${far * 0.5}px ${far * 0.35}px at ${x - 40}px ${y + 30}px)`, `ellipse(${far * 1.2}px ${far * 1.2}px at ${x}px ${y}px)`] },
      { duration: 700, easing: 'ease-in-out', pseudoElement: '::view-transition-new(root)' })).catch(() => {})  // a second press skips the first spread
  }
  // color-scheme on the icon's box turns every colour inside it to the next theme
  return <div className="viz"><button type="button" role="switch" aria-checked={mode === 'dark'} aria-label="Dark mode" className="blob-btn" onClick={flip}><span className="peek" style={{ colorScheme: next }}><Icon name={mode === 'dark' ? 'sun' : 'moon'} /></span></button></div>
}
