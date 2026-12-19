import { useEffect, useRef, type PointerEvent, type ReactNode, type RefObject } from 'react'

// Two scrollbars. The page has a ruler whose ticks light up where you are, from 21st.dev "Scroll Bars" (@radiumcoders). Every box
// inside it has one quiet look: a rounded bar with a striped grip. Both scroll natively (wheel, keys, touch) and can be dragged.
// Boxes that are not ours (text fields, pop-up lists) use the browser's thin bar in the same colours, see index.css.
type Axis = 'x' | 'y'
const size = (el: HTMLElement, axis: Axis) => (axis === 'y' ? [el.scrollTop, el.clientHeight, el.scrollHeight] : [el.scrollLeft, el.clientWidth, el.scrollWidth])

export function Bar({ axis = 'y', page, target }: { axis?: Axis; page?: boolean; target: RefObject<HTMLElement | null> }) {
  const bar = useRef<HTMLDivElement>(null), grab = useRef<number | null>(null)
  useEffect(() => {
    const el = target.current!
    const draw = () => {
      const [at, seen, all] = size(el, axis), s = bar.current
      if (!s) return  // a last resize can arrive after the bar has gone
      s.hidden = all - seen < 2
      s.style.setProperty('--from', String(at / all)); s.style.setProperty('--seen', String(seen / all)); s.style.setProperty('--at', String(at / Math.max(1, all - seen)))
    }
    const watch = new ResizeObserver(draw)
    const follow = () => { watch.disconnect(); watch.observe(el); for (const c of el.children) watch.observe(c); draw() }
    const swap = new MutationObserver(follow)  // a screen can replace its whole content
    swap.observe(el, { childList: true })
    el.addEventListener('scroll', draw, { passive: true }); follow()
    return () => { watch.disconnect(); swap.disconnect(); el.removeEventListener('scroll', draw) }
  }, [axis, target])
  const where = (e: PointerEvent) => { const r = bar.current!.getBoundingClientRect(); return axis === 'y' ? (e.clientY - r.top) / r.height : (e.clientX - r.left) / r.width }
  const move = (e: PointerEvent) => { if (grab.current === null) return; const el = target.current!; el.scrollTo({ [axis === 'y' ? 'top' : 'left']: (where(e) - grab.current) * size(el, axis)[2], behavior: 'instant' }) }
  // On the lit part the grip keeps its place under the pointer; elsewhere that spot becomes its middle
  const down = (e: PointerEvent) => { e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); const [at, seen, all] = size(target.current!, axis), off = where(e) - at / all; grab.current = off >= 0 && off <= seen / all ? off : seen / all / 2; bar.current!.dataset.drag = ''; move(e) }
  const up = () => { grab.current = null; delete bar.current!.dataset.drag }
  return <div ref={bar} className="scrollbar" data-axis={axis} data-page={page || undefined} aria-hidden="true" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}><i /><b /><u /></div>
}

/** A table wider than its box turns into one block per row, each value beside its column name, so nothing needs scrolling sideways. */
function useFold(view: RefObject<HTMLElement | null>, on: boolean) {
  useEffect(() => {
    const el = view.current!
    if (!on) return
    let was = -1
    const fit = () => {
      was = el.clientWidth
      delete el.dataset.folded
      const table = el.querySelector('table')
      if (!table || el.scrollWidth <= el.clientWidth + 1) return
      const names = [...table.querySelectorAll('thead tr:last-child > *')].map((h) => h.textContent?.trim() ?? '')
      for (const row of table.querySelectorAll('tbody tr')) [...row.children].forEach((c, i) => c.setAttribute('data-label', names[i] ?? ''))
      el.dataset.folded = ''
    }
    const size = new ResizeObserver(() => { if (el.clientWidth !== was) fit() }), rows = new MutationObserver(fit)
    size.observe(el); rows.observe(el, { childList: true, subtree: true })
    return () => { size.disconnect(); rows.disconnect() }
  }, [on, view])
}

/** A box with its own bar, one per direction it may scroll. Give a label when nothing inside takes focus, so the keyboard
 *  can reach and scroll it. */
export function Scroll({ axis = 'y', label, className = '', children }: { axis?: Axis | 'both'; label?: string; className?: string; children: ReactNode }) {
  const view = useRef<HTMLDivElement>(null)
  useFold(view, axis !== 'y')
  return <div className={`scroller ${className}`} data-axis={axis}><div ref={view} className="view" {...(label ? { role: 'region', 'aria-label': label, tabIndex: 0 } : {})}>{children}</div>
    {axis !== 'x' && <Bar axis="y" target={view} />}{axis !== 'y' && <Bar axis="x" target={view} />}</div>
}
