import { expect, test, type Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'

// U3 loading-state shots: holds chosen API calls open so the orb can be captured. Runs only with SCREENS=<folder>.
const dir = process.env.SCREENS
const theme = process.env.SCREENS_THEME ?? 'light'
test.skip(!dir, 'set SCREENS=<folder> to take screenshots')
test.use({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, colorScheme: theme as 'light' | 'dark' })

const shot = (page: Page, name: string) => page.screenshot({ path: `${dir}/${theme}-${name}.png` })
const hold = (page: Page, url: string) => page.route(url, () => new Promise(() => {}))  // never answers

test('orbs while busy', async ({ page }) => {
  await hold(page, '**/api/health')
  await page.goto('/')
  await expect(page.getByRole('status').filter({ hasText: 'Starting up' })).toBeVisible()
  await shot(page, 'busy-startup')

  await page.locator('aside[aria-label=Files] input[type=file]').first().setInputFiles(fileURLToPath(new URL('../../data/sample/india_sales.csv', import.meta.url)))
  await expect(page.getByRole('heading', { level: 2, name: /^india_sales\.csv · / })).toBeVisible({ timeout: 60_000 })
  await hold(page, '**/api/analyses/plan')
  const ask = page.getByRole('region', { name: 'Ask a question' })
  await ask.getByLabel('Ask about this file').fill('net sales by region')
  await ask.getByRole('button', { name: 'Ask', exact: true }).click()
  const planning = ask.getByRole('status').filter({ hasText: 'Planning the steps' })
  await expect(planning).toBeVisible()
  await planning.scrollIntoViewIfNeeded()
  await shot(page, 'busy-planning')
})
