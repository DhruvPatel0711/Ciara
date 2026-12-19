import { Badge } from '@astryxdesign/core/Badge'
import type { ColumnProfile, Profile } from './api'
import { cellText, typeText } from './format'
import { Count } from './motion'
import { Scroll } from './Scroll'

// One colour and one drawing per job a column can have, so a card can be read at a glance. The word is always there too.
const ROLE: Record<string, [kind: string, icon: string]> = {
  measure: ['measure', 'M5 19V11M12 19V5M19 19v-5'], timestamp: ['time', 'M4 7h16v13H4zM4 11h16M8 4v4M16 4v4'],
  primary_key: ['key', 'M8 12a4 4 0 1 0 0 .01M12 12h9M18 12v4'], foreign_key: ['key', 'M8 12a4 4 0 1 0 0 .01M12 12h9M18 12v4'],
  dimension: ['group', 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z'],
}
const roleOf = (c: ColumnProfile) => ROLE[c.role] ?? ['other', 'M5 7h14M5 12h14M5 17h9']
const words = (s: string) => s.replaceAll('_', ' ')

function Range({ c }: { c: ColumnProfile }) {
  if (c.min === null && c.max === null) return null
  return <small className="muted"><Count>{cellText(c.min, c.unit)}</Count> to <Count>{cellText(c.max, c.unit)}</Count>{c.q50 !== null && <>, middle <Count>{cellText(c.q50, c.unit)}</Count></>}</small>
}

/** The read-only part of a full data card: suggested metrics and the column profile. Three columns that fit a narrow pane, so
 *  nothing is cut off. Files shows it under cleaning and new data; Chat shows it beside the thread or in a sheet. */
export function DataCard({ profile, ownScroll }: { profile: Profile; ownScroll?: boolean }) {  // ownScroll: the column list scrolls by itself
  const gaps = profile.columns.filter((c) => c.null_pct > 0).length
  return (
    <div className="viz data-card">
      {profile.candidate_metrics.length > 0 && (
        <section aria-label="Suggested metrics">
          <h3>Suggested metrics <small>working definitions, not certified</small></h3>
          <ul className="metric-list">
            {profile.candidate_metrics.map((m) => <li key={m.id}><b>{m.name}</b><code>{m.formula}</code><small className="muted">{m.rationale}</small></li>)}
          </ul>
        </section>
      )}
      <section aria-label="Columns">
        <h3>Columns <small>{gaps ? `${gaps} of ${profile.columns.length} have gaps` : 'no missing values'}</small></h3>
        <Scroll axis={ownScroll ? 'both' : 'x'} className={ownScroll ? 'column-box' : undefined} label={ownScroll ? 'Columns, scrolls' : undefined}>
          <table className="columns" aria-label="Column profile">
            <thead><tr><th scope="col">Column</th><th scope="col">Filled</th><th scope="col">Values</th></tr></thead>
            <tbody>
              {profile.columns.map((c) => { const [kind, icon] = roleOf(c), filled = 100 - c.null_pct
                return (
                  <tr key={c.name} data-kind={kind}>
                    <td><span className="col-name"><i aria-hidden="true"><svg viewBox="0 0 24 24" width="16" height="16"><path d={icon} /></svg></i><b>{c.name}</b></span>
                      <span className="col-tags"><span className="tag role">{words(c.role)}</span><span className="tag" title={c.evidence.join('; ')}>{words(c.semantic_type)}{c.unit ? ` (${c.unit})` : ''}</span>{typeText(c.physical_type) !== words(c.semantic_type) && <span className="tag">{typeText(c.physical_type)}</span>}
                        {profile.masked_columns?.includes(c.name) && <Badge variant="purple" label="Masked" />}{c.needs_confirmation && <Badge variant="warning" label="check this" />}</span></td>
                    <td><b data-low={filled < 75 || undefined}><Count>{filled.toFixed(c.null_pct > 0 ? 1 : 0)}%</Count></b><span className="fill-meter" aria-hidden="true"><i style={{ width: `${filled}%` }} /></span></td>
                    <td><b><Count>{c.distinct.toLocaleString('en-IN')}</Count></b> <small>different</small><br /><Range c={c} /></td>
                  </tr>
                ) })}
            </tbody>
          </table>
        </Scroll>
      </section>
      {!!profile.masked_columns?.length && <p className="muted">Masked: personal data. Values stay hidden here and are never sent to a cloud model.</p>}
    </div>
  )
}
