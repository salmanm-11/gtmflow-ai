import { expect, test, type Page } from '@playwright/test'

/** Every test registers its own workspace, so tests can run in parallel and never touch the demo data. */
async function register(page: Page, landing = 'Dashboard') {
  const id = `${Date.now()}${Math.floor(Math.random() * 1e6)}`
  const user = { email: `e2e-${id}@example.com`, password: `e2e-pass-${id}` }
  if (!page.url().includes('/login')) await page.goto('/login')
  await page.getByRole('button', { name: 'Create a workspace' }).click()
  await page.getByLabel('Full name').fill('Test Person')
  await page.getByLabel('Workspace name').fill(`E2E ${id}`)
  await page.getByLabel('Email').fill(user.email)
  await page.getByLabel('Password').fill(user.password)
  await page.getByRole('button', { name: 'Create workspace' }).click()
  await expect(page.getByRole('heading', { name: landing, exact: true })).toBeVisible()
  return user
}

async function addLead(page: Page, first = 'Asha', email = 'asha@lumenworks.example.com') {
  await page.goto('/leads?new=1')
  const form = page.getByRole('dialog')
  await form.getByLabel('First name').fill(first)
  await form.getByLabel('Last name').fill('Rao')
  await form.getByLabel('Business email').fill(email)
  await form.getByLabel('Company *').fill('Lumen Works')
  await form.getByLabel('Job title').fill('VP Sales')
  await form.getByLabel('Industry').fill('SaaS')
  await form.getByLabel('Company size').selectOption('201-500')
  await form.getByRole('button', { name: 'Add lead' }).click()
}

const pickLead = async (page: Page, scope = page.locator('main')) => {
  await scope.getByRole('combobox', { name: 'Lead' }).fill('Asha')
  await page.getByRole('option', { name: /Asha Rao/ }).click()
}

test('protects pages, then signs out and back in', async ({ page }) => {
  await page.goto('/leads')
  await expect(page).toHaveURL(/login/)
  const user = await register(page, 'Leads') // returns to the page that was asked for
  await page.getByRole('button', { name: 'Your account' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await page.getByLabel('Email').fill(user.email)
  await page.getByLabel('Password').fill('wrong-password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText('Email or password is incorrect')).toBeVisible()
  await page.getByLabel('Password').fill(user.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
})

test('creates, edits and deletes a lead, and refuses a duplicate', async ({ page }) => {
  await register(page)
  await addLead(page)
  await expect(page.getByRole('heading', { name: /Asha Rao/ })).toBeVisible()
  const url = page.url()
  await page.getByRole('button', { name: 'Edit' }).click()
  await page.getByRole('dialog').getByLabel('Status').selectOption('qualified')
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByText('Qualified', { exact: true })).toBeVisible()
  await page.getByRole('tab', { name: 'Score Breakdown' }).click()
  await expect(page.getByText('SaaS is a target industry')).toBeVisible()

  await addLead(page)
  await expect(page.getByText(/already exists/)).toBeVisible()

  await page.goto(url)
  await page.getByRole('button', { name: 'Delete lead' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Delete' }).click()
  await expect(page.getByText('No leads yet')).toBeVisible()
})

test('imports a CSV, reports bad rows and does not duplicate on a second import', async ({ page }) => {
  await register(page)
  const csv = (extra = '') => ({ name: 'leads.csv', mimeType: 'text/csv', buffer: Buffer.from(`first_name,last_name,email,company_name\nMei,Lin,mei@harbor.example.com,Harbor Labs\nMei,Lin,MEI@harbor.example.com ,Harbor Labs\nBad,Row,not-an-email,Harbor Labs\n${extra}`) })
  const importFile = async (extra?: string) => {
    await page.goto('/leads?import=1')
    await page.getByLabel('Lead file').setInputFiles(csv(extra))
    await page.getByRole('button', { name: 'Import file' }).click()
    await expect(page.getByText('Import finished')).toBeVisible()
  }
  await importFile()
  await expect(page.getByText('Row 3')).toBeVisible()
  await page.getByRole('button', { name: 'Done' }).click()
  await expect(page.getByText('1 to 1 of 1')).toBeVisible()
  await importFile('Omar,Aziz,omar@harbor.example.com,Harbor Labs\n')
  await page.getByRole('button', { name: 'Done' }).click()
  await expect(page.getByText('1 to 2 of 2')).toBeVisible()
})

test('runs the research agent and updates the CRM only after approval', async ({ page }) => {
  await register(page)
  await addLead(page)
  await page.getByRole('button', { name: 'Run agent' }).click()
  await expect(page.getByText('Waiting approval').first()).toBeVisible({ timeout: 25_000 })
  await expect(page.getByRole('listitem').filter({ hasText: /^CRM update/ })).toContainText('Pending')
  await page.getByRole('button', { name: 'Approve and update CRM' }).click()
  await expect(page.getByText('Lead created in the demo CRM.')).toBeVisible()
  await page.getByRole('link', { name: 'Review research' }).click()
  await expect(page.getByRole('heading', { name: 'AI hypotheses' })).toBeVisible()
  await expect(page.locator('main').getByText('Simulated AI').first()).toBeVisible()
})

test('generates, edits and approves an outreach draft', async ({ page }) => {
  await register(page)
  await addLead(page)
  await expect(page.getByRole('heading', { name: /Asha Rao/ })).toBeVisible()
  await page.goto('/outreach')
  await page.getByRole('button', { name: 'Generate outreach' }).first().click()
  await pickLead(page, page.getByRole('dialog'))
  await page.getByLabel('Versions').selectOption('1')
  await page.getByRole('button', { name: 'Generate drafts' }).click()
  await page.getByRole('button', { name: 'Edit' }).click()
  await page.getByLabel('Subject').fill('A new subject line')
  await page.getByRole('button', { name: 'Save draft' }).click()
  await expect(page.getByText('A new subject line')).toBeVisible()
  await page.getByRole('button', { name: 'Approve' }).click()
  await expect(page.locator('span').getByText('Approved', { exact: true })).toBeVisible()
})

test('builds, tests and runs an automation', async ({ page }) => {
  await register(page)
  await addLead(page)
  await expect(page.getByRole('heading', { name: /Asha Rao/ })).toBeVisible()
  await page.goto('/automations?new=1')
  await page.getByLabel('Name').fill('Tag strong leads')
  await page.getByRole('button', { name: 'Add condition' }).click()
  await page.getByLabel('Condition value').fill('99')
  await page.getByLabel('Action 1').selectOption('update_status')
  await page.getByLabel('Status', { exact: true }).selectOption('nurture')
  await page.getByRole('button', { name: 'Save automation' }).click()
  const card = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Tag strong leads' }) })
  await card.getByRole('button', { name: 'Test' }).click()
  await pickLead(page, page.getByRole('dialog'))
  await page.getByRole('button', { name: 'Run test' }).click()
  await expect(page.getByText('nothing would run')).toBeVisible()
  await page.keyboard.press('Escape')
  await card.getByRole('button', { name: 'Run' }).click()
  await pickLead(page, page.getByRole('dialog'))
  await page.getByRole('button', { name: 'Run now' }).click()
  await expect(page.getByText('Status is now nurture')).toBeVisible()
})

test('moves a deal by dragging and keeps the change', async ({ page }) => {
  await register(page)
  await addLead(page)
  await expect(page.getByRole('heading', { name: /Asha Rao/ })).toBeVisible()
  await page.goto('/pipeline')
  await page.getByRole('button', { name: 'Add opportunity' }).click()
  await page.getByRole('combobox', { name: 'Account' }).fill('Lumen')
  await page.getByRole('option', { name: /Lumen Works/ }).click()
  await page.getByLabel('Opportunity name').fill('Annual plan')
  await page.getByLabel('Deal value').fill('12000')
  await page.getByRole('button', { name: 'Save opportunity' }).click()
  await expect(page.getByRole('dialog')).toBeHidden()
  const handle = page.getByRole('button', { name: 'Move Annual plan' })
  const from = (await handle.boundingBox())!
  const to = (await page.getByRole('region', { name: 'Qualified' }).boundingBox())!
  await page.mouse.move(from.x + 5, from.y + 5)
  await page.mouse.down()
  await page.mouse.move(to.x + 200, to.y + 90, { steps: 12 })
  await page.mouse.up()
  await expect(page.getByText('Moved to Qualified')).toBeVisible()
  await page.reload()
  await expect(page.getByRole('region', { name: 'Qualified' }).getByText('Annual plan')).toBeVisible()
  await expect(page.getByText('$3,000').or(page.getByText('$3K'))).toBeVisible()
})

test('synchronizes the demo CRM and shows live monitoring data', async ({ page }) => {
  await register(page)
  await page.goto('/crm')
  await expect(page.getByText('HubSpot is never contacted')).toBeVisible()
  await page.getByRole('button', { name: 'Sync now' }).click()
  await expect(page.getByText(/Last run from this page: \d+ created/)).toBeVisible({ timeout: 20_000 })
  await page.goto('/monitoring')
  await expect(page.getByText('Overall:')).toContainText('Healthy')
})

test('hides manager controls from a business development representative', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Email').fill('morgan@northwind.example.com')
  await page.getByLabel('Password').fill('GtmFlow-demo-2026')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
  const role = await page.evaluate(() => fetch('/api/v1/auth/me').then((r) => r.json()).then((d) => d.role))
  test.skip(role !== 'bdr', 'The seeded user has another role')
  await page.goto('/automations')
  await expect(page.getByRole('heading', { name: 'Hot lead fast track' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'New automation' })).toHaveCount(0)
  await page.goto('/settings?tab=team')
  await expect(page.getByRole('tab', { name: 'Team' })).toHaveCount(0)
})

test('remembers dark mode and supports keyboard search', async ({ page }) => {
  await register(page)
  await page.getByRole('button', { name: 'Use dark mode' }).click()
  await page.reload()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await addLead(page)
  await expect(page.getByRole('heading', { name: /Asha Rao/ })).toBeVisible()
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
  await page.keyboard.press('Control+k')
  await page.keyboard.type('Asha')
  await expect(page.getByRole('option', { name: /Asha Rao/ })).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/leads\//)
})
