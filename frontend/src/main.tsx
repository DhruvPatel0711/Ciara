import { StrictMode, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { Theme } from '@astryxdesign/core/theme'
import { ciaraTheme } from './theme/ciara.js'
import '@astryxdesign/core/astryx.css'
import './theme/ciara.css'
import './index.css'
import './viz.css'
import App from './App.tsx'
import { tabIcon } from './Logo'
import { useMode, usePalette } from './mode'
import { paletteCss, PALETTES } from './palettes'

// palette overrides: unlayered, so they win over the Astryx theme layer
const style = document.createElement('style')
style.id = 'ciara-palettes'
style.textContent = paletteCss()
document.head.append(style)
if (!PALETTES.some((p) => p.id === document.documentElement.dataset.palette)) document.documentElement.dataset.palette = 'sierra'

function Root() {
  const palette = usePalette(), mode = useMode()
  useEffect(() => { document.querySelector('link[rel=icon]')!.setAttribute('href', tabIcon(PALETTES.find((p) => p.id === palette) ?? PALETTES[0], mode)) }, [palette, mode])
  return <Theme theme={ciaraTheme} mode={mode}><App /></Theme>
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
)
