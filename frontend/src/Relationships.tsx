import { Button } from '@astryxdesign/core/Button'
import { Table, TableBody, TableCell as Td, TableHeader, TableHeaderCell as Th, TableRow as Tr } from '@astryxdesign/core/Table'
import { useEffect, useState } from 'react'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Busy } from './Busy'
import { Figure } from './Figure'
import { api, type JoinPreview, type Relationship } from './api'
import { Count } from './motion'

const pct = (x: number) => `${(x * 100).toFixed(1)}%`
const inr = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 })
const LABEL: Record<string, string> = { many_to_one: 'many → one', one_to_many: 'one → many', one_to_one: 'one → one', many_to_many: 'many ↔ many' }

function Graph({ rels }: { rels: Relationship[] }) {
  const names = [...new Set(rels.flatMap((r) => [r.left_filename, r.right_filename]))]
  if (names.length === 0) return null
  const w = 560, h = 220, cx = w / 2, cy = h / 2, rad = Math.min(w, h) / 2 - 40
  const pos = Object.fromEntries(names.map((n, i) => {
    const a = (2 * Math.PI * i) / names.length - Math.PI / 2
    return [n, { x: cx + rad * 1.6 * Math.cos(a), y: cy + rad * Math.sin(a) }]
  }))
  const half = (n: string) => Math.max(70, n.length * 3.6 + 14)  // pill fits the filename at the 13px label size
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="graph" role="img"
      aria-label={`Relationship graph: ${rels.map((r) => `${r.left_filename} ${r.left_column} to ${r.right_filename} ${r.right_column}${r.approved ? ' (approved)' : ''}`).join('; ')}`}>
      {rels.map((r) => {
        const a = pos[r.left_filename], b = pos[r.right_filename]
        return (
          <g key={r.id}>
            <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} className={r.approved ? 'edge approved' : 'edge'} />
            <text x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 - 6} textAnchor="middle" className="edge-label">{r.left_column}</text>
          </g>
        )
      })}
      {names.map((n) => (
        <g key={n}>
          <rect x={pos[n].x - half(n)} y={pos[n].y - 14} width={2 * half(n)} height={28} rx={14} className="node" />
          <text x={pos[n].x} y={pos[n].y + 4} textAnchor="middle" className="node-label">{n}</text>
        </g>
      ))}
    </svg>
  )
}

export function Relationships() {
  const [rels, setRels] = useState<Relationship[]>([])
  const [open, setOpen] = useState<string | null>(null)
  const [preview, setPreview] = useState<JoinPreview | null>(null)
  const [overrides, setOverrides] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.relationships().then(setRels).catch(() => {})
  }, [])

  async function run<T>(fn: () => Promise<T>) {
    setBusy(true)
    setError(null)
    try {
      return await fn()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function find() {
    const r = await run(api.inferRelationships)
    if (r) setRels(r)
    setOpen(null)
  }

  async function check(id: string) {
    setOpen(id)
    setPreview(null)
    setOverrides([])
    const p = await run(() => api.previewJoin(id))
    if (p) setPreview(p)
  }

  async function approve(id: string) {
    const r = await run(() => api.approveRelationship(id, overrides))
    if (r) {
      setRels((rs) => rs.map((x) => (x.id === id ? r : x)))
      setOpen(null)
    }
  }

  const blocked = preview?.guards.some((g) => !overrides.includes(g.code)) ?? true

  return (
    <section className="relationships" aria-label="Relationships between files">
      <h2>Relationships between files</h2>
      <p className="muted">Ciara compares values across your files to suggest how they connect. Nothing is joined until you approve it, and approval only records the link.</p>
      <Button variant="primary" label="Find relationships" isDisabled={busy} onClick={find} />
      {busy && <p className="working"><Busy activity="joins" /></p>}
      {error && <p className="error" role="alert">{error}</p>}
      <Graph rels={rels} />
      {rels.length === 0 && !busy && <EmptyState title="No relationships yet" description="Upload two or more related files, then press Find." icon={<Figure name="plinth" />} />}
      <ul className="rel-list">
        {rels.map((r) => (
          <li key={r.id} className={r.approved ? 'approved' : ''}>
            <div>
              <b>{r.left_filename}</b>.{r.left_column} → <b>{r.right_filename}</b>.{r.right_column}
              <span className="tag">{LABEL[r.cardinality] ?? r.cardinality}</span>
              <span className="tag">confidence {r.confidence.toFixed(2)}</span>
              {r.approved && <span className="tag ok">approved</span>}
            </div>
            <small className="muted">
              {pct(r.evidence.left_in_right)} of {r.left_filename} keys found in {r.right_filename} ·{' '}
              <Count>{r.evidence.overlap.toLocaleString('en-IN')}</Count> shared values
              {r.evidence.unmatched_left_examples.length > 0 && <> · not found: {r.evidence.unmatched_left_examples.join(', ')}</>}
            </small>
            {!r.approved && <div><Button size="sm" label="Check join" isDisabled={busy} onClick={() => check(r.id)} /></div>}
            {open === r.id && preview && (
              <div className="preview">
                <p>
                  Rows <Count>{preview.rows_before.toLocaleString('en-IN')}</Count> → <Count>{preview.rows_after.toLocaleString('en-IN')}</Count> ·
                  rows with no match <Count>{preview.unmatched_left_rows.toLocaleString('en-IN')}</Count>
                </p>
                {preview.totals.length > 0 && (
                  <Table density="compact">
                    <caption>Totals before and after the join</caption>
                    <TableHeader><Tr><Th>Measure</Th><Th className="n">Before</Th><Th className="n">After</Th></Tr></TableHeader>
                    <TableBody>
                      {preview.totals.map((t) => (
                        <Tr key={t.measure} className={t.after !== t.before ? 'bad' : undefined}>
                          <Td>{t.measure}</Td><Td className="n"><Count>{inr.format(t.before)}</Count></Td><Td className="n"><Count>{inr.format(t.after)}</Count></Td>
                        </Tr>
                      ))}
                    </TableBody>
                  </Table>
                )}
                {preview.guards.map((g) => (
                  <label key={g.code} className="guard">
                    <input type="checkbox" checked={overrides.includes(g.code)}
                      onChange={(e) => setOverrides((o) => (e.target.checked ? [...o, g.code] : o.filter((x) => x !== g.code)))} />
                    <code>{g.code}</code> {g.message}
                    {g.options && <> Safer: {g.options.join('; ')}.</>} Record anyway.
                  </label>
                ))}
                <Button variant="primary" label="Approve relationship" isDisabled={busy || blocked} onClick={() => approve(r.id)} />
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}
