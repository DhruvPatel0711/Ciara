// X6f: theme proposals. The same small app in each theme, light and dark, in whichever palette is chosen above.
// A theme is only CSS variables and a few rules on [data-look] (looks.css), so the picked ones can move into the app as they are.
import { useState, type CSSProperties } from 'react'

export const LOOKS: { id: string; name: string; words: string; parts: string }[] = [
  { id: 'sierra', name: 'Sierra', words: 'Today’s look, for comparison.', parts: 'System font, round cards, plain page, hatched bars' },
  { id: 'ledger', name: 'Ledger', words: 'An account book: ruled paper, book type, double lines under totals.', parts: 'Constantia, square corners, ruled page, thin solid bars' },
  { id: 'blueprint', name: 'Blueprint', words: 'A technical drawing: grid paper, narrow type, corner marks.', parts: 'Bahnschrift, sharp corners, grid page, outlined bars with hatching' },
  { id: 'terminal', name: 'Terminal', words: 'A console: one fixed-width font, flat panels, stepped lines.', parts: 'Cascadia Mono, small corners, flat page, bars made of blocks' },
  { id: 'loom', name: 'Loom', words: 'Handwoven cloth: a fine weave, stitched edges, running-stitch lines.', parts: 'Candara, soft corners, woven page, chevron bars' },
  { id: 'pebble', name: 'Pebble', words: 'Smooth and raised: very round, soft shadows, no borders.', parts: 'Segoe UI Variable, very round, plain page with shadows, pill bars and a filled curve' },
]
const REGIONS = [['North', 81, '₹80.6L'], ['West', 74, '₹74.3L'], ['South', 62, '₹61.5L'], ['East', 32, '₹31.9L']] as const
const MONTHS = [28, 41, 36, 52, 47, 63, 58, 74]
const px = (i: number) => 4 + (i * 292) / (MONTHS.length - 1), py = (v: number) => 92 - v
const straight = MONTHS.map((v, i) => `${i ? 'L' : 'M'}${px(i)} ${py(v)}`).join('')
const step = MONTHS.map((v, i) => (i ? `H${px(i)}V${py(v)}` : `M${px(0)} ${py(v)}`)).join('')
const smooth = MONTHS.map((v, i) => { if (!i) return `M${px(0)} ${py(v)}`; const m = (px(i - 1) + px(i)) / 2; return `C${m} ${py(MONTHS[i - 1])} ${m} ${py(v)} ${px(i)} ${py(v)}` }).join('')
const LINE: Record<string, string> = { terminal: step, pebble: smooth, loom: smooth }

// The theme's own neutrals, set here and not in the CSS: a sample can be dark on a light page, and the CSS build rewrites light-dark()
const INK = { light: ['#14161C', '#5A6070', '#F06A3C'], dark: ['#E8EAF0', '#9BA1AE', '#FF8A5B'] }
function MiniApp({ look, mode }: { look: string; mode: 'light' | 'dark' }) {
  const line = LINE[look] ?? straight
  const [text, quiet, warm] = INK[mode]
  return <div className="look" data-look={look} style={{ colorScheme: mode, '--color-text-primary': text, '--color-text-secondary': quiet, '--color-warning': warm } as CSSProperties} role="img" aria-label={`${LOOKS.find((l) => l.id === look)!.name}, ${mode}`}>
    <div className="look-top"><b>Ciara</b><span>› Dashboard › sales.csv</span></div>
    <div className="look-card"><h4>Net sales by region</h4><p className="look-big">₹2,48,31,620</p><small>North is highest, 32.5% of the total</small>
      <div className="look-bars">{REGIONS.map(([name, h, text], i) => <div key={name}><em>{text}</em><i data-top={i === 0 || undefined} style={{ '--h': h } as CSSProperties} /><span>{name}</span></div>)}</div></div>
    <div className="look-card"><h4>Month by month</h4><svg viewBox="0 0 300 100" aria-hidden="true">{[20, 44, 68, 92].map((y) => <line key={y} x1="0" x2="300" y1={y} y2={y} className="look-grid" />)}
      <path className="look-area" d={`${line}V92H${px(0)}Z`} /><path className="look-line" d={line} />{MONTHS.map((v, i) => <rect key={i} className="look-dot" x={px(i) - 3} y={py(v) - 3} width="6" height="6" />)}</svg>
      <table><tbody><tr><td>Orders</td><td>2,400</td></tr><tr><td>Customers</td><td>599</td></tr><tr className="look-total"><td>Net sales</td><td>₹2,48,31,620</td></tr></tbody></table></div>
    <div className="look-ask"><span>net sales by month</span><b>Ask</b></div>
    <div className="look-row"><b className="look-solid">Pin to dashboard</b><b className="look-plain">Data card</b><span className="look-tag">Changed</span></div>
  </div>
}

/** Every theme beside the others. "Try it on this page" puts it on all the components below. */
export function Looks() {
  const [on, setOn] = useState('sierra')
  const wear = (id: string) => { setOn(id); document.querySelector<HTMLElement>('.sc')!.dataset.look = id }
  return <section aria-labelledby="looks-h">
    <h2 id="looks-h">Themes to pick from</h2>
    <p>Each theme has its own page, type, corners, cards and charts, in light and dark, and works with all eight palettes above. Tell Claude which ones go into the app.</p>
    <div className="looks">{LOOKS.map((l) => <article key={l.id} data-on={on === l.id || undefined}>
      <header><b>{l.name}</b><button type="button" className="chip" aria-pressed={on === l.id} onClick={() => wear(l.id)}>{on === l.id ? 'On this page' : 'Try it on this page'}</button></header>
      <p>{l.words}<br /><small>{l.parts}</small></p>
      <div className="look-pair"><MiniApp look={l.id} mode="light" /><MiniApp look={l.id} mode="dark" /></div>
    </article>)}</div>
  </section>
}
