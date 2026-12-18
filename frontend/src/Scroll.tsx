import { useEffect, useRef, type PointerEvent, type ReactNode, type RefObject } from 'react'

// Custom scrollbars. The box still scrolls natively (wheel, keys, touch); the bar only shows the position and can be dragged.
// `page` is the ruler from 21st.dev "Scroll Bars" (@radiumcoders), vertical, without its spring: a spring trails the page.
// The rest reuse a look from the 21 components: ticks (11, 16), cells (17), lolly (10), route (15), hatch (2, 8).
type Kind = 'page' | 'ticks' | 'cells' | 'lolly' | 'route' | 'hatch'

const box = (target?: RefObject<HTMLElement | null>) => target?.current ?? document.documentElement
const size = (el: HTMLElement, axis: 'x' | 'y') => (axis === 'y' ? [el.scrollTop, el.clientHeight, el.scrollHeight] : [el.scrollLeft, el.clientWidth, el.scrollWidth])

export function Bar({ kind, axis = 'y', target }: { kind: Kind; axis?: 'x' | 'y'; target?: RefObject<HTMLElement | null> }) {
  const bar = useRef<HTMLDivElement>(null), grab = useRef<number | null>(null)
  useEffect(() => {
    const el = box(target), from = target ? el : window
    const draw = () => {
      const [at, seen, all] = size(el, axis), s = bar.current
      if (!s) return  // a last resize can arrive after the bar has gone
      s.hidden = all - seen < 2
      s.style.setProperty('--from', String(at / all)); s.style.setProperty('--seen', String(seen / all)); s.style.setProperty('--at', String(at / Math.max(1, all - seen)))
    }
    const watch = new ResizeObserver(draw)
    watch.observe(el); watch.observe(target ? el.firstElementChild ?? el : document.body)
    from.addEventListener('scroll', draw, { passive: true }); draw()
    return () => { watch.disconnect(); from.removeEventListener('scroll', draw) }
  }, [axis, target])
  const where = (e: PointerEvent) => { const r = bar.current!.getBoundingClientRect(); return axis === 'y' ? (e.clientY - r.top) / r.height : (e.clientX - r.left) / r.width }
  const move = (e: PointerEvent) => { if (grab.current === null) return; const el = box(target); el.scrollTo({ [axis === 'y' ? 'top' : 'left']: (where(e) - grab.current) * size(el, axis)[2], behavior: 'instant' }) }
  // On the lit part the grip keeps its place under the pointer; elsewhere that spot becomes its middle
  const down = (e: PointerEvent) => { e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); const [at, seen, all] = size(box(target), axis), off = where(e) - at / all; grab.current = off >= 0 && off <= seen / all ? off : seen / all / 2; bar.current!.dataset.drag = ''; move(e) }
  const up = () => { grab.current = null; delete bar.current!.dataset.drag }
  return <div ref={bar} className={`bar-${kind} scrollbar`} data-axis={axis} aria-hidden="true" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}><i /><b /><u /></div>
}
/** A box with its own scrollbar. Give a label when nothing inside takes focus, so the keyboard can reach and scroll it. */
export function Scroll({ kind, axis, label, className = '', children }: { kind: Kind; axis?: 'x' | 'y'; label?: string; className?: string; children: ReactNode }) {
  const view = useRef<HTMLDivElement>(null)
  return <div className={`scroller ${className}`}><div ref={view} className="view" {...(label ? { role: 'region', 'aria-label': label, tabIndex: 0 } : {})}>{children}</div><Bar kind={kind} axis={axis} target={view} /></div>
}
