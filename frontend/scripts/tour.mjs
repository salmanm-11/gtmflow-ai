// Opens every page, saves a screenshot and reports console errors, failed requests and horizontal overflow.
// Usage: node scripts/tour.mjs <output folder> [light|dark] [width]
import { chromium } from '@playwright/test'
const [out = 'shots', theme = 'light', width = '1440'] = process.argv.slice(2)
const BASE = process.env.E2E_URL ?? 'http://localhost:5173'
const browser = await chromium.launch({ channel: process.env.E2E_CHANNEL || undefined })
const context = await browser.newContext({ viewport: { width: Number(width), height: Number(width) < 700 ? 800 : 900 }, colorScheme: theme })
const page = await context.newPage()
const problems = []
let where = 'login'
page.on('console', (m) => ['error', 'warning'].includes(m.type()) && !m.text().includes('401') && problems.push(`${where}: ${m.text().slice(0, 300)}`))
page.on('pageerror', (e) => problems.push(`${where}: ${e.message}`))
page.on('response', (r) => r.status() >= 400 && r.status() !== 401 && problems.push(`${where}: ${r.status()} ${r.url()}`))
await page.goto(`${BASE}/login`)
await page.screenshot({ path: `${out}/login-${theme}-${width}.png` })
await page.getByRole('button', { name: 'Explore the demo workspace' }).click()
await page.getByRole('heading', { name: 'Dashboard' }).waitFor()
const api = (path) => page.evaluate((p) => fetch(`/api/v1${p}`).then((r) => r.json()), path)
const lead = (await api('/leads?sort=score&page_size=1')).items[0].id
const account = (await api('/accounts?page_size=1')).items[0].id
const pages = { dashboard: '/', leads: '/leads', lead: `/leads/${lead}`, 'lead-research': `/leads/${lead}?tab=research`, 'lead-score': `/leads/${lead}?tab=score`, accounts: '/accounts', account: `/accounts/${account}`, contacts: '/contacts',
  research: '/research', reports: '/research?tab=reports', agent: '/research?tab=agent', scoring: '/scoring', 'scoring-model': '/scoring?tab=model', routing: '/scoring?tab=routing', pipeline: '/pipeline', outreach: '/outreach', pipelines: '/pipelines',
  automations: '/automations', 'automation-new': '/automations?new=1', executions: '/automations?tab=history', crm: '/crm', analytics: '/analytics?range=90', monitoring: '/monitoring', settings: '/settings', team: '/settings?tab=team', integrations: '/settings?tab=integrations' }
for (const [name, path] of Object.entries(pages)) {
  where = name
  await page.goto(BASE + path)
  await page.waitForLoadState('networkidle').catch(() => {})
  await page.waitForTimeout(250)
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  if (extra > 0) problems.push(`${name}: page is ${extra}px too wide`)
  await page.screenshot({ path: `${out}/${name}-${theme}-${width}.png`, fullPage: true })
}
await browser.close()
console.log(problems.length ? [...new Set(problems)].join('\n') : 'No problems found')
