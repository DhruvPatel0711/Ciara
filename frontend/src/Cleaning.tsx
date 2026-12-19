import { useEffect, useRef, useState } from 'react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { CheckboxInput } from '@astryxdesign/core/CheckboxInput'
import { Table, TableBody, TableCell as Td, TableRow as Tr } from '@astryxdesign/core/Table'
import { Busy } from './Busy'
import { Fold } from './Fold'
import { cellText } from './format'
import { api, type Fix, type Profile, type TransformPreview, type TransformStep } from './api'
import { Count } from './motion'

// Notes about how the file was read: shown as information, not as something to fix
const INFO = new Set(['ENCODING_CONVERTED', 'HIDDEN_SHEET', 'PII'])

/** A step's arguments in words, e.g. "column: order_date · format: dmy slash". */
const argText = (args: Record<string, unknown>) =>
  Object.entries(args).map(([k, v]) => `${k.replaceAll('_', ' ')}: ${Array.isArray(v) ? v.join(', ') : typeof v === 'object' && v ? Object.keys(v).join(', ') : String(v).replaceAll('_', ' ')}`).join(' · ')

type Props = { datasetId: string; profile: Profile; onProfile: (p: Profile) => void }

const OP_LABEL: Record<string, string> = {
  cast_date: 'Read dates', excel_serial_date: 'Convert Excel dates', parse_number: 'Convert text to numbers',
  rename: 'Rename', trim_case: 'Trim / case', replace_values: 'Replace values', fill_missing: 'Fill missing',
  deduplicate: 'Remove duplicates', remove_rows: 'Remove rows', select_table: 'Use table', set_header_rows: 'Header rows', combine_tables: 'Combine tables',
}

export function Cleaning({ datasetId, profile, onProfile }: Props) {
  const [fix, setFix] = useState<Fix | null>(null)
  const [preview, setPreview] = useState<TransformPreview | null>(null)
  const [overrides, setOverrides] = useState<string[]>([])
  const [history, setHistory] = useState<TransformStep[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [replay, setReplay] = useState<string | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    api.transforms(datasetId).then(setHistory).catch(() => setHistory([]))
  }, [datasetId])

  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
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

  async function choose(f: Fix) {
    setFix(f)
    setPreview(null)
    setOverrides([])
    setReplay(null)
    const p = await run(() => api.previewTransform(datasetId, f))
    if (p) { setPreview(p); requestAnimationFrame(() => heading.current?.focus()) }
  }

  async function applyFix() {
    if (!fix) return
    const res = await run(() => api.applyTransform(datasetId, fix, overrides))
    if (!res) return
    onProfile(res.profile)
    setFix(null)
    setPreview(null)
    setHistory(await api.transforms(datasetId))
  }

  async function undo() {
    const res = await run(() => api.undo(datasetId))
    if (!res) return
    onProfile(res.profile)
    setHistory(await api.transforms(datasetId))
  }

  async function checkReplay() {
    const res = await run(() => api.replay(datasetId))
    if (res) setReplay(res.reproducible ? `All ${res.steps.length} step(s) reproduce exactly from the original file.` : 'Replay mismatch: a step no longer reproduces.')
  }

  const blocked = preview?.guards.some((g) => !overrides.includes(g.code)) ?? false
  const applied = history.filter((h) => h.status === 'applied')
  const notes = profile.warnings.filter((w) => INFO.has(w.code))
  const issues = profile.warnings.filter((w) => !INFO.has(w.code))
  const cancel = () => { setFix(null); setPreview(null) }

  const summary = [issues.length ? `${issues.length} thing${issues.length === 1 ? '' : 's'} to check` : 'nothing to fix', applied.length && `${applied.length} step${applied.length === 1 ? '' : 's'} done`].filter(Boolean).join(', ')
  return (
    <Fold title="Cleaning" summary={summary} defaultOpen={issues.length > 0}><section className="cleaning" aria-label="Data checks and cleaning">
      {issues.length > 0 && (
        <Banner status="warning" collapsible={false} title={`${issues.length} thing${issues.length === 1 ? '' : 's'} to check in this file`}>
          <ul className="plain warning-list" aria-label="Data warnings">
            {issues.map((w) => (
              <li key={w.code + w.message}>
                <code>{w.code}</code> {w.message}
                {w.examples && <small> (line {w.examples.map((x) => x.line).join(', ')})</small>}
                {w.fixes && w.fixes.length > 0 && (
                  <span className="fixes">
                    {w.fixes.map((f) => <Button key={f.label} size="sm" label={f.label} isDisabled={busy} onClick={() => choose(f)} />)}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </Banner>
      )}
      {notes.length > 0 && (
        <Banner status="info" collapsible={false} title="How this file was read">
          <ul className="plain" aria-label="Notes about this file">
            {notes.map((w) => <li key={w.code + w.message}>{w.message}</li>)}
          </ul>
        </Banner>
      )}

      {busy && <p className="working"><Busy activity="fix" /></p>}
      {error && <Banner status="error" title="The fix did not run" description={error} collapsible={false} />}

      {fix && preview && (
        <section className="preview" aria-label="Preview change" onKeyDown={(e) => { if (e.key === 'Escape') cancel() }}>
          <h3 ref={heading} tabIndex={-1}>Preview: {fix.label}</h3>
          <p>
            Rows <Count>{preview.rows_in.toLocaleString('en-IN')}</Count> → <Count>{preview.rows_out.toLocaleString('en-IN')}</Count>
            {preview.rows_changed !== undefined && <> · values changed <Count>{preview.rows_changed.toLocaleString('en-IN')}</Count></>}
            {preview.values_lost !== undefined && <> · values that become empty <Count>{preview.values_lost.toLocaleString('en-IN')}</Count></>}
          </p>
          {preview.columns && <p className="muted">Columns: {preview.columns.join(' · ')}</p>}
          {preview.examples.length > 0 && (
            <Table>
              <caption>Before → after (examples)</caption>
              <TableBody>{preview.examples.map((e, i) => <Tr key={i}><Td>{cellText(e.before)}</Td><Td aria-hidden>→</Td><Td>{e.after == null ? '(empty)' : cellText(e.after)}</Td></Tr>)}</TableBody>
            </Table>
          )}
          {preview.failed_examples && preview.failed_examples.length > 0 && (
            <p className="muted">Not readable: {preview.failed_examples.join(' · ')}</p>
          )}
          {preview.guards.map((g) => (
            <CheckboxInput key={g.code} size="sm" label={`${g.message} Apply anyway.`} description={g.code}
              status={{ type: 'warning', message: 'Needs your OK before Apply' }} value={overrides.includes(g.code)}
              onChange={(on) => setOverrides((o) => (on ? [...o, g.code] : o.filter((x) => x !== g.code)))} />
          ))}
          <div className="row">
            <Button label="Apply" variant="primary" isDisabled={busy || blocked} tooltip={blocked ? 'Tick each warning above first' : undefined} onClick={applyFix} />
            <Button label="Cancel" variant="ghost" onClick={cancel} />
          </div>
          <p className="muted">The original file is never changed. You can undo this step.</p>
        </section>
      )}

      {history.length > 0 && (
        <div className="history">
          <h3>Cleaning steps</h3>
          <ol>
            {history.map((h) => (
              <li key={h.id} className={h.status}>
                {OP_LABEL[h.operation] ?? h.operation} <small className="muted">{argText(h.args)}</small>
                {h.status === 'undone' && <small> (undone)</small>}
                {h.status === 'superseded' && <small> (replayed on new data)</small>}
              </li>
            ))}
          </ol>
          <div className="row">
            <Button size="sm" label="Undo last step" isDisabled={busy || applied.length === 0} onClick={undo} />
            <Button size="sm" label="Check replay" isDisabled={busy || applied.length === 0} onClick={checkReplay} />
          </div>
          {replay && <p className="muted">{replay}</p>}
        </div>
      )}
    </section></Fold>
  )
}
