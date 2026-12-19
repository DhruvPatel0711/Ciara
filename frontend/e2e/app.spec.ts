import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const sample = (name: string) => fileURLToPath(new URL(`../../data/sample/${name}`, import.meta.url))

/** WCAG 2.2 AA scan of the page as it is now; fails on serious or critical issues. */
// W2: analysis tools sit in one "Run a tool" menu under the composer
async function openTool(page: Page, name: string) {
  await page.getByRole('region', { name: 'Ask a question' }).getByRole('button', { name: 'Run a tool' }).click()
  await page.getByRole('menuitem', { name }).click()
}
async function axe(page: Page, what: string) {
  await expect(page.locator('.answer .word, .counting')).toHaveCount(0)  // W3: audit the settled answer, not words mid-fade
  // paced plan steps fade in too: scan once no finite animation is running (the Ask star border loops forever)
  await page.waitForFunction("document.getAnimations().every((a) => a.playState !== 'running' || a.effect?.getTiming().iterations === Infinity)")
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  const bad = r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')
  expect(bad.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`), `axe on ${what}`).toEqual([])
}

async function upload(page: Page, path: string) {
  const name = path.split(/[\\/]/).pop()!
  await page.getByRole('link', { name: 'Files', exact: true }).click()
  await page.getByRole('region', { name: 'Files' }).locator('input[type=file]').first().setInputFiles(path)
  const keep = page.getByRole('button', { name: /^(Keep both|Add as new)$/ })  // an earlier test may have added the same file
  await expect(keep.or(page.getByRole('button', { name: 'Ask about this file' })).first()).toBeVisible({ timeout: 60_000 })
  if (await keep.isVisible()) await keep.click()
  await expect(page.getByRole('heading', { level: 2, name: new RegExp(`^${name.replace('.', '\\.')} · [\\d,]+ rows$`) })).toBeVisible({ timeout: 60_000 })
}

/** Opening a file goes to Chat; upload stays on Files, where the data card is built. */
const toChat = (page: Page) => page.getByRole('link', { name: 'Chat', exact: true }).click()
const toFiles = (page: Page) => page.getByRole('link', { name: 'Files', exact: true }).click()

/** Astryx Selector: open the combobox, then pick the option (the list opens in a popover outside the region). */
async function choose(scope: ReturnType<Page['getByRole']>, label: string, option: string) {
  await scope.getByRole('combobox', { name: label }).click()
  await scope.page().getByRole('option', { name: option, exact: true }).click()
}

// E2E_THEME=dark runs the same flows and axe scans in dark mode (no saved choice, so the OS preference decides).
test.use({ colorScheme: (process.env.E2E_THEME ?? 'light') as 'light' | 'dark' })
test.beforeEach(async ({ page }) => { await page.goto('/') })

test('upload, fix a warning, ask, approve, download the report', async ({ page }) => {
  await upload(page, sample('messy_sales.csv'))
  await axe(page, 'data card')

  const warnings = page.getByRole('list', { name: 'Data warnings' })
  await warnings.getByRole('button').first().click()
  const preview = page.getByRole('region', { name: 'Preview change' })
  await expect(preview).toBeVisible()
  for (const box of await preview.getByRole('checkbox').all()) await box.check()
  await axe(page, 'cleaning preview')
  await preview.getByRole('button', { name: 'Apply' }).click()
  await expect(page.getByRole('heading', { name: 'Cleaning steps' })).toBeVisible({ timeout: 30_000 })  // a new snapshot and profile: over 5 s under load

  await toChat(page)
  const ask = page.getByRole('region', { name: 'Ask a question' })
  await ask.getByLabel('Ask about this file').fill('orders by region')
  await ask.getByRole('button', { name: 'Ask', exact: true }).click()
  const plan = page.getByRole('region', { name: 'Plan to approve' })
  await expect(plan).toBeVisible()
  await axe(page, 'plan')
  await plan.getByRole('button', { name: 'Run' }).click()
  await expect(ask.locator('.answer')).toBeVisible({ timeout: 60_000 })
  await axe(page, 'answer')

  const download = page.waitForEvent('download')
  await ask.getByRole('link', { name: 'Download PDF' }).click()
  expect((await download).suggestedFilename()).toMatch(/\.pdf$/)
})

test('compare groups', async ({ page }) => {
  await upload(page, sample('india_sales.csv'))
  await toChat(page)
  const ask = page.getByRole('region', { name: 'Ask a question' })
  await openTool(page, 'Compare groups')
  const tools = page.getByRole('region', { name: 'Analysis tools' })
  await axe(page, 'tool question')
  await tools.getByRole('button', { name: 'Next' }).click()
  await choose(tools, 'Group by', 'channel')
  await tools.getByRole('button', { name: 'Run' }).click()
  await expect(ask.getByText('How this was tested')).toBeVisible({ timeout: 60_000 })
  await expect(ask.getByRole('table', { name: 'By group' })).toBeVisible()
  await expect(tools).toBeHidden()  // the form closes; the result is a message
  await axe(page, 'compare result')

  await page.getByRole('button', { name: 'Data card', exact: true }).click()
  const sheet = page.getByRole('dialog', { name: 'Data card' })
  await expect(sheet.getByRole('table', { name: 'Column profile' })).toBeVisible()
  await axe(page, 'data card sheet')
  await page.keyboard.press('Escape')
  await expect(sheet).toBeHidden()
})

test('cohort retention, by keyboard only', async ({ page }) => {
  await upload(page, sample('india_sales.csv'))
  await toChat(page)
  const ask = page.getByRole('region', { name: 'Ask a question' })
  await ask.getByRole('button', { name: 'Run a tool' }).focus()
  await page.keyboard.press('Enter')  // opens the menu on its first row; arrows walk to the tool
  const item = page.getByRole('menuitem', { name: 'Cohort retention' })
  for (let i = 0; i < 12 && !(await item.evaluate((el) => el === el.ownerDocument.activeElement)); i++) await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  const tools = page.getByRole('region', { name: 'Analysis tools' })
  await expect(tools.getByText('For how many months should I follow each customer?')).toBeVisible()
  const months = tools.getByLabel('Months to follow')
  for (let i = 0; i < 40 && !(await months.evaluate((el) => el === el.ownerDocument.activeElement)); i++) await page.keyboard.press('Shift+Tab')  // the form sits above the menu button
  await expect(months).toBeFocused()
  await page.keyboard.press('Enter')  // submits the form
  await expect(ask.getByRole('table', { name: /Retention by cohort/ })).toBeVisible({ timeout: 60_000 })
  await expect(ask.getByRole('link', { name: 'Download Excel' })).toBeVisible()
  await axe(page, 'cohort result')
})

test('price and volume bridge', async ({ page }) => {
  await upload(page, sample('india_sales.csv'))
  await toChat(page)
  const ask = page.getByRole('region', { name: 'Ask a question' })
  await openTool(page, 'Price and volume')
  const tools = page.getByRole('region', { name: 'Analysis tools' })
  for (const [name, v] of [['Base period from', '2026-01-01'], ['Base period to', '2026-04-01'], ['Current period from', '2026-04-01'], ['Current period to', '2026-07-01']]) {
    await tools.getByLabel(name).fill(v)
    if (name.endsWith('to')) await tools.getByRole('button', { name: 'Next' }).click()
  }
  await choose(tools, 'Item', 'category')
  await choose(tools, 'Quantity', 'qty')
  await tools.getByRole('combobox', { name: 'Revenue' }).click()
  await expect(page.getByRole('option', { name: 'net_sales' })).toBeVisible()
  await expect(page.getByRole('option', { name: 'unit_price_inr' })).toHaveCount(0)
  await page.keyboard.press('Escape')
  await tools.getByRole('button', { name: 'Run' }).click()
  await expect(ask.getByRole('table', { name: 'Bridge from base to current' })).toBeVisible({ timeout: 60_000 })
  await expect(ask.getByText('✓ volume + price + new + lost equals the total change')).toBeVisible()
  await axe(page, 'price and volume result')
})

test('combine two files with a renamed column', async ({ page }, info) => {
  const [head, ...rows] = readFileSync(sample('india_sales.csv'), 'utf8').trim().split('\n')
  const a = info.outputPath('sales_jan.csv'), b = info.outputPath('sales_feb.csv')
  writeFileSync(a, [head, ...rows.slice(0, 100)].join('\n'))
  writeFileSync(b, [head.replace('gross_amount_inr', 'gross_value_inr'), ...rows.slice(100, 180)].join('\n'))
  await upload(page, a)
  await upload(page, b)
  await page.getByRole('link', { name: 'Links', exact: true }).click()
  await page.getByRole('tab', { name: 'Combine files' }).click()
  const view = page.getByRole('region', { name: 'Combine files' })
  await view.getByRole('checkbox', { name: /sales_jan\.csv/ }).check()
  await view.getByRole('checkbox', { name: /sales_feb\.csv/ }).check()
  await view.getByRole('button', { name: 'Preview column mapping' }).click()
  const rename = view.getByRole('checkbox', { name: /Rename gross_value_inr → gross_amount_inr/ })
  await expect(rename).toBeVisible()
  await expect(view.getByRole('button', { name: 'Confirm every suggested rename first' })).toBeDisabled()
  await rename.check()
  await axe(page, 'combine preview')
  await view.getByRole('button', { name: 'Combine into a new dataset' }).click()
  await expect(page.getByRole('heading', { level: 2, name: /· 180 rows$/ })).toBeVisible({ timeout: 60_000 })
})

test('find and approve a relationship', async ({ page }) => {
  await upload(page, sample('india_sales.csv'))
  await upload(page, sample('customers.csv'))
  await page.getByRole('link', { name: 'Links', exact: true }).click()
  const view = page.getByRole('region', { name: 'Relationships between files' })
  await view.getByRole('button', { name: 'Find relationships' }).click()
  const item = view.getByRole('listitem').filter({ hasText: /india_sales\.csv.*customer_id.*customers\.csv/ }).first()
  await item.getByRole('button', { name: 'Check join' }).click()
  await expect(item.getByRole('table', { name: 'Totals before and after the join' })).toBeVisible()
  for (const box of await item.getByRole('checkbox').all()) await box.check()
  await axe(page, 'join preview')
  await item.getByRole('button', { name: 'Approve relationship' }).click()
  await expect(view.getByText('approved', { exact: true }).first()).toBeVisible()
  await expect(view.getByRole('img', { name: /\(approved\)/ })).toBeVisible()
})

test('pin an answer, refresh the dashboard, see what changed', async ({ page }) => {
  await upload(page, sample('india_sales.csv'))
  await toChat(page)
  const ask = page.getByRole('region', { name: 'Ask a question' })
  await ask.getByLabel('Ask about this file').fill('net sales by region')
  await ask.getByRole('button', { name: 'Ask', exact: true }).click()
  const plan = page.getByRole('region', { name: 'Plan to approve' })
  await plan.getByRole('button', { name: 'Run' }).click()
  await expect(ask.locator('.answer')).toBeVisible({ timeout: 60_000 })
  await ask.getByRole('button', { name: 'Pin to dashboard' }).click()
  await expect(ask.getByRole('button', { name: 'Pinned to dashboard' })).toBeVisible({ timeout: 60_000 })

  await page.getByRole('link', { name: 'Dashboard', exact: true }).click()
  await expect(page.getByRole('heading', { level: 3, name: /net sales by region/ })).toBeVisible()
  await page.getByRole('button', { name: 'Refresh' }).click()
  await expect(page.getByText(/no change since the run before/).first()).toBeVisible({ timeout: 60_000 })
  await expect(page.getByRole('group', { name: /net sales by region, share of the total/ }).first().getByRole('button')).toHaveCount(4)  // X3: the parts of the ring
  await page.getByRole('button', { name: 'Every value, before and now' }).first().click()  // X1: the full table folds under the ranked rows
  await expect(page.getByRole('table', { name: 'Changed since last run' }).first()).toBeVisible()
  await expect(page.locator('article.tile').getByRole('figure').first()).toBeVisible()  // the tile's chart, from the engine
  await axe(page, 'dashboard')
})

test('append new data: cleaning replays and an open dashboard refreshes by itself', async ({ page, context }, info) => {
  test.setTimeout(180_000)  // two pages, a run, an append and a refresh: near 90 s on this machine, so the last axe scan ran out
  const lines = readFileSync(sample('india_sales.csv'), 'utf-8').trimEnd().split('\n')
  const base = info.outputPath('d2_sales.csv')
  const more = info.outputPath('d2_more.csv')
  writeFileSync(base, lines.slice(0, 2001).join('\n') + '\n')  // header + 2,000 rows
  writeFileSync(more, [lines[0], ...lines.slice(1901, 2601)].join('\n') + '\n')  // 100 rows already there, 600 new
  await upload(page, base)
  await toChat(page)
  const ask = page.getByRole('region', { name: 'Ask a question' })
  await ask.getByLabel('Ask about this file').fill('net sales by region')
  await ask.getByRole('button', { name: 'Ask', exact: true }).click()
  await page.getByRole('region', { name: 'Plan to approve' }).getByRole('button', { name: 'Run' }).click()
  await ask.getByRole('button', { name: 'Pin to dashboard' }).click()
  await expect(ask.getByRole('button', { name: 'Pinned to dashboard' })).toBeVisible({ timeout: 60_000 })

  const board = await context.newPage()
  await board.goto('/')
  await board.getByRole('link', { name: 'Dashboard', exact: true }).click()
  await expect(board.getByRole('heading', { level: 3, name: /net sales by region/ }).last()).toBeVisible()

  await toFiles(page)
  await page.getByRole('button', { name: /^New data/ }).click()  // folded until you need it
  await page.getByRole('region', { name: 'Add new data' }).locator('input[type=file]').setInputFiles(more)
  await page.getByRole('radio', { name: /Append/ }).check()
  await page.getByRole('button', { name: 'Preview' }).click()
  await expect(page.getByText(/100 already here, 600 new/)).toBeVisible({ timeout: 60_000 })
  await axe(page, 'new data preview')
  await page.getByRole('button', { name: 'Append these rows' }).click()
  await expect(page.getByRole('heading', { level: 2, name: /^d2_sales\.csv · 2,600 rows$/ })).toBeVisible({ timeout: 60_000 })

  await expect(board.getByText(/values? changed since the run before/).last()).toBeVisible({ timeout: 30_000 })
  await axe(board, 'dashboard after new data')
})

test('watched folder: dropping this month\'s export updates the open dashboard without a click', async ({ page, context }, info) => {
  const lines = readFileSync(sample('india_sales.csv'), 'utf-8').trimEnd().split('\n')
  const base = info.outputPath('d3_sales.csv')
  const folder = info.outputPath('d3_exports')
  mkdirSync(folder, { recursive: true })
  writeFileSync(base, lines.slice(0, 2001).join('\n') + '\n')
  await upload(page, base)
  await toChat(page)
  const ask = page.getByRole('region', { name: 'Ask a question' })
  await ask.getByLabel('Ask about this file').fill('net sales by region')
  await ask.getByRole('button', { name: 'Ask', exact: true }).click()
  await page.getByRole('region', { name: 'Plan to approve' }).getByRole('button', { name: 'Run' }).click()
  await ask.getByRole('button', { name: 'Pin to dashboard' }).click()
  await expect(ask.getByRole('button', { name: 'Pinned to dashboard' })).toBeVisible({ timeout: 60_000 })

  await toFiles(page)
  await page.getByRole('button', { name: /^New data/ }).click()  // folded until you need it
  await page.getByLabel('Full path of a file or folder').fill(folder)
  await page.getByRole('radio', { name: /Add each new file/ }).check()
  await page.getByRole('button', { name: 'Start watching' }).click()
  await expect(page.getByText(/files already there are not/)).toBeVisible()
  await axe(page, 'watch')

  const board = await context.newPage()
  await board.goto('/')
  await board.getByRole('link', { name: 'Dashboard', exact: true }).click()
  await expect(board.getByRole('heading', { level: 3, name: /net sales by region/ }).last()).toBeVisible()

  const tile = board.getByRole('article').last()  // this test's tile, not one an earlier test refreshed
  await expect(tile.getByText(/values? changed since the run before/)).toHaveCount(0)
  writeFileSync(`${folder}/december.csv`, [lines[0], ...lines.slice(1901, 2601)].join('\n') + '\n')  // 100 rows already there, 600 new
  await expect(tile.getByText(/values? changed since the run before/)).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole('heading', { level: 2, name: /^d3_sales\.csv · 2,600 rows$/ })).toBeVisible({ timeout: 30_000 })
})

test('reduced motion: no animation runs and the numbers are final', async ({ browser }) => {
  const page = await browser.newPage({ reducedMotion: 'reduce' })
  await page.goto('/')
  await upload(page, sample('india_sales.csv'))
  await expect(page.getByRole('heading', { level: 1, name: 'Ciara' })).toHaveText('Ciara')
  expect(await page.evaluate('document.getAnimations().length')).toBe(0)
  await page.close()
})

test('a chat in plain words: a pie, a follow-up, a question back to press; kept after a reload and deleted for good', async ({ page }) => {
  await upload(page, sample('india_sales.csv'))
  await toChat(page)
  const ask = page.getByRole('region', { name: 'Ask a question' })
  await ask.getByRole('switch', { name: /Ask me first/ }).click()
  const say = async (q: string) => { await ask.getByLabel('Ask about this file').fill(q); await ask.getByRole('button', { name: 'Ask', exact: true }).click() }
  await say('sales by region as a pie')
  await expect(ask.getByRole('group', { name: /share of the total$/ })).toBeVisible({ timeout: 60_000 })
  await expect(ask.getByRole('button', { name: 'Pin to dashboard' })).toBeVisible()
  await axe(page, 'pie answer')
  await say('now by channel')
  await expect(ask.locator('.answer')).toHaveCount(2, { timeout: 60_000 })
  await say('net sales by region last year')
  const back = ask.getByRole('group', { name: 'Try one of these' })
  await expect(back.getByRole('button')).toHaveCount(2)
  await expect(ask.getByRole('alert')).toHaveCount(0)
  await axe(page, 'question back')
  await back.getByRole('button').first().click()
  await expect(ask.locator('.answer')).toHaveCount(3, { timeout: 60_000 })
  await say('analyse this file')
  await expect(ask.getByRole('heading', { name: 'About this file' })).toBeVisible({ timeout: 60_000 })
  for (const name of ['How it changes over time', 'How the whole is split']) await expect(ask.getByRole('heading', { name })).toBeVisible()
  await axe(page, 'full analysis')

  await page.waitForLoadState('networkidle')
  await page.reload()
  await page.getByRole('link', { name: 'Files', exact: true }).click()
  await page.getByRole('list', { name: 'Your files' }).getByRole('button', { name: /india_sales/ }).first().click()
  await expect(ask.getByText('now by channel')).toBeVisible()
  await ask.getByRole('button', { name: 'Delete chat' }).click()
  await ask.getByRole('button', { name: 'Delete for good' }).click()
  await expect(ask.getByText('now by channel')).toBeHidden()
  await page.waitForLoadState('networkidle')
  await page.reload()
  await page.getByRole('link', { name: 'Files', exact: true }).click()
  await page.getByRole('list', { name: 'Your files' }).getByRole('button', { name: /india_sales/ }).first().click()
  await expect(ask.getByLabel('Ask about this file')).toBeVisible()
  await expect(ask.getByText('now by channel')).toHaveCount(0)
})
