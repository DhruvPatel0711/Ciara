import { Switch } from '@astryxdesign/core/Switch'
import { StatusDot } from '@astryxdesign/core/StatusDot'
import type { Health } from './api'
import { LogoMark } from './Logo'
import { setMode, setPalette, useMode, usePalette } from './mode'
import { PALETTES } from './palettes'
import { Storage } from './Storage'

// Settings (21st "Settings Panel" structure): grouped rows, label and description left, control right.
// Theme and palette persist through mode.ts as before.
export function Settings({ health }: { health: Health | null | undefined }) {
  const mode = useMode()
  const palette = usePalette()
  const chosen = PALETTES.find((p) => p.id === palette) ?? PALETTES[0]
  const conn = health === undefined ? 'Checking' : health ? null : 'Offline'
  const rows = [
    ['API', 'The local Ciara server', conn ?? 'ok'],
    ['Database', 'Metadata store (Postgres)', conn ?? health!.db],
    ['Planner model', 'Who plans questions; numbers always come from the engine', conn ?? health!.llm_provider],
  ]
  return (
    <section className="settings stack" aria-labelledby="settings">
      <h2 id="settings">Settings</h2>

      <div className="set-group" role="group" aria-labelledby="look-h">
        <h3 id="look-h">Look</h3>
        <div className="set-row">
          <div><b>Dark mode</b><p className="muted">Saved on this computer. With no choice saved, your system decides.</p></div>
          <Switch label="Dark mode" isLabelHidden value={mode === 'dark'} onChange={(on) => setMode(on ? 'dark' : 'light')} />
        </div>
        <fieldset className="palettes">
          <legend>Colour palette <span className="preview-mark"><LogoMark swatches={chosen.swatches} size={32} /> {chosen.name}</span></legend>
          {PALETTES.map((p) => (
            <label key={p.id} className="palette-card">
              <input type="radio" name="palette" value={p.id} checked={p.id === palette} onChange={() => setPalette(p.id)} />
              <span className="swatches" aria-hidden="true">
                {(['dark', 'main', 'light', 'accent'] as const).map((k) => <i key={k} style={{ background: p.swatches[k] }} />)}
              </span>
              {p.name}
            </label>
          ))}
        </fieldset>
      </div>

      <div className="set-group" role="group" aria-labelledby="conn-h">
        <h3 id="conn-h">Connections</h3>
        {rows.map(([name, desc, value]) => (
          <div className="set-row" key={name}>
            <div><b>{name}</b><p className="muted">{desc}</p></div>
            <span className="set-value">
              <StatusDot variant={value === 'Checking' ? 'neutral' : value === 'Offline' ? 'error' : name !== 'Planner model' ? (value === 'ok' ? 'success' : 'error') : value === 'none' ? 'warning' : 'success'}
                label={`${name}: ${value}`} />
              {value}
            </span>
          </div>
        ))}
      </div>

      <div className="set-group"><Storage /></div>
    </section>
  )
}
