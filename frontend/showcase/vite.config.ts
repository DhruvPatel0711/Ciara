import react from '@vitejs/plugin-react'
import { renameSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { defineConfig, type Plugin } from 'vite'

const here = fileURLToPath(new URL('.', import.meta.url))

/** Puts the script and the styles inside the page, so one .html file opens by itself in any browser. */
const oneFile: Plugin = {
  name: 'one-file',
  enforce: 'post',
  generateBundle(_, bundle) {
    const page = bundle['index.html']
    if (page?.type !== 'asset') throw new Error('no page in the build')
    let html = String(page.source)
    for (const [name, file] of Object.entries(bundle)) {
      if (file === page) continue
      const body = file.type === 'chunk' ? file.code : String(file.source)
      const tag = file.type === 'chunk' ? `<script type="module">${body.replaceAll('</script', '<\\/script')}</script>` : `<style>${body}</style>`
      const link = new RegExp(`<(script|link)[^>]*${name.replace(/[.\\]/g, '\\$&')}[^>]*>(</script>)?`)
      if (!link.test(html)) throw new Error(`${name} is not linked from the page`)
      html = html.replace(link, () => tag)
      delete bundle[name]
    }
    page.source = html
  },
  closeBundle() { renameSync(`${here}dist/index.html`, `${here}ciara-showcase.html`) },
}

// npm run showcase
export default defineConfig({
  root: here,
  base: './',
  plugins: [react(), oneFile],
  build: { outDir: 'dist', emptyOutDir: true, assetsInlineLimit: 1e8, modulePreload: false, rollupOptions: { output: { inlineDynamicImports: true } } },
})
