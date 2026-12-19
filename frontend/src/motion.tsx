// U7 motion pieces, ported from React Bits (https://reactbits.dev) without their motion/gsap dependencies.
// The CSS-only pieces (Fade Content, Animated List, Star Border) live in index.css.
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'

const ENTRANCE_MS = 600  // DESIGN.md exception: one-time entrances (Count Up, Decrypted Text) may run 600 ms

// No matchMedia counts as reduce, so old browsers see final values at once
export function reducedMotion() {
  return !window.matchMedia || window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

function useTween(onFrame: (t: number) => void, deps: unknown[]) {
  useEffect(() => {
    if (reducedMotion()) { onFrame(1); return }
    let raf = 0
    const start = performance.now()
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / ENTRANCE_MS)
      onFrame(t)
      if (t < 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, deps)
}

const NUMBER = /\d[\d,]*(?:\.\d+)?/g
const NOT_A_FIGURE = /\d{4}-\d{2}|\d:\d|[A-Za-z_]\d/  // dates, times and codes such as INV001 are not amounts
const numbersIn = (text: string) => (text.match(NUMBER) ?? []).map((m) => Number(m.replaceAll(',', '')))
/** The text with each number part of the way from `from` to its own value, in the same en-IN format and decimals. */
export function countAt(text: string, from: number[], t: number) {
  let i = 0
  return text.replace(NUMBER, (m) => {
    const to = Number(m.replaceAll(',', '')), start = from[i++] ?? 0, places = m.split('.')[1]?.length ?? 0
    return (start + (to - start) * t).toLocaleString('en-IN', { minimumFractionDigits: places, maximumFractionDigits: places })
  })
}

// Count: every number in the text runs from what was shown before (zero at first) and ends on the exact text.
// It writes to the element, not through React state, so a table of them costs one text write per cell and frame.
export function Count({ children, ms = ENTRANCE_MS, delay = 0 }: { children: ReactNode; ms?: number; delay?: number }) {
  const text = [children].flat(3).filter((c) => typeof c === 'string' || typeof c === 'number').join('')
  const el = useRef<HTMLSpanElement | null>(null), shown = useRef<number[]>([])
  const still = reducedMotion() || !/\d/.test(text) || NOT_A_FIGURE.test(text)
  const [moving, setMoving] = useState(!still)
  useLayoutEffect(() => {
    const to = numbersIn(text), from = shown.current.length === to.length ? shown.current : to.map(() => 0)
    if (still || to.every((x, i) => x === from[i])) { shown.current = to; setMoving(false); return }
    shown.current = from
    setMoving(true)
    let raf = 0
    const start = performance.now() + delay
    const tick = (now: number) => {
      const t = Math.min(1, Math.max(0, (now - start) / ms)), ease = 1 - (1 - t) ** 3
      shown.current = to.map((x, i) => from[i] + (x - from[i]) * ease)
      if (el.current) el.current.textContent = t === 1 ? text : countAt(text, from, ease)
      if (t < 1) raf = requestAnimationFrame(tick)
      else setMoving(false)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [text, still, ms, delay])
  // While moving, screen readers get only the final value; once settled it is plain text. A lone number also holds its final width.
  if (moving && !/\s/.test(text)) return <span className="hold"><span>{text}</span><span aria-hidden="true" className="counting" ref={(n) => { el.current = n; if (n) n.textContent = countAt(text, shown.current, 0) }} /></span>
  return moving
    ? <><span aria-hidden="true" className="counting" ref={(n) => { el.current = n; if (n) n.textContent = countAt(text, shown.current, 0) }} /><span className="sr-only">{text}</span></>
    : <>{text}</>
}
export const CountUp = ({ value, format }: { value: number; format: (x: number) => string }) => <Count>{format(value)}</Count>

const GLYPHS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'

// Decrypted Text: scrambles once on mount, revealing left to right; the accessible name is always the text
export function DecryptedText({ text }: { text: string }) {
  const [shown, setShown] = useState(() => (reducedMotion() ? text : text.replace(/\S/g, '·')))
  useTween((t) => {
    const revealed = Math.floor(t * text.length)
    setShown(text.split('').map((c, i) => (i < revealed || c === ' ' ? c : GLYPHS[Math.floor(Math.random() * GLYPHS.length)])).join(''))
  }, [text])
  return <span aria-hidden="true">{shown}</span>
}

// W3 pacing (DESIGN.md exception): the working state lasts at least MIN_WORK_MS; the answer reveals word by word
export const MIN_WORK_MS = 800
const WORD_MS = 90, REVEAL_CAP_MS = 2500, FADE_MS = 200

/** Delay between words and the whole reveal, capped so a long sentence still lands within REVEAL_CAP_MS. */
export function wordPace(words: number) {
  const step = Math.min(WORD_MS, (REVEAL_CAP_MS - FADE_MS) / Math.max(words, 1))
  return { step, total: Math.round(step * Math.max(words - 1, 0) + FADE_MS) }
}

/** Resolves after ms, or at once under reduced motion. */
export const pause = (ms: number) => new Promise<void>((done) => (reducedMotion() ? done() : setTimeout(done, ms)))

// Word-by-word answer: words fade in (opacity, hidden from screen readers); when the reveal ends the plain sentence
// replaces them inside the live region, so it is announced once
// `children` is the settled form of the same sentence, for example with numbers that link to their cells.
const AMOUNT = /₹|%|\d,\d|\d\.\d/  // a year or "Q3" in the sentence does not count up
export function Reveal({ text, children }: { text: string; children?: ReactNode }) {
  const [done, setDone] = useState(reducedMotion)
  const words = text.split(' ')
  const { step, total } = wordPace(words.length)
  useEffect(() => {
    if (done) return
    const t = setTimeout(() => setDone(true), total)
    return () => clearTimeout(t)
  }, [done, total])
  return (
    <span aria-live="polite">
      {done ? children ?? text : words.map((w, i) => (
        <span key={i} aria-hidden="true" className="word" style={{ animationDelay: `${Math.round(i * step)}ms` }}>{AMOUNT.test(w) ? <Count delay={i * step} ms={Math.min(ENTRANCE_MS, total - i * step)}>{w}</Count> : w}{i < words.length - 1 ? ' ' : ''}</span>
      ))}
    </span>
  )
}
