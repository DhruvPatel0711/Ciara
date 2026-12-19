import { useEffect, useRef } from 'react'
import { Button } from '@astryxdesign/core/Button'
import type { Twin } from './api'

/** An upload you already have: the same contents, or the same name with other contents. Nothing is added until you say so. */
export function SameFile({ twin, busy, onOpen, onUpdate, onKeep, onCancel }: { twin: Twin; busy: boolean; onOpen: () => void; onUpdate: () => void; onKeep: () => void; onCancel: () => void }) {
  const same = twin.code === 'SAME_FILE', box = useRef<HTMLDivElement>(null)
  useEffect(() => box.current?.focus(), [twin])
  return <div ref={box} className="same-file stack" role="group" aria-labelledby="same-h" tabIndex={-1} onKeyDown={(e) => { if (e.key === 'Escape') onCancel() }}>
    <h3 id="same-h">{same ? 'You already have this file' : `You already have a ${twin.existing.filename}`}</h3>
    <p>{same ? <>It is <b>{twin.existing.filename}</b>, with the same contents.</> : <>The new one has other contents. {twin.can_update ? 'Updating keeps your chat, tiles and cleaning steps and reads the new rows.' : 'This kind of file cannot update an old one.'}</>}</p>
    <div className="row">
      {same ? <Button variant="primary" label="Open it" isDisabled={busy} onClick={onOpen} /> : twin.can_update && <Button variant="primary" label="Update the old one" isDisabled={busy} onClick={onUpdate} />}
      <Button label={same ? 'Keep both' : 'Add as new'} isDisabled={busy} onClick={onKeep} />
      <Button variant="ghost" label="Cancel" isDisabled={busy} onClick={onCancel} />
    </div>
  </div>
}
