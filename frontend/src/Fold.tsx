import type { ReactNode } from 'react'
import { Collapsible } from '@astryxdesign/core/Collapsible'

/** A part that folds, with a short summary that stays in sight. Its content stays alive while folded. */
export function Fold({ title, summary, open, onOpen, defaultOpen = false, children }: { title: string; summary?: ReactNode; open?: boolean; onOpen?: (open: boolean) => void; defaultOpen?: boolean; children: ReactNode }) {
  const state = open === undefined ? { defaultIsOpen: defaultOpen } : { isOpen: open, onOpenChange: onOpen }
  return <Collapsible className="fold" {...state} trigger={<span className="fold-head"><b>{title}</b>{' '}<small>{summary}</small></span>}><div className="stack">{children}</div></Collapsible>
}
