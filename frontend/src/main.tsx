import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Theme } from '@astryxdesign/core/theme'
import { ciaraTheme } from './theme/ciara.js'
import '@astryxdesign/core/astryx.css'
import './theme/ciara.css'
import './index.css'
import App from './App.tsx'
import { useMode } from './mode'

function Root() {
  return <Theme theme={ciaraTheme} mode={useMode()}><App /></Theme>
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
)
