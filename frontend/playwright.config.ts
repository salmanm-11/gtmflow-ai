import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e', timeout: 45_000, expect: { timeout: 10_000 }, fullyParallel: true, workers: 4, retries: 0, reporter: [['list']],
  use: { baseURL: process.env.E2E_URL ?? 'http://localhost:5173', trace: 'retain-on-failure', viewport: { width: 1440, height: 900 }, colorScheme: 'light', channel: process.env.E2E_CHANNEL || undefined },
})
