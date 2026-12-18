// Hovers every control at many window widths and reports any that moves the layout.
//   node e2e/hover.mjs [http://127.0.0.1:8012 [Board|Files|Links]]      needs a running app with files in it (python backend/demo.py)
import { chromium } from '@playwright/test'

const base = process.argv[2] ?? 'http://127.0.0.1:8012'
const WIDTHS = [360, 390, 430, 480, 540, 600, 660, 700, 720, 768, 820, 880, 940, 1000, 1024, 1080, 1140, 1200, 1280, 1366, 1440, 1536, 1680, 1920]
const b = await chromium.launch({ channel: 'msedge' })
const found = new Map()
const settled = (p) => p.waitForFunction("!document.querySelector('.counting') && ![...document.querySelectorAll('.working')].some((e) => e.checkVisibility())", null, { timeout: 60_000 })
// offsets ignore transforms, so a button that grows or lifts on purpose does not count
// What scrolls inside a box of fixed size may change, and so may the width of a line of text: neither moves the page
const BOXES = "[...document.querySelectorAll('#main :is(section, h2, h3, .glance-card, .halftone, .scroller, table, tr, .chart, li, button, aside, p)')].filter((e) => !e.parentElement.closest('.scroller > .view')).map((e) => [e, e.offsetLeft, e.offsetTop, e.offsetWidth, e.offsetHeight])"

async function sweep(width, hash, pick) {
  const p = await b.newPage({ viewport: { width, height: 900 } })
  await p.goto(`${base}/#/files`)
  if (pick) { await p.getByRole('button', { name: pick }).first().click(); await p.getByRole('link', { name: hash, exact: true }).click() }
  if (hash === 'Links') await p.getByRole('button', { name: 'All', exact: true }).click()
  await p.waitForTimeout(700)
  await settled(p)
  const n = await p.evaluate("(window.__all = [...document.querySelectorAll('#main .viz :is(button, summary, tbody tr, [role=slider], input[type=range], td[data-pick])')].filter((e) => e.checkVisibility())).length")
  for (let i = 0; i < n; i++) {
    await p.evaluate(`window.__all[${i}].scrollIntoView({ block: 'center', behavior: 'instant' }); window.__was = ${BOXES}`)
    const box = await p.evaluate(`(() => { const r = window.__all[${i}].getBoundingClientRect(); return [r.x + r.width * 0.4, r.y + r.height / 2] })()`)
    await p.mouse.move(...box)
    for (const ms of [40, 220]) {  // during the change and after it
      await p.waitForTimeout(ms)
      const moved = await p.evaluate(`window.__was.filter(([e, l, t, w, h]) => e.isConnected && (Math.abs(e.offsetTop - t) > 1 || Math.abs(e.offsetHeight - h) > 1 || (e.tagName !== 'P' && Math.abs(e.offsetWidth - w) > 1))).map(([e, , t, w, h]) => \`\${e.tagName}.\${String(e.className).slice(0, 30)} top \${t}>\${e.offsetTop} h \${h}>\${e.offsetHeight} w \${w}>\${e.offsetWidth}\`)`)
      if (moved.length) {
        const who = await p.evaluate(`(() => { const e = window.__all[${i}]; return (e.closest('[data-picks]')?.getAttribute('aria-label') ?? e.closest('.glance-card')?.querySelector('h3')?.textContent ?? e.parentElement.className) + ' / ' + (e.getAttribute('aria-label') ?? e.textContent).slice(0, 30) })()`)
        const key = `${hash} | ${who.split(' / ')[0]}`
        const old = found.get(key) ?? { widths: new Set(), sample: `${who} -> ${moved.slice(0, 3).join(' ; ')}` }
        old.widths.add(width)
        found.set(key, old)
        break
      }
    }
    await p.mouse.move(2, 2)
    await p.waitForTimeout(30)
  }
  await p.close()
  return n
}

const jobs = WIDTHS.flatMap((w) => [[w, 'Board', /india_sales/], [w, 'Board', /customers/], [w, 'Files', /messy_sales/], [w, 'Links', /india_sales/]]).filter(([, screen]) => !process.argv[3] || screen === process.argv[3])
let hovered = 0
await Promise.all(Array.from({ length: 4 }, async () => { for (let j; (j = jobs.shift());) hovered += await sweep(...j) }))
for (const [key, { widths, sample }] of found) console.log(`MOVES ${key} at ${[...widths].sort((x, y) => x - y).join(', ')}\n      ${sample}`)
console.log(`hovered ${hovered} controls at ${WIDTHS.length} widths: ${found.size} move the layout`)
await b.close()
process.exit(found.size ? 1 : 0)
