// U7 motion pieces, ported from React Bits (https://reactbits.dev) without their motion/gsap dependencies.
// The CSS-only pieces (Dot Grid, Fade Content, Animated List, Star Border) live in index.css.
import { useEffect, useRef, useState, type ReactNode } from 'react'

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

// Count Up: tweens from the previous value to the new one; the last frame is format(value) exactly
export function CountUp({ value, format }: { value: number; format: (x: number) => string }) {
  const from = useRef(0)
  const [shown, setShown] = useState(() => (reducedMotion() ? value : 0))
  useTween((t) => {
    const ease = 1 - (1 - t) ** 3
    setShown(t === 1 ? value : from.current + (value - from.current) * ease)
    if (t === 1) from.current = value
  }, [value])
  // While moving, screen readers get only the final value; once settled the span is plain text
  return shown === value ? <>{format(value)}</> : <><span aria-hidden="true">{format(shown)}</span><span className="sr-only">{format(value)}</span></>
}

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
export function Reveal({ text }: { text: string }) {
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
      {done ? text : words.map((w, i) => (
        <span key={i} aria-hidden="true" className="word" style={{ animationDelay: `${Math.round(i * step)}ms` }}>{w}{i < words.length - 1 ? ' ' : ''}</span>
      ))}
    </span>
  )
}

// Spotlight Card: a soft accent glow that follows the pointer (CSS in index.css, off under reduced motion)
export function Spotlight({ children }: { children: ReactNode }) {
  return (
    <div className="spotlight" onPointerMove={(e) => {
      const r = e.currentTarget.getBoundingClientRect()
      e.currentTarget.style.setProperty('--mx', `${e.clientX - r.left}px`)
      e.currentTarget.style.setProperty('--my', `${e.clientY - r.top}px`)
    }}>{children}</div>
  )
}
