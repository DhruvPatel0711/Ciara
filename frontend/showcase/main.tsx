// 21 components rebuilt from the user's references. Kept as the reference page; not part of the app build. See README.md.
import { createRoot } from 'react-dom/client'
import { Theme } from '@astryxdesign/core/theme'
import { ciaraTheme } from '../src/theme/ciara.js'
import '@astryxdesign/core/astryx.css'
import '../src/theme/ciara.css'
import '../src/index.css'
import './showcase.css'
import './looks.css'
import { setPalette, useMode, usePalette } from '../src/mode'
import { paletteCss, PALETTES } from '../src/palettes'
import { BlobReveal, GROUPS } from './parts'
import { Looks } from './looks'
import { Bar } from './scroll'

const style = document.createElement('style')
style.textContent = paletteCss()
document.head.append(style)
if (!PALETTES.some((p) => p.id === document.documentElement.dataset.palette)) document.documentElement.dataset.palette = 'sierra'

function Page() {
  const palette = usePalette()
  return (
    <div className="sc">
      <header className="sc-top">
        <h1>Component showcase</h1>
        <p>21 components, 3 from each of your references. All numbers here are made-up sample data.</p>
        <div className="sc-palettes" role="group" aria-label="Palette">
          {PALETTES.map((p) => <button key={p.id} type="button" aria-pressed={p.id === palette} onClick={() => setPalette(p.id)}>
            <i style={{ background: p.swatches.main }} /><i style={{ background: p.swatches.accent }} />{p.name}</button>)}
          <BlobReveal compact />
        </div>
      </header>
      <main>
        <Looks />
        {GROUPS.map(([source, items], g) => (
          <section key={source}>
            <h2>{source}</h2>
            <div className="sc-grid">{items.map(([name, use, C, wide], i) => (
              <article key={name} className={wide ? 'wide' : undefined}><header><b>{g * 3 + i + 1}. {name}</b><span>{use}</span></header><div className="sc-body"><C /></div></article>
            ))}</div>
          </section>
        ))}
      </main>
      <Bar kind="page" />
    </div>
  )
}
const Root = () => <Theme theme={ciaraTheme} mode={useMode()}><Page /></Theme>
createRoot(document.getElementById('root')!).render(<Root />)
