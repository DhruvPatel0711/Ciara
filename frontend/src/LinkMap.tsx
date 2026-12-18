import { useState } from 'react'
import type { Relationship } from './api'
import { Scroll } from './Scroll'
import { arrows, on, usePick } from './viz'

const clip = (s: string) => (s.length > 20 ? `${s.slice(0, 19)}…` : s)

/** Files and how they connect. One line per pair of files and no words on the lines: point at a file and its lines light up,
 *  while the links themselves are written out below. Approved links are solid; suggestions are dashed and can be hidden. */
export function LinkMap({ rels }: { rels: Relationship[] }) {
  const names = [...new Set(rels.flatMap((r) => [r.left_filename, r.right_filename]))].sort()
  const approved = rels.filter((r) => r.approved)
  const [all, setAll] = useState(!approved.length), p = usePick()
  const pairs = new Map<string, { a: string; b: string; rels: Relationship[] }>()
  for (const r of all ? rels : approved) {
    const [a, b] = [r.left_filename, r.right_filename].sort(), key = `${a}|${b}`
    pairs.set(key, { a, b, rels: [...(pairs.get(key)?.rels ?? []), r] })
  }
  const lines = [...pairs.values()], at = p.at === null ? null : names[p.at]
  if (!names.length) return null
  // Files stand on a wide ellipse, starting at the left: neighbours never overlap up to a dozen files
  const W = 900, H = Math.max(260, 130 + names.length * 34), spot = (n: string) => { const t = (2 * Math.PI * names.indexOf(n)) / names.length + Math.PI; return { x: W / 2 + (W / 2 - 100) * Math.cos(t), y: H / 2 + (H / 2 - 34) * Math.sin(t) } }
  const lit = (l: { a: string; b: string }) => at === null || l.a === at || l.b === at, shown = lines.filter(lit)
  const near = (n: string) => at === null || n === at || shown.some((l) => l.a === n || l.b === n)
  return <div className="viz link-map">
    <div className="link-top"><p aria-live="polite">{at ?? 'All files'}: {shown.length === 1 ? '1 connection' : `${shown.length} connections`}</p>
      {approved.length > 0 && approved.length < rels.length && <div className="seg" role="group" aria-label="Which links" data-picks="">{[['Approved', false], ['All', true]].map(([t, v]) => <button key={String(t)} type="button" data-pick="" tabIndex={v === all ? 0 : -1} aria-pressed={v === all} onKeyDown={arrows} onClick={() => setAll(v as boolean)}>{t}</button>)}</div>}</div>
    <div className="link-plot" style={{ aspectRatio: `${W} / ${H}` }}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Relationship graph: ${rels.map((r) => `${r.left_filename} ${r.left_column} to ${r.right_filename} ${r.right_column}${r.approved ? ' (approved)' : ''}`).join('; ')}`}>
        {lines.map((l) => { const a = spot(l.a), b = spot(l.b)  // bent towards the middle, so neighbours' lines stay apart
          return <path key={l.a + l.b} d={`M${a.x} ${a.y}Q${(a.x + b.x + W) / 4} ${(a.y + b.y + H) / 4} ${b.x} ${b.y}`} data-ok={on(l.rels.some((r) => r.approved))} data-off={on(!lit(l))} data-lit={on(at !== null && lit(l))} /> })}</svg>
      <div role="group" aria-label="Files" data-picks="">{names.map((n, i) => { const { x, y } = spot(n)
        return <button key={n} {...p.item(i)} title={n} data-off={on(!near(n))} style={{ left: `${(x / W) * 100}%`, top: `${(y / H) * 100}%` }}>{clip(n)}</button> })}</div></div>
    <Scroll label="Connections" className="link-list"><ul>{shown.map((l) => <li key={l.a + l.b}><b>{l.a}</b> and <b>{l.b}</b> share {l.rels.map((r, i) => <span key={r.id}>{i > 0 && ', '}<code>{r.left_column}{r.left_column !== r.right_column && ` = ${r.right_column}`}</code>{r.approved && ' ✓'}</span>)}</li>)}</ul></Scroll>
  </div>
}
