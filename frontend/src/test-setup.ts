import { vi } from 'vitest'

// jsdom has no canvas: every test gets an inert orb
vi.mock('thinking-orbs', () => ({ ThinkingOrb: () => null }))

// jsdom has no layout: nothing ever resizes
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} }

// jsdom has no modal <dialog>: open and close by the attribute, enough for Astryx Dialog and AlertDialog
HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.open = true }
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) { this.open = false }

// Unit tests run as prefers-reduced-motion, so Count Up and Decrypted Text show final text at once
window.matchMedia = (query: string) => ({ matches: query.includes('reduce'), media: query, onchange: null,
  addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false }) as MediaQueryList
