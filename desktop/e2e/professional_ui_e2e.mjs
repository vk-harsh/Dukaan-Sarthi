// Night 3 E2E: Professional UI, empty & single-day states, staff restrictions, Customer Credit empty state,
// simulated first-time shopkeeper walkthrough, and 5-viewport responsive overflow matrix across en/hi/hinglish.
// Run via: python scripts/run_playwright_e2e.py professional_ui_e2e.mjs
import fs from 'node:fs';
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const api = url.searchParams.get('api_base');
const token = url.searchParams.get('launch_token');
const dir = process.env.E2E_SCREENSHOT_DIR;
fs.mkdirSync(dir, { recursive: true });

let passed = 0;
let failed = 0;

const check = (name, ok, got) => {
  if (ok) {
    passed += 1;
    console.log(`PASS  ${name}`);
  } else {
    failed += 1;
    process.exitCode = 1;
    console.log(`FAIL  ${name}  got: ${JSON.stringify(got)}`);
  }
};

const call = async (method, path, body, sessionId) => {
  const headers = { 'Content-Type': 'application/json', 'X-Dukaan-Token': token };
  if (sessionId) headers['X-Dukaan-Session'] = sessionId;
  const r = await fetch(api + path, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const j = await r.json();
  if (!r.ok) throw new Error(`${method} ${path} failed (${r.status}): ${JSON.stringify(j).slice(0, 200)}`);
  return j;
};

const at = (page, id) => page.locator(`[data-sarthi-id="${id}"]`);
const nav = (page, name) => page.locator(`[data-agent-id="nav-${name}"]`);

const setLanguage = async (page, lang) => {
  await at(page, 'nav.more').click();
  await at(page, `lang.${lang}`).click();
  const expected = lang === 'hi' ? 'hi' : lang === 'en' ? 'en' : 'hi-Latn';
  await page.waitForFunction((exp) => document.documentElement.lang === exp, expected);
  await page.keyboard.press('Escape');
  await page.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
};

const noOverflow = (page) =>
  page.evaluate(() => ({
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    badText: /\b(NaN|Infinity|undefined)\b/.test(document.body.innerText),
  }));

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
page.setDefaultTimeout(10000);
const errors = [];
page.on('console', (m) => m.type() === 'error' && errors.push(m.text().slice(0, 160)));
page.on('pageerror', (e) => errors.push(String(e).slice(0, 160)));

// 1. Fresh empty shop state
await page.goto(url.href, { waitUntil: 'networkidle' });
await at(page, 'section.dashboard_kpis').waitFor();
await setLanguage(page, 'en');
await page.locator('[data-testid="first-steps"]').waitFor();
const emptyText = await page.locator('[data-testid="first-steps"]').innerText();
check('Empty shop shows welcome onboarding', emptyText.includes('Welcome! Start here'), emptyText);
check('Empty shop offers sample data', emptyText.includes('Try sample data'), emptyText);
await page.screenshot({ path: `${dir}/empty_dashboard_light.png`, fullPage: false });

// 2. Customer Credit empty state ("All payments are settled.")
await nav(page, 'shop').click();
await page.getByText('All payments are settled.').waitFor();
const khataEmptyOk = (await page.locator('body').innerText()).includes('All payments are settled.');
check('Customer Credit shows settled empty state', khataEmptyOk, khataEmptyOk);

// 3. Simulated shopkeeper walkthrough: add shop details, product, purchase, cash/UPI/credit bills, repayment, return
await call('POST', '/api/shop/profile', { shop_name: 'Walkthrough Kirana', address: 'Test Lane', phone: '9000000001' });
const p = await call('POST', '/api/products', {
  product_name: 'Atta 5kg',
  unit_price: 240,
  cost_price: 200,
  opening_stock: 10,
  category: 'Rice & Flour',
  reorder_level: 3,
});
check('Walkthrough product created', Boolean(p?.product?.id || p?.id), p);

const cashBill = await call('POST', '/api/bills/commit', {
  customer_name: 'Walk-in',
  payment_mode: 'cash',
  confirmed: true,
  items: [{ product_name: 'Atta 5kg', quantity: 2, unit_price: 240 }],
});
check('Walkthrough cash bill total ₹480', cashBill.total === 480, cashBill.total);

await call('POST', '/api/bills/commit', {
  customer_name: 'Walk-in',
  payment_mode: 'upi',
  confirmed: true,
  items: [{ product_name: 'Atta 5kg', quantity: 1, unit_price: 240 }],
});
const creditBill = await call('POST', '/api/bills/commit', {
  customer_name: 'Ramesh Demo',
  payment_mode: 'udhaar',
  amount_paid: 0,
  confirmed: true,
  items: [{ product_name: 'Atta 5kg', quantity: 1, unit_price: 240 }],
});
check('Walkthrough credit bill recorded', creditBill.amount_due === 240, creditBill.amount_due);

// Partial repayment
await call('POST', '/api/daybook/entry', {
  direction: 'in',
  amount: 100,
  mode: 'cash',
  category: 'udhaar_received',
  party_name: 'Ramesh Demo',
  note: 'Partial repayment',
  confirmed: true,
});

// Single-day Reports state: should NOT draw a giant isolated-dot chart
await nav(page, 'insights').click();
await page.locator('[data-testid="sales-chart-single-day"]').waitFor();
const singleDayText = await page.locator('[data-testid="sales-chart-single-day"]').innerText();
check('Single-day report shows summary card instead of giant dot chart', singleDayText.includes('Only 1 day of sales recorded'), singleDayText);
await page.screenshot({ path: `${dir}/single_day_report_light.png`, fullPage: false });

// Verify no duplicated low-confidence warning inside ForecastNote
const forecastMsg = await page.locator('[data-testid="forecast-message"]').innerText();
const insightsCardText = await at(page, 'hisaab.sales').innerText();
const roughCount = (insightsCardText.match(/rough/gi) || []).length;
check('Single-day forecast message has no duplicate rough warning', roughCount <= 1, { forecastMsg, roughCount });

// Period switch: Today, 7 days, 30 days, 90 days, This month
for (const key of ['1', '7', '30', '90', 'month']) {
  await at(page, `hisaab.days.${key}`).click();
  await page.waitForTimeout(150);
  const pressed = await at(page, `hisaab.days.${key}`).getAttribute('aria-pressed');
  check(`Reports period ${key} activates`, pressed === 'true', pressed);
}

// 4. Switch to Detailed Home & verify persistence after reload
await nav(page, 'dashboard').click();
await at(page, 'home.mode.pro').click();
await page.waitForTimeout(200);
await page.reload({ waitUntil: 'networkidle' });
await at(page, 'section.dashboard_kpis').waitFor();
check('Detailed Home mode persists after reload', (await at(page, 'home.mode.pro').getAttribute('aria-pressed')) === 'true');
check('English language persists after reload', (await page.evaluate(() => document.documentElement.lang)) === 'en');
check('Detailed Home shows gross profit KPI for owner', (await at(page, 'home.gross_profit').count()) === 1);

// 5. Switch to staff role & verify gross profit is HIDDEN
const pinRes = await call('POST', '/api/auth/pin', { pin: '2468' });
const staffRes = await call('POST', '/api/auth/role', { role: 'staff' }, pinRes.session_id);
await page.evaluate((sid) => sessionStorage.setItem('dukaan_session_id', sid), staffRes.session_id);
await page.reload({ waitUntil: 'networkidle' });
await at(page, 'section.dashboard_kpis').waitFor();
check('Staff cannot see gross profit KPI on Detailed Home', (await at(page, 'home.gross_profit').count()) === 0);
const hisaabStaff = await call('GET', '/api/hisaab?days=30', undefined, staffRes.session_id);
check('Staff API response omits profit key', !('profit' in hisaabStaff), Object.keys(hisaabStaff));

// Restore owner session for layout checks
await page.evaluate((sid) => sessionStorage.setItem('dukaan_session_id', sid), pinRes.session_id);
await page.reload({ waitUntil: 'networkidle' });
await at(page, 'section.dashboard_kpis').waitFor();

// 6. Billing draft preservation across language switches
await nav(page, 'billing').click();
await page.getByText('Atta 5kg').first().click();
await at(page, 'billing.total').waitFor();
const draftBefore = await at(page, 'billing.total').innerText();
await setLanguage(page, 'hi');
await setLanguage(page, 'hinglish');
await setLanguage(page, 'en');
const draftAfter = await at(page, 'billing.total').innerText();
check('Billing draft total preserved across en->hi->hinglish->en', draftBefore === draftAfter && draftBefore !== '₹0', { draftBefore, draftAfter });

// 7. 5-viewport responsive check on Detailed Home (en, hi, hinglish) + large text
await nav(page, 'dashboard').click();
await page.waitForTimeout(200);
for (const [w, h] of [
  [1024, 768],
  [1280, 720],
  [1366, 768],
  [1440, 900],
  [1920, 1080],
]) {
  await page.setViewportSize({ width: w, height: h });
  await page.waitForTimeout(150);
  const res = await noOverflow(page);
  check(`Detailed Home EN ${w}x${h} has no overflow or bad text`, res.overflow <= 1 && !res.badText, res);
}

// Hindi & Hinglish at 1024x768 + large text
await page.setViewportSize({ width: 1024, height: 768 });
await setLanguage(page, 'hi');
await at(page, 'nav.more').click();
await at(page, 'text.large').click();
await page.keyboard.press('Escape');
await page.waitForTimeout(150);
const hiLarge = await noOverflow(page);
check('Detailed Home HI large text 1024x768 has no overflow', hiLarge.overflow <= 1 && !hiLarge.badText, hiLarge);

await setLanguage(page, 'hinglish');
await page.waitForTimeout(150);
const hgLarge = await noOverflow(page);
check('Detailed Home Hinglish large text 1024x768 has no overflow', hgLarge.overflow <= 1 && !hgLarge.badText, hgLarge);

// Zero runtime/console errors
check('Zero console or page errors', errors.length === 0, errors);

await browser.close();
console.log(`\nNIGHT3_PROFESSIONAL_UI: ${passed} passed, ${failed} failed`);
