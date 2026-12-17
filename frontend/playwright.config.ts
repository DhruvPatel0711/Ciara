import { defineConfig } from '@playwright/test'
import { readdirSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

// Fresh storage per run, on its own ports, planner off: the e2e run never touches your data or a cloud model.
// Set in the main process so workers inherit the same folder.
process.env.CIARA_E2E_DIR ??= join(tmpdir(), `ciara-e2e-${Date.now()}`)
const dir = process.env.CIARA_E2E_DIR.replaceAll('\\', '/')
// Earlier runs' storage goes now: a run cannot delete its own while its backend holds the files open.
// The fixed ports rule out two runs at once, so every other ciara-e2e-* folder is stale (a BIG run leaves ~1.6 GB).
for (const name of readdirSync(tmpdir())) {
  const old = join(tmpdir(), name)
  if (name.startsWith('ciara-e2e-') && old !== process.env.CIARA_E2E_DIR) {
    try { rmSync(old, { recursive: true, force: true }) } catch { /* still locked: the next run tries again */ }
  }
}

export default defineConfig({
  testDir: 'e2e',
  timeout: 90_000,
  workers: 1,  // one backend and one SQLite file: tests share state
  reporter: [['list']],
  use: { baseURL: 'http://127.0.0.1:5181', channel: 'msedge', trace: 'retain-on-failure' },
  webServer: [
    {
      command: 'uv run uvicorn ciara.main:app --host 127.0.0.1 --port 8011',
      cwd: '../backend',
      url: 'http://127.0.0.1:8011/api/health',
      env: { STORAGE_DIR: dir, THROWAWAY_DB: 'e2e', PLANNER_ENABLED: 'false', WATCH_INTERVAL_S: '1' },
      timeout: 120_000,
    },
    {
      command: 'npx vite --port 5181 --bypass-lock',
      url: 'http://127.0.0.1:5181',
      env: { CIARA_API: 'http://127.0.0.1:8011' },
      timeout: 60_000,
    },
  ],
})
