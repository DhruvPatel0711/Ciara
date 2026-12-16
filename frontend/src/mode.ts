import { useSyncExternalStore } from 'react'

// Light/dark colour mode: one store for <html data-theme> (first paint, set early by index.html) and the Astryx <Theme mode>.
// A saved choice wins; with none, the OS preference decides.
export type Mode = 'light' | 'dark'
export const MODE_KEY = 'ciara-theme'

export function initialMode(): Mode {
  const saved = localStorage.getItem(MODE_KEY)
  if (saved === 'light' || saved === 'dark') return saved
  return typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

let mode: Mode = typeof window === 'undefined' ? 'light' : initialMode()
const listeners = new Set<() => void>()

export function setMode(next: Mode) {
  mode = next
  localStorage.setItem(MODE_KEY, next)
  document.documentElement.dataset.theme = next
  listeners.forEach(fn => fn())
}

export function useMode(): Mode {
  return useSyncExternalStore(fn => { listeners.add(fn); return () => listeners.delete(fn) }, () => mode)
}

// Colour palette: same pattern as the mode, on <html data-palette>; set early by index.html. Ids come from palettes.ts.
export const PALETTE_KEY = 'ciara-palette'
let palette = typeof window === 'undefined' ? 'sierra' : localStorage.getItem(PALETTE_KEY) ?? 'sierra'
const paletteListeners = new Set<() => void>()

export function setPalette(next: string) {
  palette = next
  localStorage.setItem(PALETTE_KEY, next)
  document.documentElement.dataset.palette = next
  paletteListeners.forEach(fn => fn())
}

export function usePalette(): string {
  return useSyncExternalStore(fn => { paletteListeners.add(fn); return () => paletteListeners.delete(fn) }, () => palette)
}
