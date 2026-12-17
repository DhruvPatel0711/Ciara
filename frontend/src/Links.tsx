import { useState } from 'react'
import { Tab, TabList } from '@astryxdesign/core/TabList'
import type { DatasetSummary } from './api'
import { Relationships } from './Relationships'
import { Union } from './Union'

const TABS = [['relationships', 'Relationships'], ['combine', 'Combine files']] as const
type TabKey = (typeof TABS)[number][0]

/** V8: relationships (with the diagram) and combine files share one screen, one tab each. */
export function Links({ datasets, onCreated }: { datasets: DatasetSummary[]; onCreated: (d: DatasetSummary) => void }) {
  const [tab, setTab] = useState<TabKey>('relationships')
  return (
    <div className="links stack">
      <TabList role="tablist" aria-label="Links" value={tab} onChange={(v) => setTab(v as TabKey)} hasDivider>
        {TABS.map(([k, label]) => <Tab key={k} value={k} label={label} panelId={`links-${k}`} />)}
      </TabList>
      <div role="tabpanel" id={`links-${tab}`} aria-label={TABS.find(([k]) => k === tab)![1]} key={tab} className="tab-panel">
        {tab === 'relationships' ? <Relationships /> : <Union datasets={datasets} onCreated={onCreated} />}
      </div>
    </div>
  )
}
