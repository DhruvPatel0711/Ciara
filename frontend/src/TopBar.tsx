import type { ReactNode } from 'react'
import { LogoMark } from './Logo'
import { DecryptedText } from './motion'
import { SCREENS, type Screen } from './route'

/** The line at the top says where you are: the screen, then the file. Only the logo is a link, to Chat; the bar below moves between screens. */
export function TopBar({ screen, filename, children }: { screen: Screen; filename?: string; children?: ReactNode }) {
  return (
    <header className="topbar">
      <h1 aria-label="Ciara"><a href="#/chat" aria-label="Ciara, go to Chat"><LogoMark /><DecryptedText text="Ciara" /></a></h1>
      <p className="path"><i aria-hidden="true">›</i><span>{SCREENS.find((s) => s.id === screen)!.label}</span>{filename && <><i aria-hidden="true">›</i><b title={filename}>{filename}</b></>}</p>
      {children}
    </header>
  )
}
