import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { BUSY, Busy } from './Busy'

test('each activity has its own orb state (U3 table)', () => {
  const states = Object.fromEntries(Object.entries(BUSY).map(([k, v]) => [k, v.state]))
  expect(states).toEqual({
    upload: 'searching', fullCard: 'searching', dbRead: 'searching', newRows: 'searching',
    plan: 'shaping', approval: 'listening', calc: 'solving', check: 'weaving',
    write: 'composing', draft: 'composing', joins: 'connecting',
    fix: 'working', combine: 'working', storage: 'working', refresh: 'working', pin: 'working',
    queued: 'breathing', startup: 'breathing',
  })
})

test('Busy shows plain words in a status region, inline drops the role', () => {
  const { rerender } = render(<Busy activity="plan" />)
  expect(screen.getByRole('status').textContent).toContain('Planning the steps')
  rerender(<Busy activity="plan" inline />)
  expect(screen.queryByRole('status')).toBeNull()
})
