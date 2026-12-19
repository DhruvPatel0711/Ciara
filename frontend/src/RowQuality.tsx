import { useEffect, useState } from 'react'
import { api, type Quality } from './api'
import { Fold } from './Fold'
import { RangeMeter, TickGauge, num, pct } from './viz'

/** How completely the file's rows are filled, on top of its data card. When the figures cannot be read
 *  the card still stands, so this stays silent, except when the card itself no longer fits the file. */
export function RowQuality({ datasetId }: { datasetId: string }) {
  const [q, setQ] = useState<Quality | null>(null), [old, setOld] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    api.quality(datasetId).then((x) => live && setQ(x)).catch((e) => { const m = (e as Error).message; if (live && m.startsWith('CARD_OUTDATED: ')) setOld(m.slice(15)) })
    return () => { live = false }
  }, [datasetId])
  if (old) return <p className="warning" role="alert">{old}</p>
  // the heading is there from the start, so the figures arriving do not push the page down
  const summary = !q ? 'counting' : !q.zones?.length ? 'nothing to count' : q.filled_share === 1 ? 'every value is filled in' : `${pct(q.filled_share ?? 0)} of the values are filled in, ${num(q.rows)} rows`
  return <Fold title="Data quality" summary={summary}>{!!q?.zones?.length && <section className="viz row-quality" aria-label="How complete the rows are"><RangeMeter q={q} />{q.columns.length > 0 && <TickGauge columns={q.columns} />}</section>}</Fold>
}
