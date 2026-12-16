// Writes each Hairline figure's rest pose as a static SVG for the app's empty states.
// Run from frontend/: node figures/extract.mjs <built-pages-dir>  (pages from hairline-create's build.mjs)
// Needs playwright-core from the hairline look cache (%LOCALAPPDATA%\hairline-look).
import { createRequire } from 'node:module'
import { writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

const cache = process.env.HAIRLINE_LOOK_CACHE ?? join(process.env.LOCALAPPDATA ?? '', 'hairline-look')
const { chromium } = createRequire(join(cache, 'package.json'))('playwright-core')
const dir = process.argv[2]
const browser = await chromium.launch({ channel: 'chrome' }).catch(() => chromium.launch())
const page = await browser.newPage()
for (const name of ['drawer', 'plinth', 'slip']) {
  await page.goto(pathToFileURL(join(dir, `hairline-${name}.html`)).href)
  await page.waitForTimeout(1500)
  const svg = await page.evaluate(() => {
    const s = document.querySelector('svg[viewBox="0 0 400 320"]').cloneNode(true)
    const b = document.querySelector('svg[viewBox="0 0 400 320"]').getBBox()
    s.setAttribute('viewBox', [b.x - 3, b.y - 3, b.width + 6, b.height + 6].map((n) => Math.round(n)).join(' '))
    for (const a of [...s.attributes]) if (!['viewBox'].includes(a.name)) s.removeAttribute(a.name)
    s.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
    s.setAttribute('class', 'hl')
    s.querySelectorAll('*').forEach((el) => { el.removeAttribute('style'); if (el.getAttribute('d') === '') el.remove() })
    return s.outerHTML
  })
  writeFileSync(join('src', 'figures', `${name}.svg`), svg + '\n')
  console.log(name, svg.length)
}
await browser.close()
