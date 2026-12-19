import { expect, test, type Page } from '@playwright/test'
import { readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

// UI baseline / after screenshots (task_plan U0, U9). Runs only with SCREENS=<folder>, e.g.
// $env:SCREENS='../docs/ui/before'; npx playwright test screens --trace off
const dir = process.env.SCREENS
const theme = process.env.SCREENS_THEME ?? 'light'
test.skip(!dir, 'set SCREENS=<folder> to take screenshots')
// Reduced motion: shots show settled frames, not a Count Up or fade midway
test.use({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, colorScheme: theme as 'light' | 'dark', reducedMotion: 'reduce' })

const sample = (name: string) => fileURLToPath(new URL(`../../data/sample/${name}`, import.meta.url))
const shot = (page: Page, name: string) => page.screenshot({ path: `${dir}/${theme}-${name}.png`, fullPage: true })
const nav = (page: Page, name: string) => page.getByRole('link', { name, exact: true }).click()

// W2: analysis tools sit in one "Run a tool" menu under the composer
async function openTool(page: Page, name: string) {
  await page.getByRole('region', { name: 'Ask a question' }).getByRole('button', { name: 'Run a tool' }).click()
  await page.getByRole('menuitem', { name }).click()
}
async function upload(page: Page, name: string, path = sample(name)) {
  await page.getByRole('link', { name: 'Files', exact: true }).click()
  await page.getByRole('region', { name: 'Files' }).locator('input[type=file]').first().setInputFiles(path)
  const keep = page.getByRole('button', { name: /^(Keep both|Add as new)$/ })  // an earlier test may have added the same file
  await expect(keep.or(page.getByRole('button', { name: 'Ask about this file' })).first()).toBeVisible({ timeout: 60_000 })
  if (await keep.isVisible()) await keep.click()
  await expect(page.getByRole('heading', { level: 2, name: new RegExp(`^${name.replace('.', '\\.')} · [\\d,]+ rows$`) })).toBeVisible({ timeout: 60_000 })
}

test('every screen', async ({ page }, info) => {
  test.setTimeout(240_000)
  const lines = readFileSync(sample('india_sales.csv'), 'utf-8').trimEnd().split('\n')
  const base = info.outputPath('sales.csv'), more = info.outputPath('sales_more.csv')
  writeFileSync(base, lines.slice(0, 2001).join('\n') + '\n')  // header + 2,000 rows
  writeFileSync(more, [lines[0], ...lines.slice(1901, 2601)].join('\n') + '\n')  // 100 already there, 600 new
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Start with one sales file' })).toBeVisible()  // first run: no files yet
  await shot(page, '01-shell-empty')

  await nav(page, 'Files')
  await page.getByRole('button', { name: 'Connect a database' }).click()
  await shot(page, '02-dbimport')
  await page.keyboard.press('Escape')  // the form is a side sheet now

  await upload(page, 'customers.csv')
  await upload(page, 'messy_sales.csv')
  await shot(page, '03-datacard')
  await page.getByRole('list', { name: 'Data warnings' }).getByRole('button').first().click()
  await expect(page.getByRole('region', { name: 'Preview change' })).toBeVisible()
  await shot(page, '04-cleaning-preview')
  const preview = page.getByRole('region', { name: 'Preview change' })
  for (const box of await preview.getByRole('checkbox').all()) await box.check()
  await preview.getByRole('button', { name: 'Apply' }).click()
  await expect(page.getByRole('heading', { name: 'Cleaning steps' })).toBeVisible()
  await shot(page, '05-cleaning-steps')

  await upload(page, 'sales.csv', base)
  await nav(page, 'Chat')
  const ask = page.getByRole('region', { name: 'Ask a question' })
  await ask.getByLabel('Ask about this file').fill('net sales by region')
  await ask.getByRole('button', { name: 'Ask', exact: true }).click()
  const plan = page.getByRole('region', { name: 'Plan to approve' })
  await expect(plan).toBeVisible()
  await shot(page, '06-ask-plan')
  await plan.getByRole('button', { name: 'Run' }).click()
  await expect(ask.locator('.answer')).toBeVisible({ timeout: 60_000 })
  await shot(page, '07-results-runprogress')
  await ask.getByRole('figure').first().scrollIntoViewIfNeeded()
  await page.waitForTimeout(500)  // Plotly draws after the scroll
  await shot(page, '07b-chart')
  await ask.getByRole('button', { name: 'Pin to dashboard' }).click()
  await expect(ask.getByRole('button', { name: 'Pinned to dashboard' })).toBeVisible({ timeout: 60_000 })

  await openTool(page, 'Compare groups')
  const tools = page.getByRole('region', { name: 'Analysis tools' })
  await tools.scrollIntoViewIfNeeded()
  await shot(page, '08a-tools-form')
  await tools.getByRole('button', { name: 'Next' }).click()
  await tools.getByRole('combobox', { name: 'Group by' }).click()
  await page.getByRole('option', { name: 'channel', exact: true }).click()
  await tools.getByRole('button', { name: 'Run' }).click()
  await expect(ask.getByText('How this was tested')).toBeVisible({ timeout: 60_000 })
  await ask.getByText('How this was tested').scrollIntoViewIfNeeded()
  await shot(page, '08-tools-compare')

  await nav(page, 'Files')
  await page.getByRole('button', { name: /^New data/ }).click()  // folded until you need it
  await page.getByRole('region', { name: 'Add new data' }).locator('input[type=file]').setInputFiles(more)
  await page.getByRole('radio', { name: /Append/ }).check()
  await page.getByRole('button', { name: 'Preview' }).click()
  await expect(page.getByText(/already here, \d/)).toBeVisible({ timeout: 60_000 })
  await shot(page, '09-newdata-preview')

  await nav(page, 'Dashboard')
  await expect(page.getByRole('heading', { level: 3, name: /net sales by region/ })).toBeVisible()
  await shot(page, '10-dashboard')

  await nav(page, 'Links')
  const rel = page.getByRole('region', { name: 'Relationships between files' })
  await rel.getByRole('button', { name: 'Find relationships' }).click()
  await expect(rel.getByRole('listitem').first()).toBeVisible({ timeout: 60_000 })
  await shot(page, '11-relationships')

  await page.getByRole('tab', { name: 'Combine files' }).click()
  await expect(page.getByRole('region', { name: 'Combine files' })).toBeVisible()
  await shot(page, '12-union')

  await nav(page, 'Settings')
  await expect(page.getByRole('heading', { name: 'Storage clean-up' })).toBeVisible()
  await shot(page, '13-settings')
})
