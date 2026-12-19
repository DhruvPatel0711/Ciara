import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'

// X3: the 21 components in the real screens, on engine data. SHOTS=<folder> also saves screenshots.
const sample = (name: string) => fileURLToPath(new URL(`../../data/sample/${name}`, import.meta.url))
const theme = (process.env.E2E_THEME ?? 'light') as 'light' | 'dark'
const shot = async (page: Page, name: string) => { if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${theme}-${name}.png` }) }
test.use({ colorScheme: theme, viewport: { width: 1440, height: 900 } })

/** Every number has landed and every finite animation has ended. */
async function settled(page: Page) {
  await expect(page.locator('.counting, .answer .word')).toHaveCount(0)
  await page.waitForFunction("document.getAnimations().every((a) => a.playState !== 'running' || a.effect?.getTiming().iterations === Infinity)")
}
async function axe(page: Page, what: string) {
  await settled(page)
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  const bad = r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')
  expect(bad.map((v) => `${v.id}: ${v.nodes.map((n) => `${n.target.join(' ')} ${n.any[0]?.message ?? ''}`).slice(0, 4).join(' | ')}`), `axe on ${what}`).toEqual([])
}
async function upload(page: Page, name: string) {
  await page.getByRole('link', { name: 'Files', exact: true }).click()
  await page.getByRole('region', { name: 'Files' }).locator('input[type=file]').first().setInputFiles(sample(name))
  const keep = page.getByRole('button', { name: /^(Keep both|Add as new)$/ })  // an earlier test may have added the same file
  await expect(keep.or(page.getByRole('button', { name: 'Ask about this file' })).first()).toBeVisible({ timeout: 60_000 })
  if (await keep.isVisible()) await keep.click()
  await expect(page.getByRole('heading', { level: 2, name: new RegExp(`^${name.replace('.', '\\.')} · [\\d,]+ rows$`) })).toBeVisible({ timeout: 60_000 })
}
const nav = (page: Page, name: string) => page.getByRole('link', { name, exact: true }).click()

test('the components in their screens', async ({ page }) => {
  test.setTimeout(240_000)
  const problems: string[] = []
  page.on('pageerror', (e) => problems.push(e.message))
  page.on('console', (m) => { if (m.type() === 'error') problems.push(m.text()) })
  await page.goto('/')
  await upload(page, 'india_sales.csv')

  await test.step('Files: range meter and tick gauges', async () => {
    await page.getByRole('button', { name: /^Data quality/ }).click()
    const quality = page.getByRole('region', { name: 'How complete the rows are' })
    await quality.getByRole('button', { name: /^Good, 75 to 100%/ }).click()
    await expect(quality.getByRole('region', { name: 'Good rows' }).getByRole('listitem').first()).toContainText('Row ')
    await axe(page, 'row quality')
    await quality.scrollIntoViewIfNeeded()
    await shot(page, '1-files')
  })

  const ask = page.getByRole('region', { name: 'Ask a question' })
  await test.step('Chat: composer, answer with sheet, capsules, route', async () => {
    await nav(page, 'Chat')
    const box = ask.getByLabel('Ask about this file'), ready = ask.getByRole('group', { name: 'Suggested questions' }).getByRole('button').first()
    await ready.hover()
    await expect(box).toHaveAttribute('placeholder', (await ready.textContent())!)
    await axe(page, 'composer')
    await shot(page, '2-composer')
    await box.fill('net sales by channel')
    await box.press('Enter')
    await page.getByRole('region', { name: 'Plan to approve' }).getByRole('button', { name: 'Run' }).click()
    await expect(ask.locator('.answer')).toBeVisible({ timeout: 60_000 })
    await settled(page)
    const cite = ask.locator('.answer .cite')
    expect(await cite.count()).toBeGreaterThanOrEqual(3)
    const said = (await cite.nth(1).textContent())!
    await cite.nth(1).click()
    await expect(ask.locator('td[data-from]')).toHaveText(said)
    const pill = ask.getByRole('group', { name: /Net sales by channel/i }).getByRole('button').first()
    await pill.focus()
    await page.keyboard.press('ArrowRight')
    await page.keyboard.press('Enter')
    await expect(ask.getByRole('group', { name: /Net sales by channel/i }).getByRole('button').nth(1)).toHaveAttribute('aria-pressed', 'true')
    await page.getByRole('button', { name: 'Where this answer came from' }).click()
    await ask.getByRole('button', { name: 'Answer', exact: true }).click()
    await expect(ask.locator('.stop-card')).toContainText('net sales by channel')
    await axe(page, 'answer')
    await ask.locator('.split').scrollIntoViewIfNeeded()
    await shot(page, '3-answer')
    await ask.locator('.route').scrollIntoViewIfNeeded()
    await shot(page, '4-route')
    await ask.getByRole('button', { name: 'Pin to dashboard' }).click()
    await expect(ask.getByRole('button', { name: 'Pinned to dashboard' })).toBeVisible({ timeout: 60_000 })
  })

  await test.step('Chat: battery columns, overlapping blocks, funnel', async () => {
    const tool = async (name: string) => { await ask.getByRole('button', { name: 'Run a tool' }).click(); await expect(page.getByRole('menuitem', { name })).toBeVisible(); await settled(page); await page.getByRole('menuitem', { name }).click() }
    const tools = page.getByRole('region', { name: 'Analysis tools' })
    await tool('Compare groups')
    await tools.getByRole('button', { name: 'Next' }).click()
    await tools.getByRole('combobox', { name: 'Group by' }).click()
    await page.getByRole('option', { name: 'channel', exact: true }).click()
    await tools.getByRole('button', { name: 'Run' }).click()
    const battery = ask.getByRole('group', { name: 'Median by channel' })
    await battery.getByRole('button').first().click({ timeout: 60_000 })
    await expect(battery.getByText('baseline')).toBeVisible()
    await axe(page, 'compare')
    await battery.scrollIntoViewIfNeeded()
    await shot(page, '5-battery')
    await tool('Cohort retention')
    await tools.getByRole('button', { name: 'Run' }).click()
    const funnel = ask.getByRole('group', { name: 'Customers by number of days they bought on' })
    await funnel.getByRole('button', { name: /^2\+ days/ }).click({ timeout: 60_000 })
    await ask.getByRole('group', { name: /Customers who could return/ }).getByRole('button').first().click()
    await axe(page, 'cohort')
    await ask.getByRole('group', { name: /Customers who could return/ }).scrollIntoViewIfNeeded()
    await shot(page, '6-cohort')
  })

  await test.step('Board: pills, overview, your questions', async () => {
    await nav(page, 'Dashboard')
    await page.getByRole('group', { name: /share of the total/ }).first().getByRole('button').first().click()
    await settled(page)
    await shot(page, '7-tile')
    const glance = page.getByRole('region', { name: /at a glance/ })
    await glance.getByRole('group', { name: 'Months' }).getByRole('button').first().click()
    await expect(glance.getByRole('button', { name: 'Back to average' })).toBeVisible()
    await glance.getByRole('slider', { name: 'Day', exact: true }).focus()
    await page.keyboard.press('ArrowLeft')
    await glance.getByRole('group', { name: 'Days of the week' }).getByRole('button').first().click()
    await glance.getByRole('button', { name: 'Rows' }).click()
    await axe(page, 'overview')
    await glance.scrollIntoViewIfNeeded()
    await shot(page, '8-overview')
    await glance.getByRole('table').scrollIntoViewIfNeeded()
    await shot(page, '9-overview-b')
    const work = page.getByRole('region', { name: 'Your questions' })
    await work.getByRole('button', { name: '%' }).or(work.getByRole('button', { name: 'Percent' })).first().click()
    await work.getByRole('button', { name: /^Asked/ }).click()
    await work.getByRole('button', { name: 'Show the files' }).click()
    await axe(page, 'your questions')
    await work.scrollIntoViewIfNeeded()
    await shot(page, '10-work')
    await work.locator('.halftone').scrollIntoViewIfNeeded()
    await shot(page, '11-work-b')
    await work.getByRole('button', { name: 'Ask again: net sales by channel' }).first().focus()
    await page.keyboard.press('Enter')
    await expect(ask.getByLabel('Ask about this file')).toHaveValue('net sales by channel')
    await nav(page, 'Dashboard')
    await page.getByRole('button', { name: 'Set it up' }).click()
    await expect(page.getByLabel('Full path of a file or folder')).toBeFocused()
  })

  await test.step('Top line: where you are in plain text, and the logo', async () => {
    await nav(page, 'Dashboard')
    await expect(page.getByRole('heading', { name: 'My dashboard' })).toBeVisible()
    const top = page.getByRole('banner')
    await expect(top).toContainText('Dashboard›india_sales.csv')
    await expect(top.getByRole('button')).toHaveCount(0)
    await top.getByRole('link', { name: 'Ciara, go to Chat' }).click()
    await expect(ask).toBeVisible()
  })

  await test.step('Board: a tile and a card each ask in Chat', async () => {
    await nav(page, 'Dashboard')
    const tile = page.getByRole('article').first()
    await expect(tile).toContainText('Follows india_sales.csv')
    await tile.getByRole('button', { name: 'Ask in Chat' }).click()
    await expect(ask.getByLabel('Ask about this file')).not.toHaveValue('')
    await nav(page, 'Dashboard')
    await page.getByRole('button', { name: 'Ask in Chat: net sales by month' }).click()
    await expect(ask.getByLabel('Ask about this file')).toHaveValue('net sales by month')
  })

  await test.step('Settings: the theme spreads', async () => {
    await page.setViewportSize({ width: 1366, height: 650 })  // a normal laptop, less the browser's own bars
    await nav(page, 'Settings')
    await settled(page)
    expect(await page.evaluate('document.getElementById("main").scrollHeight - document.getElementById("main").clientHeight'), 'Settings fits one screen').toBeLessThanOrEqual(1)
    // highlighted text wears the palette's pair, compared with a probe that uses the same tokens
    for (const name of ['Lagoon', 'Sierra']) {
      await page.getByRole('radio', { name, exact: true }).check({ force: true })
      const [marked, pair] = await page.evaluate(`(() => { const h = document.querySelector('#main h2'), s = getComputedStyle(h, '::selection'), i = h.appendChild(document.createElement('i')); i.style.cssText = 'transition: none; background: var(--color-accent); color: var(--color-on-accent)'
        const p = getComputedStyle(i), out = [[s.backgroundColor, s.color], [p.backgroundColor, p.color]]; i.remove(); return out })()`) as string[][]
      expect(marked, `${name}, highlighted text`).toEqual(pair)
    }
    const dark = page.getByRole('switch', { name: 'Dark mode' }), was = await dark.getAttribute('aria-checked')
    await dark.click()
    await expect(dark).toHaveAttribute('aria-checked', was === 'true' ? 'false' : 'true')
    await axe(page, 'settings')
    await shot(page, '12-settings')
    await dark.click()
    await settled(page)
    await page.evaluate("document.querySelector('[role=switch][aria-label=\"Dark mode\"]').click()")  // twice in a row: this used to crash the page
    await page.waitForTimeout(200)
    await page.evaluate("document.querySelector('[role=switch][aria-label=\"Dark mode\"]').click()")
    await expect(dark).toHaveAttribute('aria-checked', String(was))
  })
  expect(problems).toEqual([])
})

test('Chat takes a file, asks about one you already have, and folds the data card', async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 900 })
  await page.goto('/')
  await upload(page, 'customers.csv')
  await nav(page, 'Chat')
  const chat = page.getByRole('region', { name: 'Chat', exact: true }), files = () => page.evaluate("fetch('/api/datasets').then((r) => r.json()).then((x) => x.length)")
  const before = await files()
  await chat.getByLabel('Add a file to ask about').setInputFiles(sample('customers.csv'))
  const twin = page.getByRole('group', { name: 'You already have this file' })
  await expect(twin).toBeVisible({ timeout: 30_000 })
  await axe(page, 'a file you already have')
  expect(await files(), 'nothing is added before the answer').toBe(before)
  await twin.getByRole('button', { name: 'Open it' }).click()
  await expect(twin).toBeHidden()

  const changed = { name: 'customers.csv', mimeType: 'text/csv', buffer: Buffer.from(`customer_id,segment,note_${Date.now()}\nC1,Gold,a\nC2,Silver,b\nC3,Gold,c\n`) }
  await chat.getByLabel('Add a file to ask about').setInputFiles(changed)
  await page.getByRole('group', { name: 'You already have a customers.csv' }).getByRole('button', { name: 'Add as new' }).click()
  await expect(chat.getByRole('heading', { name: 'customers.csv · 3 rows' })).toBeVisible({ timeout: 30_000 })  // ready to ask, still in Chat
  expect(await files()).toBe(Number(before) + 1)

  const card = page.getByRole('complementary', { name: 'Data card' })
  await card.getByRole('button', { name: 'Hide' }).click()
  await expect(card).toBeHidden()
  await shot(page, 'chat-folded')
  await page.reload()
  await nav(page, 'Files')
  await page.getByRole('list', { name: 'Your files' }).getByRole('button', { name: /customers/ }).first().click()
  await expect(chat.getByRole('button', { name: 'Data card' })).toBeVisible()  // the choice is remembered
  await chat.getByRole('button', { name: 'Data card' }).click()
  await expect(card).toBeVisible()

  const box = chat.getByLabel('Ask about this file'), tall = async () => (await box.boundingBox())!.height, one = await tall()
  expect(one).toBeLessThan(50)
  await box.fill('one\ntwo\nthree')
  expect(await tall()).toBeGreaterThan(one + 20)
})

test('Files: find by name, delete for good after a confirmation, and the form for a database', async ({ page }) => {
  await page.goto('/')
  const files = page.getByRole('region', { name: 'Files' }), list = page.getByRole('list', { name: 'Your files' })
  await upload(page, 'customers.csv')  // one that stays: with no file left, the first-run screen comes back
  for (const name of ['gone_one.csv', 'gone_two.csv']) {
    await nav(page, 'Files')
    await files.locator('input[type=file]').first().setInputFiles({ name, mimeType: 'text/csv', buffer: Buffer.from(`id,city,made\n1,Pune,${name}${Date.now()}\n2,Agra,x\n`) })
    await expect(page.getByRole('heading', { level: 2, name: new RegExp(`^${name}`) })).toBeVisible({ timeout: 30_000 })
  }
  await files.getByRole('searchbox', { name: 'Search files' }).fill('gone_')
  await expect(list.getByRole('listitem')).toHaveCount(2)
  await axe(page, 'file list')
  await shot(page, 'files-find')
  await expect(list.getByRole('checkbox')).toHaveCount(0)
  await files.getByRole('button', { name: 'Select', exact: true }).click()
  for (const name of ['gone_one.csv', 'gone_two.csv']) await list.getByRole('checkbox', { name: `Select ${name}` }).check()
  await files.getByRole('button', { name: 'Delete', exact: true }).click()
  const ask = page.getByRole('alertdialog')
  await expect(ask).toContainText('This cannot be undone')
  await ask.getByRole('button', { name: 'Cancel' }).click()
  await expect(list.getByRole('listitem')).toHaveCount(2)  // nothing went
  await files.getByRole('button', { name: 'Delete', exact: true }).click()
  await ask.getByRole('button', { name: 'Delete for good' }).click()
  await expect(list.getByRole('listitem')).toHaveCount(0)
  await files.getByRole('searchbox', { name: 'Search files' }).fill('')
  await expect(list).not.toContainText('gone_')

  await files.getByRole('button', { name: 'Connect a database' }).click()
  const form = page.getByRole('form', { name: 'New connection' })
  const another = page.getByRole('button', { name: 'New connection' })  // only where a connection is already set up (DB_SOURCES)
  await expect(form.or(another)).toBeVisible()
  if (await another.isVisible()) await another.click()
  await form.getByLabel(/^Name/).fill('nowhere')
  await form.getByLabel(/^Database/).fill('x')
  await form.getByLabel(/^User/).fill('reader')
  await form.getByLabel(/^Password/).fill('made-up-for-this-test')
  await form.getByRole('spinbutton', { name: 'Port' }).fill('1')  // nothing listens there
  await form.getByRole('button', { name: 'Test connection' }).click()
  await expect(page.getByText(/nothing is listening|did not answer/)).toBeVisible({ timeout: 30_000 })
  await axe(page, 'database form')
  await shot(page, 'files-database')
})

test('the page never grows past the window while numbers count up', async ({ page }) => {
  // counted in every frame: the browser's own bar used to flash and push everything sideways
  await page.addInitScript(`window.__tall = []; (function tick() { const d = document.documentElement, m = document.getElementById('main'), gap = (e) => e.scrollWidth - e.clientWidth
    if (d && m && (d.scrollHeight > innerHeight + 1 || gap(d) > 1 || gap(m) > 1)) window.__tall.push(location.hash + ' ' + d.scrollHeight + ' ' + gap(d) + ' ' + gap(m)); requestAnimationFrame(tick) })()`)
  await page.goto('/')
  await upload(page, 'india_sales.csv')
  for (const screen of ['Chat', 'Files', 'Dashboard', 'Links', 'Settings']) {
    await nav(page, screen)
    await page.waitForLoadState('networkidle')
    await settled(page)
  }
  expect(await page.evaluate('[...new Set(window.__tall)]')).toEqual([])
})

for (const [width, height] of [[1440, 900], [1280, 600], [1024, 700], [800, 600], [390, 640]]) {
  test(`the bottom menu never covers the question box at ${width} by ${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await page.goto('/')
    await upload(page, 'india_sales.csv')
    await nav(page, 'Chat')
    const ask = page.getByRole('region', { name: 'Ask a question' })  // an empty chat is too short to reach the menu
    await ask.getByLabel('Ask about this file').fill('net sales by region')
    await ask.getByRole('button', { name: 'Ask', exact: true }).click()
    await ask.getByRole('button', { name: 'Run', exact: true }).click()
    await expect(ask.getByRole('button', { name: 'Pin to dashboard' })).toBeVisible({ timeout: 30_000 })
    await settled(page)
    // both boxes as they are seen: what main cuts off is not covered, it is scrolled away
    const covered = () => page.evaluate(`(() => { const [box, menu, main] = ['.composer', '.bottom-nav', '#main'].map((s) => document.querySelector(s).getBoundingClientRect())
      return Math.max(0, Math.min(box.bottom, main.bottom) - Math.max(box.top, menu.top)) })()`)
    const end = await page.evaluate('document.getElementById("main").scrollHeight')
    for (let y = 0; y <= Number(end); y += 40) {
      await page.evaluate(`document.getElementById("main").scrollTo({ top: ${y}, behavior: 'instant' })`)
      expect(await covered(), `scrolled to ${y}`).toBeLessThanOrEqual(1)
      await expect(page.locator('.composer'), `the question box is in sight, scrolled to ${y}`).toBeInViewport({ ratio: 0.99 })
    }
    await expect(page.getByRole('button', { name: 'Ask', exact: true })).toBeInViewport({ ratio: 1 })
    await shot(page, `composer-${width}x${height}`)
  })
}

test('on a phone nothing runs off the side, and a tap does what a click does', async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, colorScheme: theme })
  const page = await context.newPage()
  await page.goto('/')
  await upload(page, 'india_sales.csv')
  for (const screen of ['Files', 'Chat', 'Dashboard', 'Settings']) {
    await nav(page, screen)
    if (screen === 'Dashboard') {
      const months = page.getByRole('group', { name: 'Months' }).getByRole('button')
      // all three sections are in, so the height is final
      for (const name of ['My dashboard', 'Month by month', 'How they ended']) await expect(page.getByRole('heading', { name })).toBeVisible()
      await settled(page)
      const tall = () => page.evaluate('document.getElementById("main").scrollHeight'), was = await tall()
      for (const i of [1, 5, 7]) { await months.nth(i).hover(); await settled(page); expect(await tall(), 'pointing at a month moves the page').toBe(was) }
      await months.first().tap()
      await expect(months.first()).toHaveAttribute('aria-pressed', 'true')
    }
    await settled(page)
    expect(await page.evaluate('document.getElementById("main").scrollWidth - document.getElementById("main").clientWidth'), screen).toBeLessThanOrEqual(1)
    if (screen === 'Files') {  // a table too wide for the phone: one block per row, each value beside its column name
      const wide = await page.evaluate(`(async () => { const v = document.querySelector('.column-box > .view'); for (const r of v.querySelectorAll('tr')) for (let i = 0; i < 9; i++) { const c = r.lastElementChild.cloneNode(true); c.textContent = r.closest('thead') ? 'Column ' + i : 'unbreakable_value_' + i; r.append(c) }
        await new Promise((d) => setTimeout(d, 200)); return { folded: 'folded' in v.dataset, name: v.querySelector('tbody tr').lastElementChild.dataset.label, over: v.scrollWidth - v.clientWidth } })()`)
      expect(wide).toEqual({ folded: true, name: 'Column 8', over: 0 })
      await page.locator('.column-box').scrollIntoViewIfNeeded()
    }
    await shot(page, `phone-${screen}`)
  }
  await context.close()
})
