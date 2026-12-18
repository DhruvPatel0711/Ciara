import { useEffect, useState } from 'react'
import { api, type Quality } from './api'
import { RangeMeter, TickGauge } from './viz'

/** How completely the file's rows are filled, on top of its data card. Silent when the figures cannot be read: the card still stands. */
export function RowQuality({ datasetId }: { datasetId: string }) {
  const [q, setQ] = useState<Quality | null>(null)
  useEffect(() => {
    let live = true
    api.quality(datasetId).then((x) => live && setQ(x)).catch(() => {})
    return () => { live = false }
  }, [datasetId])
  if (!q?.zones?.length) return null
  return <section className="viz row-quality" aria-label="How complete the rows are"><RangeMeter q={q} />{q.columns.length > 0 && <TickGauge columns={q.columns} />}</section>
}
