/**
 * End-to-end check of the real frontend against the real backend.
 *
 * Needs: the API running with EMAIL_BACKEND=console and SMS_BACKEND=console (development),
 * its log written to E2E_API_LOG, sample data (`python -m app.cli seed-demo`), an admin account,
 * and the frontend served on E2E_BASE_URL (default http://127.0.0.1:3000).
 *
 *   E2E_API_LOG=../backend/api.log E2E_ADMIN_EMAIL=admin@pakfind.pk E2E_ADMIN_PASSWORD=... npm run e2e
 *
 * Verification codes are read from the API's development log, exactly as a developer would.
 * Requires the `playwright` package and its Chromium (`npm i -D playwright && npx playwright install chromium`).
 */
import { createRequire } from 'node:module'
import { mkdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const require = createRequire(import.meta.url)
let playwright
try {
  playwright = require('playwright')
} catch {
  console.error('Install Playwright first: npm i -D playwright && npx playwright install chromium')
  process.exit(2)
}

const BASE = process.env.E2E_BASE_URL ?? 'http://127.0.0.1:3000'
const LOG = process.env.E2E_API_LOG
const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD
const OUT = fileURLToPath(new URL('./output/', import.meta.url))
mkdirSync(OUT, { recursive: true })
if (!LOG || !ADMIN_EMAIL || !ADMIN_PASSWORD) {
  console.error('Set E2E_API_LOG, E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD.')
  process.exit(2)
}

const results = []
const consoleErrors = []
let step = 0

function check(name, condition, detail = '') {
  results.push({ name, ok: Boolean(condition), detail })
  console.log(`${condition ? 'PASS' : 'FAIL'}  ${name}${detail && !condition ? ` — ${detail}` : ''}`)
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

/** Latest 6-digit code in the API log written after `since` bytes, matching `pattern`. */
async function codeFromLog(since, pattern) {
  for (let i = 0; i < 40; i++) {
    const text = readFileSync(LOG, 'utf8').slice(since)
    const matches = [...text.matchAll(pattern)]
    if (matches.length) return matches[matches.length - 1][1]
    await sleep(250)
  }
  throw new Error(`No code found in ${LOG} for ${pattern}`)
}
const logSize = () => readFileSync(LOG, 'utf8').length
const esc = (s) => s.replace(/[.+]/g, '\\$&')
/** The console e-mail backend logs "to=… subject=…" followed by the body; the code is on its own line. */
const mailCode = (to, subject) => new RegExp(`to=${esc(to)} subject=${subject}\\r?\\n[\\s\\S]*?^\\s+(\\d{6})\\s*$`, 'gm')

async function shot(page, name) {
  step += 1
  // Let the page-enter animation settle and reveal everything below the fold.
  await page.evaluate(async () => {
    for (let y = 0; y < document.body.scrollHeight; y += 600) {
      window.scrollTo(0, y)
      await new Promise((r) => setTimeout(r, 140))
    }
    window.scrollTo(0, 0)
  })
  await sleep(700)
  await page.screenshot({ path: join(OUT, `${String(step).padStart(2, '0')}-${name}.png`), fullPage: true })
}

function watch(page, label) {
  page.on('console', (m) => {
    // Rejected requests that the test provokes on purpose (wrong code, wrong password,
    // anonymous session check, "no store yet" 404 from /sellers/me before seller set-up, the duplicate-registration 409) are
    // logged by the browser as resource errors; the UI
    // handles them. Anything else is a real error.
    // Demo photos come from images.unsplash.com; where that host is blocked (CI, sandbox) the
    // image falls back to category art, so a failed image request is not an app error.
    if (m.type() === 'error' && !/Failed to load resource: the server responded with a status of (400|401|403|404|409|429)/.test(m.text()) && !/ERR_TUNNEL_CONNECTION_FAILED|ERR_NAME_NOT_RESOLVED|ERR_CONNECTION_REFUSED|ERR_INTERNET_DISCONNECTED/.test(m.text())) {
      consoleErrors.push(`${label}: ${m.text()}`)
    }
  })
  page.on('pageerror', (e) => consoleErrors.push(`${label}: ${e}`))
}

const browser = await playwright.chromium.launch()
const stamp = Date.now().toString(36)
const userEmail = `e2e-${stamp}@example.pk`
const userPassword = 'Journey123'
const newPassword = 'Journey456'
const phoneLocal = `0300${String(Date.now()).slice(-7)}`
const phoneE164 = `+92${phoneLocal.slice(1)}`

try {
  // ---------------- Landing and discovery (desktop) ----------------
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } })
  const page = await ctx.newPage()
  watch(page, 'desktop')
  await page.goto(BASE + '/', { waitUntil: 'load' })
  await page.getByRole('heading', { level: 1 }).waitFor()
  check('Landing: botanical hero headline', (await page.getByRole('heading', { level: 1 }).innerText()).replace(/\s+/g, ' ').trim() === 'Find more of what you love.')
  await page.locator('.pf-category').first().waitFor()
  check('Landing: four category shortcuts', (await page.locator('.pf-category').count()) === 4)
  await page.locator('.pf-product-grid .product-card').first().waitFor()
  check('Landing: recently listed products from the API', (await page.locator('.pf-product-grid .product-card').count()) > 0)
  await page.locator('.product-card:not(.product-card--skeleton) .product-card__stock').first().waitFor()
  check('Product cards: seller and stock shown on every card', await page.evaluate(() => {
    const cards = [...document.querySelectorAll('.product-card:not(.product-card--skeleton)')]
    return cards.length > 0 && cards.every((c) => c.querySelector('.product-card__seller-name') && c.querySelector('.product-card__stock'))
  }))
  check('Product cards: demo inventory carries a Demo label', (await page.locator('.pf-product-grid .product-card .badge', { hasText: 'Demo' }).count()) > 0)
  await shot(page, 'landing')

  check('Landing: sections in order (hero, categories, featured products)', await page.evaluate(() => {
    const ids = ['pf-hero-title', 'pf-categories-title', 'pf-featured-title']
    const ys = ids.map((id) => document.getElementById(id)?.getBoundingClientRect().top ?? NaN)
    return ys.every((y, i) => !Number.isNaN(y) && (i === 0 || y > ys[i - 1]))
  }))
  check('Light theme: page background is warm ivory, not pure white', await page.evaluate(() => getComputedStyle(document.body).backgroundColor !== 'rgb(255, 255, 255)'))
  await page.getByRole('link', { name: /Get to know PakFind/ }).click()
  await page.waitForURL(BASE + '/discover-pakfind')
  await page.getByRole('heading', { level: 1, name: 'What PakFind is, and who sells here' }).waitFor()
  await page.getByTestId('store-directory').locator('a').first().waitFor()
  check('Discover PakFind: opens from the homepage with the verified store list', (await page.getByTestId('store-directory').locator('a').count()) > 0)
  const storeTexts = await page.getByTestId('store-directory').locator('a').allInnerTexts()
  check('Discover PakFind: demo stores are named as demo', storeTexts.some((t) => /\((demo|sample data)\)/.test(t)) && storeTexts.every((t) => t.trim().length > 0))
  await shot(page, 'discover-pakfind')
  await page.getByTestId('store-directory').locator('a').first().click()
  await page.waitForURL(/\/stores\//)
  await page.locator('.product-card, .state').first().waitFor()
  check('Discover PakFind: a store opens its storefront', true)
  await page.goto(BASE + '/', { waitUntil: 'load' })
  await page.locator('.pf-product-grid .product-card').first().waitFor()
  check('Footer: separate seller entry point', await page.locator('footer a[href="/sell"]').isVisible())

  // Separate information pages, reached from the header navigation
  for (const [link, path, heading] of [
    ['Categories', '/categories', 'All categories'],
    ['About', '/about', 'Thousands of good local shops'],
    ['Contact', '/contact', 'Contact and support'],
    ['Shop', '/products', null],
    ['Home', '/', 'Find more of what you love.'],
  ]) {
    await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: link, exact: true }).click()
    await page.waitForURL(BASE + path)
    if (heading) await page.getByRole('heading', { level: 1, name: heading }).waitFor()
    check(`Navigation: ${link} opens ${path}`, true)
  }
  await page.goto(BASE + '/faq', { waitUntil: 'load' })
  await page.locator('#faq-q').fill('delivery code')
  check('FAQ: question search filters the list', (await page.locator('.faq__item').count()) >= 1 && (await page.locator('.faq__item').count()) < 6)
  await page.locator('.faq__item summary').first().click()
  check('FAQ: answer opens', await page.locator('.faq__item[open] p').first().isVisible())
  await shot(page, 'faq')

  // Theme: device preference (light here), toggle, persistence after reload
  await page.goto(BASE + '/', { waitUntil: 'load' })
  check('Theme: light by default for a light-mode device', (await page.evaluate(() => document.documentElement.dataset.theme)) === 'light')
  await page.getByTestId('theme-toggle').first().click()
  check('Theme: toggle switches to dark', (await page.evaluate(() => document.documentElement.dataset.theme)) === 'dark')
  await page.reload({ waitUntil: 'load' })
  check('Theme: choice persists after reload', (await page.evaluate(() => document.documentElement.dataset.theme)) === 'dark')
  await shot(page, 'landing-dark')
  await page.getByTestId('theme-toggle').first().click()
  check('Theme: toggle back to light', (await page.evaluate(() => document.documentElement.dataset.theme)) === 'light')

  await page.locator('#pf-home-search').fill('rice')
  await page.getByRole('button', { name: 'Search PakFind' }).click()
  await page.waitForURL(/\/products\?query=rice/)
  await page.getByTestId('offer-row').first().waitFor()
  await page.getByRole('heading', { name: '1 product' }).waitFor()
  const firstTitle = await page.locator('.price-compare__name a').first().innerText()
  check('Search: "rice" finds the basmati sample', firstTitle.includes('Basmati'), firstTitle)
  await shot(page, 'search-results')

  // Price comparison through search (no Compare button): the same kind of product from several shops.
  await page.goto(BASE + '/products?query=red%20kurta', { waitUntil: 'load' })
  await page.getByTestId('offer-row').first().waitFor()
  const offers = await page.getByTestId('offer-row').evaluateAll((rows) => rows.map((r) => ({
    shop: r.querySelector('.price-compare__shop a')?.textContent ?? '',
    price: Number((r.querySelector('.price-compare__price strong')?.textContent ?? '').replace(/[^0-9]/g, '')),
    delivery: r.querySelector('.price-compare__delivery')?.textContent ?? '',
  })))
  check('Compare prices: "red kurta" shows offers from two or more shops', new Set(offers.map((o) => o.shop)).size >= 2, JSON.stringify(offers))
  check('Compare prices: cheapest first', offers.every((o, i) => i === 0 || offers[i - 1].price <= o.price))
  check('Compare prices: each offer shows the seller’s own delivery', offers.every((o) => /Delivers in|Pickup|No delivery areas/.test(o.delivery)))
  check('Compare prices: lowest offer is marked', await page.getByTestId('offer-row').first().getByText('Lowest').isVisible())
  check('Compare prices: demo inventory is labelled', (await page.getByTestId('offer-row').locator('.badge', { hasText: 'Demo' }).count()) === offers.length)
  await shot(page, 'price-comparison')
  await page.getByRole('button', { name: 'Grid' }).click()
  await page.locator('.product-card').first().waitFor()
  check('Product cards: no separate Compare button', (await page.locator('.product-card input[type="checkbox"], .product-card__compare').count()) === 0)

  await page.goto(BASE + '/products?query=rice', { waitUntil: 'load' })
  await page.locator('.price-compare__name a').first().click()
  await page.locator('.detail__price').waitFor()
  check('Product page: sample data is labelled', await page.getByText('development sample data').isVisible())
  await shot(page, 'product')

  // ---------------- Registration → e-mail code → login → phone code ----------------
  await page.goto(BASE + '/register', { waitUntil: 'load' })
  await page.getByRole('heading', { level: 1, name: 'Create your shopper account' }).waitFor()
  check('Register: buyer form by default, no role choice', (await page.locator('input[type="radio"]').count()) === 0)
  check('Register: separate seller link below the form', await page.getByText('Are you a seller? Register your business here.').isVisible())
  await page.getByRole('button', { name: 'Create shopper account' }).click()
  check('Register: empty form shows field errors', (await page.locator('.field .error').count()) >= 4)
  await page.getByLabel('Full name').fill('Journey Tester')
  await page.getByLabel('E-mail address').fill(userEmail)
  await page.getByLabel('Mobile number').fill(phoneLocal)
  await page.getByLabel('Password', { exact: true }).fill(userPassword)
  await page.getByLabel('Confirm password').fill(userPassword)
  await page.getByRole('checkbox').check()
  let mark = logSize()
  await page.getByRole('button', { name: 'Create shopper account' }).click()
  await page.waitForURL(/\/verify-email/)
  const emailCode = await codeFromLog(mark, mailCode(userEmail, 'Verify Your PakFind Account'))
  check('Register: verification code e-mailed (console backend)', /^\d{6}$/.test(emailCode))

  // Not activated until verified: logging in sends the person back to the code screen.
  await page.goto(BASE + '/login', { waitUntil: 'load' })
  await page.getByLabel('E-mail address').fill(userEmail)
  await page.getByLabel('Password', { exact: true }).fill(userPassword)
  await page.getByRole('button', { name: 'Log in' }).click()
  await page.waitForURL(/\/verify-email\?.*unverified=1/)
  await page.getByText('Your e-mail address is not verified yet').waitFor()
  check('Login: unverified account gets no session and is sent to verification', (await page.evaluate(() => document.cookie.includes('csrf_token'))) === false)

  // Registering the same address again creates nothing and points to verification.
  await page.goto(BASE + '/register', { waitUntil: 'load' })
  await page.getByLabel('Full name').fill('Journey Tester')
  await page.getByLabel('E-mail address').fill(userEmail)
  await page.getByLabel('Mobile number').fill(phoneLocal)
  await page.getByLabel('Password', { exact: true }).fill('Other-pass-99')
  await page.getByLabel('Confirm password').fill('Other-pass-99')
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Create shopper account' }).click()
  await page.getByText('already registered but not verified yet').waitFor()
  check('Register: duplicate unverified e-mail is not registered twice', true)
  await page.getByRole('link', { name: 'Enter or request a verification code' }).click()
  await page.waitForURL(/\/verify-email/)
  const wrong = emailCode === '000000' ? '111111' : '000000'
  await page.locator('.otp__box').first().fill(wrong)
  await page.getByRole('button', { name: 'Verify e-mail' }).click()
  await page.getByText('attempt(s) left').waitFor()
  check('Verify e-mail: wrong code is rejected with attempts left', true)
  await shot(page, 'verify-email-wrong')
  await page.locator('.otp__box').first().fill(emailCode)
  await page.getByRole('button', { name: 'Verify e-mail' }).click()
  await page.waitForURL(/\/login\?reason=verified/)
  await page.getByText('Your e-mail address is verified').waitFor()
  check('Verify e-mail: success leads to login', true)

  await page.getByLabel('Password', { exact: true }).fill('wrong-password-1')
  await page.getByRole('button', { name: 'Log in' }).click()
  await page.getByText('Invalid email or password').waitFor()
  check('Login: wrong password shows the server error', true)
  await page.getByLabel('Password', { exact: true }).fill(userPassword)
  await page.getByRole('button', { name: 'Log in' }).click()
  await page.waitForURL(/\/verify-phone/)
  mark = logSize()
  await page.getByRole('button', { name: 'Send code by SMS' }).click()
  const smsCode = await codeFromLog(mark, new RegExp(`to=\\${phoneE164}\\r?\\nPakFind code: (\\d{6})`, 'g'))
  check('Phone: SMS code sent (console backend)', /^\d{6}$/.test(smsCode))
  await page.locator('.otp__box').first().fill(smsCode)
  await page.getByRole('button', { name: 'Verify number' }).click()
  await page.waitForURL(/\/account\?phone=verified/)
  await page.locator('.account__checks .badge--green').nth(1).waitFor()
  check('Phone: verified and shown on account', (await page.locator('.account__checks .badge--green').count()) === 2)
  await shot(page, 'account-verified')

  await page.goto(BASE + '/admin', { waitUntil: 'load' })
  await page.waitForURL(/\/account\?denied=admin/)
  await page.getByText('only available to PakFind administrators').waitFor()
  check('Roles: a buyer is kept out of /admin', true)
  await page.goto(BASE + '/seller', { waitUntil: 'load' })
  await page.waitForURL(/\/account\?denied=seller/)
  check('Roles: a buyer is kept out of /seller', true)
  const activityTabs = page.getByRole('tablist', { name: 'Shopping activity' }).getByRole('tab')
  await activityTabs.first().waitFor()
  check('Account: shopping activity tabs', (await activityTabs.count()) === 4, String(await activityTabs.count()))
  await page.getByRole('tab', { name: 'My questions' }).click()
  await page.getByText('No questions yet').waitFor()
  check('Account: questions tab loads from the API', true)

  await page.getByRole('button', { name: 'Sign out' }).first().click()
  await page.waitForURL(BASE + '/')
  await page.goto(BASE + '/account', { waitUntil: 'load' })
  await page.waitForURL(/\/login\?next=%2Faccount/)
  check('Protected route: /account needs login after logout', true)

  // ---------------- Forgot password ----------------
  await page.goto(BASE + '/forgot-password', { waitUntil: 'load' })
  await page.getByLabel('E-mail address').fill(userEmail)
  mark = logSize()
  await page.getByRole('button', { name: 'Send reset code' }).click()
  const resetCode = await codeFromLog(mark, mailCode(userEmail, 'Reset Your PakFind Password'))
  await page.locator('.otp__box').first().fill(resetCode)
  await page.getByRole('button', { name: 'Continue' }).click()
  await page.getByLabel('New password', { exact: true }).fill(newPassword)
  await page.getByLabel('Confirm new password').fill(newPassword)
  await page.getByRole('button', { name: 'Set new password' }).click()
  await page.waitForURL(/\/login\?reason=reset/)
  await page.getByLabel('Password', { exact: true }).fill(newPassword)
  await page.getByRole('button', { name: 'Log in' }).click()
  await page.waitForURL(BASE + '/')
  check('Forgot password: reset with code, then login with the new password', true)
  check('Login: a verified buyer lands on the shopping homepage', true)
  await page.getByRole('button', { name: 'Sign out' }).first().click()
  await page.waitForURL(BASE + '/')

  // ---------------- Seller registration → store set-up → dashboard ----------------
  const sellerEmail = `e2e-seller-${stamp}@example.pk`
  await page.goto(BASE + '/sell', { waitUntil: 'load' })
  await page.getByRole('link', { name: 'Register your business' }).first().click()
  await page.waitForURL(/\/sell\/register/)
  await page.getByLabel('Your full name (store owner)').fill('Seller Tester')
  await page.getByLabel('E-mail address').fill(sellerEmail)
  await page.getByLabel('Mobile number').fill(`0301${String(Date.now()).slice(-7)}`)
  await page.getByLabel('Password', { exact: true }).fill(userPassword)
  await page.getByLabel('Confirm password').fill(userPassword)
  await page.getByRole('checkbox').check()
  mark = logSize()
  await page.getByRole('button', { name: 'Create seller account' }).click()
  await page.waitForURL(/\/verify-email.*seller=1/)
  const sellerCode = await codeFromLog(mark, mailCode(sellerEmail, 'Verify Your PakFind Account'))
  await page.locator('.otp__box').first().fill(sellerCode)
  await page.getByRole('button', { name: 'Verify e-mail' }).click()
  await page.waitForURL(/\/login\?reason=verified.*next=%2Fseller/)
  await page.getByLabel('Password', { exact: true }).fill(userPassword)
  await page.getByRole('button', { name: 'Log in' }).click()
  await page.waitForURL(/\/seller\/setup/)
  check('Seller: registered with the seller role and sent to store set-up', true)
  await page.getByRole('button', { name: 'Create my store' }).click()
  check('Seller set-up: required store fields are checked', (await page.locator('.field .error').count()) >= 3)
  await page.getByLabel('Business or shop name').fill(`E2E Store ${stamp}`)
  await page.getByLabel('City').fill('Lahore')
  await page.getByLabel('Area or neighbourhood').fill('Gulberg')
  await page.getByRole('button', { name: 'Create my store' }).click()
  await page.getByRole('heading', { name: 'Upload verification documents' }).waitFor()
  check('Seller set-up: store created through /sellers/onboard', true)
  const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64')
  await page.locator('#doc-file').setInputFiles({ name: 'cnic-front.png', mimeType: 'image/png', buffer: png })
  await page.getByRole('button', { name: 'Upload document' }).click()
  await page.getByText('uploaded. PakFind will review it.').waitFor()
  check('Seller set-up: verification document uploaded (multipart)', (await page.locator('.docs__list li').count()) === 1)
  await shot(page, 'seller-setup-documents')
  await page.getByRole('button', { name: 'Go to my seller dashboard' }).click()
  await page.waitForURL(BASE + '/seller')
  await page.getByRole('heading', { level: 1, name: /Salaam/ }).waitFor()
  await page.locator('.kpi').first().waitFor()
  check('Seller dashboard: overview with live counts', (await page.locator('.kpi').count()) === 5)
  check('Seller dashboard: unverified store warning shown', await page.getByText('Shoppers cannot see your products until PakFind verifies your store.').isVisible())
  await shot(page, 'seller-overview')
  for (const [link, heading] of [
    ['Store profile', 'Store profile'],
    ['Delivery and pickup', 'Delivery and pickup'],
    ['Products and stock', 'Products and stock'],
    ['Orders', 'Orders'],
    ['Enquiries', 'Customer enquiries'],
    ['Bargaining requests', 'Bargaining requests'],
    ['Reviews', 'Reviews'],
    ['Order problems', 'Order problems'],
    ['Sales and commission', 'Sales and commission'],
    ['Notifications', 'Notifications'],
  ]) {
    await page.getByRole('navigation', { name: 'Seller' }).getByRole('link', { name: link }).click()
    await page.getByRole('heading', { level: 1, name: heading }).waitFor()
    await sleep(400)
    check(`Seller: ${heading} page loads without errors`, (await page.locator('.state[role="alert"]').count()) === 0)
  }
  await page.getByRole('navigation', { name: 'Seller' }).getByRole('link', { name: 'Add a product' }).click()
  await page.getByRole('heading', { level: 1, name: 'Add a product' }).waitFor()
  await page.locator('#pf-cat option').nth(1).waitFor({ state: 'attached' })
  await page.getByRole('button', { name: 'Add product' }).click()
  await page.getByText('Write a product name of at least 3 characters.').waitFor()
  check('Seller: product form validates before sending', true)
  await page.getByLabel('Product name').fill(`E2E Lawn Suit ${stamp}`)
  await page.getByLabel('Description').fill('Three-piece printed lawn suit, unstitched.')
  await page.locator('#pf-cat').selectOption({ index: 1 })
  await page.getByLabel('Price (Rs)').fill('3499')
  await page.getByLabel('Items in stock').fill('7')
  await page.getByRole('button', { name: 'Add product' }).click()
  await page.waitForURL(BASE + '/seller/products')
  const row = page.getByRole('row').filter({ hasText: `E2E Lawn Suit ${stamp}` })
  await row.waitFor()
  check('Seller: product created and listed with its stock', (await row.locator('.stock').innerText()) === '7')
  await row.getByRole('button', { name: 'Stock' }).click()
  await page.getByLabel('Items in stock').fill('3')
  await page.getByRole('button', { name: 'Save stock' }).click()
  await page.getByText('Stock updated.').waitFor()
  await page.waitForFunction((t) => [...document.querySelectorAll('table.data tbody tr')].some((r) => r.textContent.includes(t) && r.querySelector('.stock')?.textContent === '3'), `E2E Lawn Suit ${stamp}`)
  check('Seller: stock updated through PATCH /products/{id}', true)
  await row.getByRole('link', { name: 'Edit' }).click()
  await page.getByRole('heading', { level: 1, name: 'Edit product' }).waitFor()
  await page.waitForFunction(() => document.querySelector('#pf-title')?.value)
  check('Seller: edit form loads the saved product', (await page.getByLabel('Product name').inputValue()) === `E2E Lawn Suit ${stamp}`)
  await page.getByLabel('Price (Rs)').fill('3299')
  const photo = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64')
  await page.getByTestId('photo-upload').setInputFiles({ name: 'suit.png', mimeType: 'image/png', buffer: photo })
  await page.waitForFunction(() => /^\/api\/v1\/media\/[0-9a-f-]{36}$/.test(document.querySelector('#pf-img-0')?.value ?? ''))
  await page.waitForFunction(() => { const img = document.querySelector('.image-row__thumb'); return img && img.complete && img.naturalWidth > 0 })
  check('Seller: product photo uploaded from the device and previewed', true)
  await page.getByRole('button', { name: 'Save changes' }).click()
  await page.waitForURL(BASE + '/seller/products')
  await page.getByRole('row').filter({ hasText: 'Rs 3,299' }).waitFor()
  check('Seller: product edited', true)
  await shot(page, 'seller-products')
  await page.getByRole('navigation', { name: 'Seller' }).getByRole('link', { name: 'Delivery and pickup' }).click()
  await page.getByRole('button', { name: 'Add area' }).click()
  await page.locator('.zone input').nth(1).fill('Gulberg')
  await page.locator('.zone input').nth(2).fill('150')
  await page.getByRole('button', { name: 'Save delivery and pickup' }).click()
  await page.getByText('Delivery and pickup settings saved.').waitFor()
  check('Seller: delivery area saved through PATCH /sellers/me', true)
  await page.goto(BASE + '/admin', { waitUntil: 'load' })
  await page.waitForURL(/\/account\?denied=admin/)
  check('Roles: a seller is kept out of /admin', true)
  await page.getByRole('button', { name: 'Sign out' }).first().click()
  await page.waitForURL(BASE + '/')
  await page.goto(BASE + '/login', { waitUntil: 'load' })
  await page.getByLabel('E-mail address').fill(sellerEmail)
  await page.getByLabel('Password', { exact: true }).fill(userPassword)
  await page.getByRole('button', { name: 'Log in' }).click()
  await page.waitForURL(BASE + '/seller')
  check('Login: a seller is redirected to the seller dashboard', true)
  await page.goto(BASE + '/', { waitUntil: 'load' })
  await page.getByRole('button', { name: 'Sign out' }).first().click()
  await page.waitForURL(BASE + '/')

  // ---------------- Admin ----------------
  await page.goto(BASE + '/login', { waitUntil: 'load' })
  await page.getByLabel('E-mail address').fill(ADMIN_EMAIL)
  await page.getByLabel('Password', { exact: true }).fill(ADMIN_PASSWORD)
  mark = logSize()
  await page.getByRole('button', { name: 'Log in' }).click()
  await page.waitForURL(/\/admin$|\/verify-email/)
  if (page.url().includes('/verify-email')) {
    // An administrator created with the CLI verifies the e-mail address like everyone else.
    await page.getByRole('button', { name: /Send a new code/ }).click()
    const adminCode = await codeFromLog(mark, mailCode(ADMIN_EMAIL, 'Verify Your PakFind Account'))
    await page.locator('.otp__box').first().fill(adminCode)
    await page.getByRole('button', { name: 'Verify e-mail' }).click()
    await page.waitForURL(/\/login\?reason=verified/)
    await page.getByLabel('Password', { exact: true }).fill(ADMIN_PASSWORD)
    await page.getByRole('button', { name: 'Log in' }).click()
    await page.waitForURL(/\/admin$/)
    check('Admin: unverified admin e-mail verified with a code before access', true)
  }
  check('Login: an administrator is redirected to /admin', true)
  await page.locator('.kpi').first().waitFor()
  check('Admin: overview shows counts from the API', (await page.locator('.kpi').count()) >= 10)
  await shot(page, 'admin-overview')
  for (const [link, heading] of [
    ['Users', 'Users'],
    ['Sellers and verification', 'Sellers and verification'],
    ['Categories', 'Categories'],
    ['Brands and listings', 'Brands and listings'],
    ['Orders', 'Orders'],
    ['Disputes', 'Disputes'],
    ['Reports', 'Reports'],
    ['Refunds', 'Refunds'],
    ['Commission', 'Commission'],
    ['Audit log', 'Audit log'],
  ]) {
    await page.getByRole('navigation', { name: 'Admin' }).getByRole('link', { name: link, exact: true }).click()
    await page.getByRole('heading', { level: 1, name: heading }).waitFor()
    await page.waitForLoadState('load')
    await sleep(300)
    const failed = await page.locator('.state[role="alert"]').count()
    check(`Admin: ${heading} page loads without errors`, failed === 0)
  }
  await page.getByRole('navigation', { name: 'Admin' }).getByRole('link', { name: 'Users', exact: true }).click()
  await page.locator('#u-q').fill(userEmail)
  await page.getByRole('button', { name: 'Search' }).click()
  await page.waitForFunction(() => document.querySelectorAll('table.data tbody tr').length === 1)
  const userRow = page.getByRole('row').filter({ hasText: userEmail })
  check('Admin: search finds exactly the new user', (await page.locator('table.data tbody tr').count()) === 1)
  await userRow.getByRole('button', { name: 'Suspend' }).click()
  await page.getByRole('button', { name: 'Suspend account' }).click()
  await page.getByText('Reason (stored in the audit log) is required.').waitFor()
  check('Admin: reason is required', true)
  await page.getByLabel('Reason (stored in the audit log)').fill('End-to-end test of suspension')
  await page.getByRole('button', { name: 'Suspend account' }).click()
  await page.getByText('Account suspended.').waitFor()
  check('Admin: suspend user (real API call)', true)
  await userRow.getByRole('button', { name: 'Reactivate' }).click()
  await page.getByLabel('Reason (stored in the audit log)').fill('End-to-end test reactivation')
  await page.getByRole('button', { name: 'Reactivate account' }).click()
  await page.getByText('Account reactivated.').waitFor()
  await shot(page, 'admin-users')

  await page.getByRole('navigation', { name: 'Admin' }).getByRole('link', { name: 'Products', exact: true }).click()
  await page.locator('table.data tbody tr').first().waitFor()
  await page.getByRole('button', { name: 'Take down' }).first().click()
  await page.getByLabel('Reason (stored in the audit log)').fill('End-to-end moderation check')
  await page.getByRole('button', { name: 'Take down' }).last().click()
  await page.getByText('Product taken down.').waitFor()
  await page.getByRole('button', { name: 'Restore' }).first().click()
  await page.getByLabel('Reason (stored in the audit log)').fill('End-to-end moderation undo')
  await page.getByRole('button', { name: 'Restore' }).last().click()
  await page.getByText('Product restored.').waitFor()
  check('Admin: take down and restore a product', true)
  await page.getByRole('navigation', { name: 'Admin' }).getByRole('link', { name: 'Audit log', exact: true }).click()
  await page.getByRole('cell', { name: 'product.moderation' }).first().waitFor()
  check('Admin: actions appear in the audit log', true)
  await shot(page, 'admin-audit')

  // ---------------- Shopping: admin verifies the e2e store → buyer orders → seller fulfils ----------------
  const storeName = `E2E Store ${stamp}`
  const productName = `E2E Lawn Suit ${stamp}`
  await page.getByRole('navigation', { name: 'Admin' }).getByRole('link', { name: 'Sellers and verification', exact: true }).click()
  const storeRecord = page.locator('.record').filter({ hasText: storeName })
  await storeRecord.getByRole('button', { name: 'Approve' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Approve' }).click()
  await page.getByText(`${storeName}: Verified.`).waitFor()
  check('Admin: e2e store approved, so its products become public', true)

  const signOut = async () => {
    await page.goto(BASE + '/', { waitUntil: 'load' })
    await page.getByRole('button', { name: 'Sign out' }).first().click()
    await page.waitForURL(BASE + '/')
  }
  const logIn = async (email, password, landing) => {
    await page.goto(BASE + '/login', { waitUntil: 'load' })
    await page.getByLabel('E-mail address').fill(email)
    await page.getByLabel('Password', { exact: true }).fill(password)
    await page.getByRole('button', { name: 'Log in' }).click()
    await page.waitForURL(landing)
  }
  const sellerOrder = async () => {
    await page.goto(BASE + '/seller/orders', { waitUntil: 'load' })
    await page.locator('table.data tbody tr').filter({ hasNotText: 'Cancelled' }).first().locator('a').click()
    await page.getByRole('heading', { level: 1, name: /^Order / }).waitFor()
  }
  const sellerStep = async (label) => {
    await page.getByRole('button', { name: label, exact: true }).click()
    await page.getByRole('dialog').getByRole('button', { name: 'Confirm' }).click()
    await page.getByRole('button', { name: label, exact: true }).waitFor({ state: 'detached' })
  }
  await signOut()

  // Guest (not signed in): product card → cart → checkout, where the buyer logs in; the cart moves along.
  await page.goto(BASE + `/products?view=grid&query=${encodeURIComponent(productName)}`, { waitUntil: 'load' })
  const card = page.locator('.product-card').filter({ hasText: productName })
  await card.waitFor()
  await card.locator('img').first().evaluate((img) => img.complete ? null : new Promise((r) => img.addEventListener('load', r, { once: true })))
  check('Product card: uploaded photo shown to shoppers', await card.locator('img').first().evaluate((img) => img.naturalWidth > 0))
  await card.getByRole('button', { name: /Add to cart/ }).click()
  await page.waitForFunction(() => document.querySelector('[data-testid="cart-link"]')?.textContent?.includes('1'))
  check('Guest cart: Add to cart works without an account and updates the header count', page.url().includes('/products'))
  await card.locator('.product-card__title a').click()
  await page.locator('.buy-box').waitFor()
  await page.getByRole('button', { name: 'Buy now' }).click()
  await page.waitForURL(BASE + '/cart')
  const line = page.getByTestId('cart-line').filter({ hasText: productName })
  await line.waitFor()
  check('Cart: same product added twice is one line with quantity 2', (await line.locator('.qty__value').innerText()) === '2')
  check('Guest cart: page says no account is needed until checkout', await page.getByTestId('guest-cart-note').isVisible())
  await page.reload({ waitUntil: 'load' })
  await line.waitFor()
  check('Guest cart: kept after a page refresh', (await line.locator('.qty__value').innerText()) === '2')
  await line.getByRole('button', { name: 'Increase quantity' }).click()
  await page.waitForFunction(() => document.querySelector('[data-testid="cart-link"]')?.textContent?.includes('3'))
  check('Cart: quantity raised to the stock limit (3)', await line.getByRole('button', { name: 'Increase quantity' }).isDisabled())
  await line.getByRole('button', { name: 'Decrease quantity' }).click()
  await page.waitForFunction(() => document.querySelector('[data-testid="cart-link"]')?.textContent?.includes('2'))
  check('Cart: quantity lowered', true)
  await shot(page, 'cart')
  await page.getByRole('link', { name: /checkout/i }).first().click()
  await page.waitForURL(BASE + '/checkout')
  await page.getByTestId('checkout-account').waitFor()
  check('Checkout: a guest is asked for their details only now', await page.getByRole('tab', { name: 'New customer' }).isVisible())
  await page.getByRole('tab', { name: 'I have an account' }).click()
  await page.locator('#ca-login-email').fill(userEmail)
  await page.locator('#ca-login-password').fill(newPassword)
  await page.getByRole('button', { name: 'Log in and continue' }).click()
  await page.getByTestId('ordering-as').waitFor()
  check('Checkout: after logging in, the order is placed for that account', (await page.getByTestId('ordering-as').innerText()).includes(userEmail))
  await page.waitForFunction(() => document.querySelector('[data-testid="cart-link"]')?.textContent?.includes('2'))
  check('Guest cart: moved into the account after login (2 items, not doubled)', true)
  await page.locator('#co-city option[value="Lahore"]').waitFor({ state: 'attached' })
  await page.locator('#co-city').selectOption('Lahore')
  await page.locator('#co-area').selectOption('Gulberg')
  await page.locator('#co-address').fill('House 12, Street 4, near the park')
  await page.locator('#co-phone').fill(phoneLocal)
  await page.getByText('Rs 150').first().waitFor()
  check('Checkout: delivery fee from the seller’s area (Rs 150)', true)
  await page.getByRole('button', { name: 'Place order' }).click()
  await page.waitForURL(/\/order-placed\?ids=/)
  await page.getByText('Confirmed').first().waitFor()
  check('Checkout: order placed and confirmed with cash on delivery', true)
  await shot(page, 'order-placed')
  await page.waitForFunction(() => !/\d/.test(document.querySelector('[data-testid="cart-link"]')?.textContent ?? ''))
  check('Cart: emptied after the order', true)

  // Second order, cancelled by the buyer from My orders.
  await page.goto(BASE + `/products?view=grid&query=${encodeURIComponent(productName)}`, { waitUntil: 'load' })
  await page.locator('.product-card').filter({ hasText: productName }).getByRole('button', { name: /Add to cart/ }).click()
  await page.waitForFunction(() => document.querySelector('[data-testid="cart-link"]')?.textContent?.includes('1'))
  await page.goto(BASE + '/checkout', { waitUntil: 'load' })
  await page.locator('#co-city option[value="Lahore"]').waitFor({ state: 'attached' })
  await page.locator('#co-city').selectOption('Lahore')
  await page.locator('#co-area').selectOption('Gulberg')
  await page.locator('#co-address').fill('House 12, Street 4, near the park')
  await page.locator('#co-phone').fill(phoneLocal)
  await page.getByRole('button', { name: 'Place order' }).click()
  await page.waitForURL(/\/order-placed\?ids=/)
  await page.goto(BASE + '/account', { waitUntil: 'load' })
  await page.getByTestId('buyer-order').first().waitFor()
  check('My orders: both orders listed', (await page.getByTestId('buyer-order').count()) === 2)
  check('My orders: items are named, not just "item"', (await page.getByTestId('buyer-order').first().innerText()).includes(productName))
  await page.getByTestId('buyer-order').first().getByRole('button', { name: 'Cancel order' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel order' }).click()
  await page.getByText(/cancelled\./).first().waitFor()
  await page.getByTestId('buyer-order').first().locator('.badge', { hasText: /Cancelled/i }).waitFor()
  check('My orders: buyer cancels an order before it is prepared', true)
  await signOut()

  // Seller: prepare → ship → out for delivery.
  await logIn(sellerEmail, userPassword, BASE + '/seller')
  await sellerOrder()
  await sellerStep('Start preparing')
  await sellerStep('Mark as shipped')
  await sellerStep('Out for delivery')
  check('Seller: order moved to out for delivery', true)
  await signOut()

  // Buyer: delivery code from My orders.
  await logIn(userEmail, newPassword, BASE + '/')
  await page.goto(BASE + '/account', { waitUntil: 'load' })
  await page.getByRole('button', { name: 'Show my delivery code' }).click()
  const deliveryCode = (await page.locator('.otp-reveal__code').innerText()).trim()
  check('My orders: delivery code shown to the buyer', /^\d{6}$/.test(deliveryCode))
  await signOut()

  // Seller: confirm with the code, record the cash.
  await logIn(sellerEmail, userPassword, BASE + '/seller')
  await sellerOrder()
  await page.getByRole('button', { name: 'Confirm delivery with code' }).click()
  await page.getByLabel('Delivery code').fill(deliveryCode)
  await page.getByRole('dialog').getByRole('button', { name: 'Confirm delivery' }).click()
  await page.getByText('Delivery confirmed.').waitFor()
  await page.getByRole('button', { name: 'Record cash collected' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Record payment' }).click()
  await page.getByText('Cash collection recorded.').waitFor()
  check('Seller: delivery confirmed with the buyer’s code and cash recorded', true)
  await signOut()

  // Buyer: review the delivered item.
  await logIn(userEmail, newPassword, BASE + '/')
  await page.goto(BASE + '/account', { waitUntil: 'load' })
  await page.getByRole('button', { name: 'Write a review' }).click()
  await page.getByLabel('Your review (optional)').fill('Good fabric, delivered on time.')
  await page.getByRole('dialog').getByRole('button', { name: 'Publish review' }).click()
  await page.getByText('Thank you for your review.').waitFor()
  await page.getByText('Your review: 5/5').waitFor()
  check('My orders: buyer reviews a delivered item', true)
  await signOut()

  // Seller: reply to the review and report the commission payment.
  await logIn(sellerEmail, userPassword, BASE + '/seller')
  await page.getByRole('navigation', { name: 'Seller' }).getByRole('link', { name: 'Reviews' }).click()
  await page.getByTestId('seller-review').first().getByRole('button', { name: 'Reply' }).click()
  await page.getByLabel('Your reply').fill('Thank you for shopping with us.')
  await page.getByRole('dialog').getByRole('button', { name: 'Publish reply' }).click()
  await page.getByText('Your reply:').waitFor()
  check('Seller: replies to a review', true)
  await page.getByRole('navigation', { name: 'Seller' }).getByRole('link', { name: 'Sales and commission' }).click()
  await page.getByRole('button', { name: 'Report a payment' }).click()
  await page.getByLabel('Transaction ID or receipt number').fill(`E2E-${stamp}`)
  await page.getByRole('dialog').getByRole('button', { name: 'Report payment' }).click()
  await page.getByText('Payment reported. PakFind will check it.').waitFor()
  await page.locator('.record').filter({ hasText: `E2E-${stamp}` }).waitFor()
  check('Seller: commission payment reported for PakFind to check', true)
  await shot(page, 'seller-earnings')
  await signOut()

  // Buyer: report a problem; seller answers in the thread.
  await logIn(userEmail, newPassword, BASE + '/')
  await page.goto(BASE + '/account', { waitUntil: 'load' })
  await page.getByRole('button', { name: 'Report a problem' }).click()
  await page.getByLabel('What went wrong?').selectOption('damaged_item')
  await page.getByLabel('Describe the problem').fill('One piece of the suit has a tear.')
  await page.getByRole('dialog').getByRole('button', { name: 'Send report' }).click()
  await page.getByText('Problem reported:').waitFor()
  check('My orders: buyer reports a problem with a delivered order', true)
  await shot(page, 'buyer-orders')
  await signOut()
  await logIn(sellerEmail, userPassword, BASE + '/seller')
  await page.getByRole('navigation', { name: 'Seller' }).getByRole('link', { name: 'Order problems' }).click()
  const problem = page.getByTestId('seller-dispute').first()
  await problem.waitFor()
  await problem.getByLabel('Write a message').fill('Sorry about that. We can replace it.')
  await problem.getByRole('button', { name: 'Send message' }).click()
  await problem.getByText('Sorry about that. We can replace it.').waitFor()
  check('Seller: sees the problem and answers in the thread', true)
  await page.goto(BASE + `/stores/${await page.evaluate(async () => (await (await fetch('/api/v1/sellers/me', { credentials: 'include' })).json()).slug)}`, { waitUntil: 'load' })
  await page.locator('.product-card').filter({ hasText: productName }).waitFor()
  check('Storefront: public store page lists the seller’s products', true)
  await signOut()

  // New customer: guest cart → checkout → account created with name, e-mail, phone → code → order.
  const newEmail = `e2e-new-${stamp}@example.pk`
  await page.goto(BASE + '/products?view=grid&query=basmati', { waitUntil: 'load' })
  await page.locator('.product-card').filter({ hasText: 'Basmati Rice' }).getByRole('button', { name: /Add to cart/ }).click()
  await page.waitForFunction(() => document.querySelector('[data-testid="cart-link"]')?.textContent?.includes('1'))
  await page.goto(BASE + '/checkout', { waitUntil: 'load' })
  await page.getByTestId('checkout-account').waitFor()
  await page.getByRole('button', { name: 'Continue to delivery' }).click()
  check('Checkout sign-up: empty form shows field errors', (await page.locator('[data-testid="checkout-account"] .error').count()) >= 4)
  await page.locator('#ca-name').fill('New Checkout Buyer')
  await page.locator('#ca-phone').fill(`0301${String(Date.now()).slice(-7)}`)
  await page.locator('#ca-email').fill(newEmail)
  await page.locator('#ca-password').fill(userPassword)
  await page.locator('#ca-confirm').fill(userPassword)
  await page.locator('[data-testid="checkout-account"] .check input').check()
  mark = logSize()
  await page.getByRole('button', { name: 'Continue to delivery' }).click()
  const checkoutCode = await codeFromLog(mark, mailCode(newEmail, 'Verify Your PakFind Account'))
  await page.locator('#ca-code').fill(checkoutCode)
  await page.getByRole('button', { name: 'Confirm and continue' }).click()
  await page.getByTestId('ordering-as').waitFor()
  check('Checkout sign-up: account created, e-mail confirmed with the code, signed in', (await page.getByTestId('ordering-as').innerText()).includes(newEmail))
  check('Checkout sign-up: mobile number carried into the order form', (await page.locator('#co-phone').inputValue()).length >= 11)
  await page.locator('#co-city option[value="Lahore"]').waitFor({ state: 'attached' })
  await page.locator('#co-city').selectOption('Lahore')
  await page.locator('#co-area').selectOption('Gulberg')
  await page.locator('#co-address').fill('Flat 3, Block B, Main Boulevard')
  await page.getByRole('button', { name: 'Place order' }).click()
  await page.waitForURL(/\/order-placed\?ids=/)
  await page.getByText('Confirmed').first().waitFor()
  check('Checkout sign-up: new customer’s order placed with cash on delivery', true)
  await shot(page, 'checkout-new-customer-placed')
  await signOut()
  await ctx.close()

  // ---------------- Mobile ----------------
  const mobile = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const m = await mobile.newPage()
  watch(m, 'mobile')
  for (const path of ['/', '/products', '/login', '/register', '/forgot-password', '/help', '/categories', '/how-it-works', '/about', '/discover-pakfind', '/faq', '/contact', '/sell', '/sell/register']) {
    await m.goto(BASE + path, { waitUntil: 'load' })
    await sleep(600)
    const overflow = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    check(`Mobile ${path}: no horizontal scrolling`, overflow <= 1, `overflow ${overflow}px`)
  }
  await m.goto(BASE + '/', { waitUntil: 'load' })
  await m.getByRole('button', { name: 'Open menu' }).click()
  await sleep(400)
  check('Mobile: hamburger opens the menu', await m.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Shop' }).isVisible())
  check('Mobile: theme toggle reachable in the menu', await m.getByTestId('theme-toggle').isVisible())
  await shot(m, 'mobile-menu')
  await mobile.close()

  // ---------------- Tablet ----------------
  const tablet = await browser.newContext({ viewport: { width: 820, height: 1180 } })
  const t = await tablet.newPage()
  watch(t, 'tablet')
  for (const path of ['/', '/products', '/register']) {
    await t.goto(BASE + path, { waitUntil: 'load' })
    await sleep(600)
    const overflow = await t.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    check(`Tablet ${path}: no horizontal scrolling`, overflow <= 1, `overflow ${overflow}px`)
  }
  await t.goto(BASE + '/', { waitUntil: 'load' })
  await shot(t, 'tablet-landing')
  await tablet.close()

  // ---------------- Dark mode on every public page (device preference: dark) ----------------
  const dark = await browser.newContext({ viewport: { width: 1366, height: 900 }, colorScheme: 'dark' })
  const d = await dark.newPage()
  watch(d, 'dark')
  for (const path of ['/', '/categories', '/products', '/how-it-works', '/about', '/discover-pakfind', '/faq', '/contact', '/sell', '/register', '/sell/register', '/login', '/forgot-password', '/help', '/privacy', '/terms', '/no-such-page']) {
    await d.goto(BASE + path, { waitUntil: 'load' })
    await sleep(500)
    const ok = await d.evaluate(() => {
      const theme = document.documentElement.dataset.theme
      const [r, g, b] = getComputedStyle(document.body).backgroundColor.match(/\d+/g).map(Number)
      return theme === 'dark' && r + g + b < 120
    })
    check(`Dark mode ${path}: dark theme applied from the device setting`, ok)
  }
  await d.goto(BASE + '/how-it-works', { waitUntil: 'load' })
  await shot(d, 'dark-how-it-works')
  await dark.close()

} catch (error) {
  check('Journey completed without an exception', false, String(error))
} finally {
  await browser.close()
}

check('No browser console errors', consoleErrors.length === 0, consoleErrors.join(' | '))
const failed = results.filter((r) => !r.ok)
console.log(`\n${results.length - failed.length} passed, ${failed.length} failed`)
process.exit(failed.length ? 1 : 0)
