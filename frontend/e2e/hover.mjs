// Points at and clicks every control at many window widths and reports any that moves the layout.
//   node e2e/hover.mjs [http://127.0.0.1:8012 [Dashboard|Files|Links|Settings] [390,1366]]      needs a running app with files in it (python backend/demo.py)
// Pointing may move nothing. A click may push what is below it (a part that opens), but nothing sideways, nothing above it, and it
// may never bring up the browser's own scrollbar.
import { chromium } from '@playwright/test'

const base = process.argv[2] ?? 'http://127.0.0.1:8012'
const only = process.argv[4]?.split(',').map(Number)  // these widths alone
const WIDTHS = only ?? [360, 390, 430, 480, 540, 600, 660, 700, 720, 768, 820, 880, 940, 1000, 1024, 1080, 1140, 1200, 1280, 1366, 1440, 1536, 1680, 1920]
const CLICK_WIDTHS = only ?? [390, 768, 1024, 1366, 1920]
// clicks that change the saved data, start work or leave the screen
const LEAVES = /remove|unpin|undo|delete|stop|run|pin |refresh|check|apply|preview|open|ask|set it up|see the watch|find|approve|combine|upload|choose|start|import|connect|test|save|data card/i
const b = await chromium.launch({ channel: 'msedge' })
const found = new Map()
const settled = (p) => p.waitForFunction("!document.querySelector('.counting') && ![...document.querySelectorAll('.working')].some((e) => e.checkVisibility())", null, { timeout: 60_000 })
// offsets ignore transforms, so a button that grows or lifts on purpose does not count
// What scrolls inside a box of fixed size may change, and so may the width of a line of text: neither moves the page
const BOXES = "[...document.querySelectorAll('#main :is(section, h2, h3, .glance-card, .halftone, .scroller, table, tr, .chart, li, button, aside, p)')].filter((e) => !e.parentElement.closest('.scroller > .view')).map((e) => [e, e.offsetLeft, e.offsetTop, e.offsetWidth, e.offsetHeight])"
const BAR = "document.documentElement.scrollHeight > innerHeight + 1 || document.documentElement.scrollWidth > innerWidth + 1 || document.getElementById('main').scrollWidth > document.getElementById('main').clientWidth + 1"
// where each box stands on the page, transforms left out, so a box inside a moved card is compared with the click's own place
const SPOTS = `(() => { const top = (e) => { let t = 0, l = 0; const me = e; for (; e && e.id !== 'main'; e = e.offsetParent) { t += e.offsetTop; l += e.offsetLeft } return [me, l, t, me.offsetWidth, me.offsetHeight] }; return ${BOXES}.map(([e]) => top(e)) })()`

function note(key, width, sample) {
  const old = found.get(key) ?? { widths: new Set(), sample }
  old.widths.add(width)
  found.set(key, old)
}
const WHO = (i) => `(() => { const e = window.__all[${i}]; return (e.closest('[data-picks]')?.getAttribute('aria-label') ?? e.closest('.glance-card')?.querySelector('h3')?.textContent ?? e.parentElement.className) + ' / ' + (e.getAttribute('aria-label') ?? e.textContent).slice(0, 30) })()`

async function openScreen(width, hash, pick) {
  const p = await b.newPage({ viewport: { width, height: 900 } })
  await p.addInitScript(`window.__bar = 0; (function tick() { if (document.documentElement && document.getElementById('main') && (document.documentElement.scrollHeight > innerHeight + 1)) window.__bar++; requestAnimationFrame(tick) })()`)
  await p.goto(`${base}/#/files`)
  if (pick) { await p.getByRole('button', { name: pick }).first().click(); await p.getByRole('link', { name: hash, exact: true }).click() }
  if (hash === 'Links') await p.getByRole('button', { name: 'All', exact: true }).click()
  await p.waitForTimeout(700)
  await settled(p)
  return p
}

async function sweep(width, hash, pick) {
  const p = await openScreen(width, hash, pick)
  const n = await p.evaluate("(window.__all = [...document.querySelectorAll('#main .viz :is(button, summary, tbody tr, [role=slider], input[type=range], td[data-pick])')].filter((e) => e.checkVisibility())).length")
  for (let i = 0; i < n; i++) {
    await p.evaluate(`window.__all[${i}].scrollIntoView({ block: 'center', behavior: 'instant' }); window.__was = ${BOXES}`)
    const box = await p.evaluate(`(() => { const r = window.__all[${i}].getBoundingClientRect(); return [r.x + r.width * 0.4, r.y + r.height / 2] })()`)
    await p.mouse.move(...box)
    for (const ms of [40, 220]) {  // during the change and after it
      await p.waitForTimeout(ms)
      const moved = await p.evaluate(`window.__was.filter(([e, l, t, w, h]) => e.isConnected && (Math.abs(e.offsetTop - t) > 1 || Math.abs(e.offsetHeight - h) > 1 || (e.tagName !== 'P' && Math.abs(e.offsetWidth - w) > 1))).map(([e, , t, w, h]) => \`\${e.tagName}.\${String(e.className).slice(0, 30)} top \${t}>\${e.offsetTop} h \${h}>\${e.offsetHeight} w \${w}>\${e.offsetWidth}\`)`)
      if (moved.length) {
        const who = await p.evaluate(WHO(i))
        note(`hover ${hash} | ${who.split(' / ')[0]}`, width, `${who} -> ${moved.slice(0, 3).join(' ; ')}`)
        break
      }
    }
    await p.mouse.move(2, 2)
    await p.waitForTimeout(30)
  }
  if (await p.evaluate('window.__bar')) note(`hover ${hash} | the browser's own bar appeared`, width, '')
  await p.close()
  return n
}

async function clicks(width, hash, pick) {
  const p = await openScreen(width, hash, pick)
  const n = await p.evaluate("(window.__all = [...document.querySelectorAll('#main :is(button, summary, [role=tab], [role=switch], input[type=radio], input[type=checkbox])')].filter((e) => e.checkVisibility() && !e.disabled)).length")
  let done = 0
  for (let i = 0; i < n; i++) {
    const name = await p.evaluate(`(() => { const e = window.__all[${i}]; return e.isConnected && e.checkVisibility() ? (e.getAttribute('aria-label') ?? '') + ' ' + (e.textContent || e.closest('label')?.textContent || '') : null })()`)
    if (name === null || LEAVES.test(name)) continue
    await p.evaluate(`window.__all[${i}].scrollIntoView({ block: 'center', behavior: 'instant' })`)
    for (const turn of ['on', 'off']) {  // pressed, then pressed again
      const was = await p.evaluate(`(() => { const e = window.__all[${i}]; if (!e.isConnected) return false; window.__was = ${SPOTS}; let t = 0; for (let x = e; x && x.id !== 'main'; x = x.offsetParent) t += x.offsetTop; window.__line = t; e.click(); return true })()`)
      if (!was) break
      await p.waitForTimeout(320)
      const moved = await p.evaluate(`(() => { const now = new Map(${SPOTS}.map((x) => [x[0], x])), me = window.__all[${i}]
        return window.__was.filter(([e, l, t, w]) => { const n = now.get(e); return n && w > 0 && e.checkVisibility() && !me.contains(e) && ((e.tagName !== 'P' && (Math.abs(n[1] - l) > 1 || Math.abs(n[3] - w) > 1)) || (t < window.__line - 1 && Math.abs(n[2] - t) > 1)) })
          .map(([e, l, t, w]) => { const n = now.get(e); return \`\${e.tagName}.\${String(e.className).slice(0, 30)} left \${l}>\${n[1]} top \${t}>\${n[2]} w \${w}>\${n[3]}\` }) })()`)
      if (moved.length) note(`click ${hash} | ${(await p.evaluate(WHO(i))).slice(0, 70)} ${turn}`, width, moved.slice(0, 3).join(' ; '))
      if (await p.evaluate(BAR)) note(`click ${hash} | ${name.trim().slice(0, 40)}: a bar appeared`, width, '')
    }
    done++
  }
  if (await p.evaluate('window.__bar')) note(`click ${hash} | the browser's own bar appeared`, width, '')
  await p.close()
  return done
}

const wanted = ([, , screen]) => !process.argv[3] || screen === process.argv[3]
const jobs = [
  ...CLICK_WIDTHS.flatMap((w) => [[clicks, w, 'Dashboard', /india_sales/], [clicks, w, 'Files', /messy_sales/], [clicks, w, 'Links', /india_sales/], [clicks, w, 'Settings', /india_sales/]]),
  ...WIDTHS.flatMap((w) => [[sweep, w, 'Dashboard', /india_sales/], [sweep, w, 'Dashboard', /customers/], [sweep, w, 'Files', /messy_sales/], [sweep, w, 'Links', /india_sales/]]),
].filter(wanted)
let hovered = 0, clicked = 0
await Promise.all(Array.from({ length: 4 }, async () => { for (let j; (j = jobs.shift());) { const n = await j[0](...j.slice(1)); if (j[0] === sweep) hovered += n; else clicked += n } }))
for (const [key, { widths, sample }] of found) console.log(`MOVES ${key} at ${[...widths].sort((x, y) => x - y).join(', ')}\n      ${sample}`)
console.log(`pointed at ${hovered} controls at ${WIDTHS.length} widths, clicked ${clicked} at ${CLICK_WIDTHS.length}: ${found.size} move the layout`)
await b.close()
process.exit(found.size ? 1 : 0)
