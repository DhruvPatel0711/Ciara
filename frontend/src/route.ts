// The open screen lives in the URL hash (#/chat, #/files, ...), so a reload keeps it.
export const SCREENS = [
  { id: 'chat', label: 'Chat' },
  { id: 'files', label: 'Files' },
  { id: 'board', label: 'Dashboard' },
  { id: 'links', label: 'Links' },
  { id: 'settings', label: 'Settings' },
] as const
export type Screen = (typeof SCREENS)[number]['id']

/** The screen a hash names, or null for any other hash (the skip link's #main), which keeps the current screen. */
export function parseHash(hash: string): Screen | null {
  if (!hash.startsWith('#/')) return null
  if (hash === '#/dashboard') return 'board'  // its name on screen; #/board is the address older links use
  return SCREENS.find((s) => s.id === hash.slice(2))?.id ?? null
}
