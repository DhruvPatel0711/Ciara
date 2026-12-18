import { useMemo } from 'react'
import { Badge } from '@astryxdesign/core/Badge'
import { Table, TableBody, TableCell as Td, TableHeader, TableHeaderCell as Th, TableRow as Tr } from '@astryxdesign/core/Table'
import type { Profile } from './api'
import { Chart, type Layout, type Trace } from './Chart'
import { cellText, typeText } from './format'
import { Count } from './motion'

/** The read-only part of a full data card: suggested metrics, missing values and the column profile.
 *  Files shows it under cleaning and new data; Chat shows it in a side sheet. */
export function DataCard({ profile }: { profile: Profile }) {
  const nullChart = useMemo(() => {
    const cols = [...profile.columns].sort((a, b) => b.null_pct - a.null_pct)
    return {
      data: [{ type: 'bar', x: cols.map((c) => c.name), y: cols.map((c) => c.null_pct) }] as Trace[],
      layout: { title: { text: 'Missing values by column (%)' }, yaxis: { range: [0, 100], title: { text: '% missing' } } } as Layout,
      alt: `Bar chart of missing values per column. Highest: ${cols[0]?.name} at ${cols[0]?.null_pct.toFixed(1)}%.`,
    }
  }, [profile])

  return (
    <>
      {profile.candidate_metrics.length > 0 && (
        <div className="metrics">
          <h3>Suggested metrics <small>(working definitions, not certified)</small></h3>
          <ul>
            {profile.candidate_metrics.map((m) => (
              <li key={m.id}><b>{m.name}</b> = <code>{m.formula}</code> <small className="muted">{m.rationale}</small></li>
            ))}
          </ul>
        </div>
      )}
      {profile.columns.some((c) => c.null_pct > 0) ? <Chart {...nullChart} /> : <p className="muted">No missing values in any column.</p>}
      <div className="scroll">
        <Table>
          <caption>Column profile</caption>
          <TableHeader><Tr><Th>Column</Th><Th>Meaning</Th><Th>Role</Th><Th>Type</Th><Th>% missing</Th><Th>Distinct</Th><Th>Min</Th><Th>Median</Th><Th>Max</Th></Tr></TableHeader>
          <TableBody>
            {profile.columns.map((c) => (
              <Tr key={c.name}>
                <Td>{c.name}{profile.masked_columns?.includes(c.name) && <Badge variant="purple" label="Masked" />}</Td>
                <Td><span title={c.evidence.join('; ')}>{c.semantic_type.replace('_', ' ')}{c.unit ? ` (${c.unit})` : ''}</span></Td>
                <Td>
                  {c.role.replace('_', ' ')}
                  {c.needs_confirmation && <> <Badge variant="warning" label="check this" /></>}
                </Td>
                <Td>{typeText(c.physical_type)}</Td><Td className="n"><Count>{c.null_pct.toFixed(1)}</Count></Td>
                <Td className="n"><Count>{c.distinct.toLocaleString('en-IN')}</Count></Td><Td className="n"><Count>{cellText(c.min, c.unit)}</Count></Td><Td className="n"><Count>{cellText(c.q50, c.unit)}</Count></Td><Td className="n"><Count>{cellText(c.max, c.unit)}</Count></Td>
              </Tr>
            ))}
          </TableBody>
        </Table>
      </div>
      {!!profile.masked_columns?.length && <p className="muted">Masked: personal data. Values stay hidden here and are never sent to a cloud model.</p>}
    </>
  )
}
