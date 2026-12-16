import { ThinkingOrb, type OrbState } from 'thinking-orbs'
import { useMode } from './mode'

/** Every loading state in the app: which orb animation it shows and the plain words beside it. */
export const BUSY = {
  upload: { state: 'searching', words: 'Reading your file' },
  fullCard: { state: 'searching', words: 'Building the full data card' },
  dbRead: { state: 'searching', words: 'Reading the table' },
  newRows: { state: 'searching', words: 'Checking the new rows' },
  plan: { state: 'shaping', words: 'Planning the steps' },
  approval: { state: 'listening', words: 'Waiting for your approval' },
  calc: { state: 'solving', words: 'Calculating' },
  check: { state: 'weaving', words: 'Checking every number against the data' },
  write: { state: 'composing', words: 'Writing the answer' },
  draft: { state: 'composing', words: 'Drafting themes' },
  joins: { state: 'connecting', words: 'Comparing files' },
  fix: { state: 'working', words: 'Applying the fix' },
  combine: { state: 'working', words: 'Combining files' },
  storage: { state: 'working', words: 'Checking stored files' },
  refresh: { state: 'working', words: 'Refreshing tiles' },
  pin: { state: 'working', words: 'Pinning' },
  queued: { state: 'breathing', words: 'Queued' },
  startup: { state: 'breathing', words: 'Starting up' },
} satisfies Record<string, { state: OrbState; words: string }>
export type Activity = keyof typeof BUSY

// Orb ink: Ridge Indigo, or Sierra Ember while the app waits for the user (text-column hex, AA on paper; see DESIGN.md).
const INK = { light: { accent: '#4338CA', wait: '#C2410C' }, dark: { accent: '#8B87FF', wait: '#FF8A5B' } }

/** The orb alone, decorative: the words next to it carry the meaning. */
export function Orb({ activity, size = 20 }: { activity: Activity; size?: 20 | 64 }) {
  const ink = INK[useMode()]
  const { state } = BUSY[activity]
  return <ThinkingOrb state={state} size={size} theme="auto" color={state === 'listening' ? ink.wait : ink.accent} aria-hidden />
}

/** Orb plus words. `inline` drops role="status" for use inside a button or an existing live region. */
export function Busy({ activity, size = 20, inline = false }: { activity: Activity; size?: 20 | 64; inline?: boolean }) {
  return (
    <span className="busy" role={inline ? undefined : 'status'}>
      <Orb activity={activity} size={size} /> {BUSY[activity].words}
    </span>
  )
}
