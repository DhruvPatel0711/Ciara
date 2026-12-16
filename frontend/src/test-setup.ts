import { vi } from 'vitest'

// jsdom has no canvas: every test gets an inert orb
vi.mock('thinking-orbs', () => ({ ThinkingOrb: () => null }))
