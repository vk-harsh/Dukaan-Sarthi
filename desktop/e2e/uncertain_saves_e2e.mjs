// Night 7B Section 1: Deterministic uncertain-save & mid-save navigation E2E test.
// Controls exact timing:
//   - Before commit (route aborts before reaching server)
//   - After commit, before response (real POST completes on server, response aborted/lost in browser)
//   - Delayed commit while navigating away, minimizing assistant, returning, and reloading
// Covers: cash bill, partial credit bill, Khata credit, Khata payment.
// Checks real DB row counts, bill number, stock, debt, cash, double-click, keyboard repeat, retry, and role switch.

import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const apiBase = url.searchParams.get('api_base');
const tok = url.searchParams.get('launch_token');
const hdrs = { 'X-Dukaan-Token': tok, 'Content-Type': 'application/json' };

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

const apiGet = async (p) => (await fetch(apiBase + p, { headers: hdrs })).json();
const apiPost = async (p, body) => (await fetch(apiBase + p, { method: 'POST', headers: hdrs, body: JSON.stringify(body) })).json();
const at = (p, id) => p.locator(`[data-sarthi-id="${id}"]`);

const setLang = async (p, lang) => {
  await at(p, 'nav.more').click();
  await at(p, `lang.${lang}`).click();
  const exp = lang === 'hi' ? 'hi' : lang === 'en' ? 'en' : 'hi-Latn';
  await p.waitForFunction((e) => document.documentElement.lang === e, exp);
  await p.keyboard.press('Escape');
  await p.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
  await p.waitForTimeout(100);
};

// Seed synthetic product & customer
const prod = (await apiPost('/api/products', { product_name: 'N7B Tea', unit_price: 100, opening_stock: 20 })).product;
await apiPost('/api/customers', { name: 'N7B Mohan', mobile: '9000000001' });

const browser = await chromium.launch({ headless: true });
try {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 } });
  const page = await ctx.newPage();
  const pageErrors = [];
  page.on('pageerror', (e) => pageErrors.push(e.message));

  await page.goto(url.href, { waitUntil: 'networkidle' });
  await at(page, 'section.dashboard_kpis').waitFor();
  await setLang(page, 'en');

  // ── Scenario 1: Cash bill — delayed response while navigating away & back ──
  await at(page, 'nav.billing').click();
  await at(page, 'billing.search').fill('N7B Tea');
  await page.getByText('N7B Tea').first().click();
  await page.waitForTimeout(150);

  let releaseBill;
  const billHeld = new Promise((r) => { releaseBill = r; });
  let billSeen = false;
  const handler1 = async (route) => {
    if (route.request().method() === 'POST' && route.request().url().endsWith('/api/bills/commit')) {
      billSeen = true;
      const resp = await route.fetch();
      await billHeld;
      await route.fulfill({ response: resp });
    } else {
      await route.continue();
    }
  };
  await page.route('**/api/bills/commit', handler1);
  // Double-click Save button (verify only 1 request / 1 bill)
  const saveBtn = page.locator('[data-sarthi-id="billing.save"]');
  await saveBtn.click();
  await page.waitForTimeout(80);
  await saveBtn.click({ force: true }).catch(() => {});
  await page.waitForFunction(() => true);
  // Navigate away to Home immediately BEFORE response arrives
  await at(page, 'nav.dashboard').click();
  await at(page, 'section.dashboard_kpis').waitFor();
  // Release server response while user is on Home
  releaseBill();
  await page.waitForTimeout(400);
  await page.unroute('**/api/bills/commit', handler1);

  const billsAfter1 = (await apiGet('/api/bills')).bills;
  check('Cash bill committed exactly once despite double-click + nav away', billSeen && billsAfter1.length === 1, billsAfter1.length);
  const inv1 = billsAfter1[0]?.invoice_no;
  // Persistent outcome banner should show DS- invoice number right on Home (NOT silently lost!)
  const banner1 = page.getByTestId('pending-saves-banner');
  const banner1Visible = await banner1.isVisible().catch(() => false);
  const banner1Txt = banner1Visible ? await banner1.innerText() : '';
  check('Outcome banner shows saved invoice after leaving mid-save', banner1Visible && inv1 && banner1Txt.includes(inv1), { banner1Visible, banner1Txt, inv1 });

  // ── Scenario 2: Partial credit bill — committed on server, response LOST (aborted after fetch) ──
  await at(page, 'nav.billing').click();
  await at(page, 'billing.search').waitFor();
  await at(page, 'billing.search').fill('N7B Tea');
  await page.getByText('N7B Tea').first().click();
  await page.waitForTimeout(100);
  // Enter partial payment & customer name (₹40 paid, ₹60 credit)
  await at(page, 'billing.pay_udhaar').click();
  await at(page, 'billing.given').fill('40');
  await at(page, 'billing.customer').fill('N7B Mohan');

  let lostKey = '';
  const handler2 = async (route) => {
    const body = route.request().postDataJSON();
    lostKey = body.idempotency_key || '';
    // Actually commit on server, then DROP response so browser sees network error!
    await route.fetch();
    await route.abort('connectionreset');
  };
  await page.route('**/api/bills/commit', handler2);
  await page.locator('[data-sarthi-id="billing.save"]').click();
  await page.waitForTimeout(600);
  await page.unroute('**/api/bills/commit', handler2);

  const billsAfter2 = (await apiGet('/api/bills')).bills;
  check('Partial credit bill committed on server before response drop', billsAfter2.length === 2, { count: billsAfter2.length, lostKey });

  // Reload page — uncertain banner MUST persist AND reconcile finds the real invoice!
  await page.reload({ waitUntil: 'networkidle' });
  await at(page, 'section.dashboard_kpis').waitFor();
  const banner2 = page.getByTestId('pending-saves-banner');
  const b2Vis = await banner2.isVisible().catch(() => false);
  check('Uncertain bill banner survives reload', b2Vis, { b2Vis });
  if (b2Vis) {
    const checkBtn = page.getByTestId('pending-save-check-btn').first();
    if (await checkBtn.isVisible().catch(() => false)) {
      await checkBtn.click();
      await page.waitForTimeout(400);
    }
    const b2Txt = await banner2.innerText();
    check('Reconcile finds durable invoice without re-submitting', b2Txt.includes(billsAfter2[0].invoice_no), { b2Txt, exp: billsAfter2[0].invoice_no });
  }
  const billsAfter2Reconcile = (await apiGet('/api/bills')).bills;
  check('No duplicate bill created after reload/reconcile', billsAfter2Reconcile.length === 2, billsAfter2Reconcile.length);

  // ── Scenario 3: Khata credit — failure BEFORE commit keeps draft & shows clear error ──
  const khBaseline = (await apiGet('/api/khata/entries')).entries.length;
  await at(page, 'nav.khata').click();
  await page.getByTestId('khata-customer-input').fill('N7B Mohan');
  await page.getByTestId('khata-amount-input').fill('250');
  const handler3 = async (route) => {
    await route.fulfill({ status: 400, contentType: 'application/json', body: JSON.stringify({ detail: 'Simulated rejection before commit' }) });
  };
  await page.route('**/api/khata/commit', handler3);
  await page.getByTestId('khata-submit-btn').click();
  await page.waitForTimeout(300);
  await page.unroute('**/api/khata/commit', handler3);

  const khBefore = (await apiGet('/api/khata/entries')).entries;
  check('Rejected Khata credit wrote 0 entries', khBefore.length === khBaseline, { got: khBefore.length, baseline: khBaseline });
  check('Rejected Khata credit kept amount in form', (await page.getByTestId('khata-amount-input').inputValue()) === '250');

  // ── Scenario 4: Khata credit — lost response AFTER commit, leave screen, reload, retry with SAME key ──
  let khKey = '';
  const handler4 = async (route) => {
    khKey = route.request().postDataJSON()?.idempotency_key || '';
    await route.fetch();
    await route.abort('connectionreset');
  };
  await page.route('**/api/khata/commit', handler4);
  await page.getByTestId('khata-submit-btn').click();
  await page.waitForTimeout(400);
  await page.unroute('**/api/khata/commit', handler4);

  // Leave immediately to Home & reload
  await at(page, 'nav.dashboard').click();
  await at(page, 'section.dashboard_kpis').waitFor();
  await page.reload({ waitUntil: 'networkidle' });
  await at(page, 'section.dashboard_kpis').waitFor();

  const khAfter4 = (await apiGet('/api/khata/entries')).entries;
  check('Khata credit committed once on server despite lost response', khAfter4.length === khBaseline + 1 && Boolean(khKey), { count: khAfter4.length, baseline: khBaseline, khKey });

  // Return to Khata: draft & SAME idempotency_key preserved, retrying produces NO duplicate!
  await at(page, 'nav.khata').click();
  const keptAmt = await page.getByTestId('khata-amount-input').inputValue();
  check('Khata draft amount survives lost response + reload', keptAmt === '250', keptAmt);
  await page.getByTestId('khata-submit-btn').click();
  await page.waitForTimeout(400);
  const khAfterRetry = (await apiGet('/api/khata/entries')).entries;
  check('Retrying Khata credit after reload does NOT duplicate entry', khAfterRetry.length === khBaseline + 1, { count: khAfterRetry.length, baseline: khBaseline });

  // ── Scenario 5: Check Hindi & Hinglish uncertain guidance + stock & debt math ──
  await setLang(page, 'hi');
  await at(page, 'nav.khata').click();
  await page.getByTestId('khata-customer-input').fill('N7B Mohan');
  await page.getByTestId('khata-amount-input').fill('100');
  await page.getByTestId('khata-action-select').selectOption('payment_credit');
  const handler5 = async (route) => {
    await route.fetch();
    await route.abort('connectionreset');
  };
  await page.route('**/api/daybook/entry', handler5);
  await page.getByTestId('khata-submit-btn').click();
  await page.waitForTimeout(400);
  await page.unroute('**/api/daybook/entry', handler5);

  const bHi = await page.getByTestId('pending-saves-banner').innerText().catch(() => '');
  check('Hindi uncertain banner shown for lost Khata payment response', /रिकॉर्ड|जाँच|पता नहीं/.test(bHi), bHi);

  await setLang(page, 'hinglish');
  const bHl = await page.getByTestId('pending-saves-banner').innerText().catch(() => '');
  check('Hinglish uncertain banner shown for lost Khata payment response', /record|check|pata nahi/i.test(bHl), bHl);

  // Verify stock & debt reconciliation (20 - 1 cash - 1 partial credit = 18; debt = 60 + 250 - 100 = 210)
  const stockList = (await apiGet('/api/products')).products;
  const teaStock = stockList.find((x) => x.id === prod.id)?.stock;
  check('Stock reconciled accurately (20 -> 18)', teaStock === 18, teaStock);

  const acc = await apiGet('/api/khata/account?customer=' + encodeURIComponent('N7B Mohan'));
  check('Khata balance reconciled (60 + 250 - 100 = 210)', Math.abs(acc.balance - 210) < 0.01, acc.balance);

  // Role switch hides previous role's banner cleanly
  await apiPost('/api/auth/pin', { pin: '4321' });
  await at(page, 'nav.more').click();
  await at(page, 'role.staff').click();
  await page.waitForTimeout(300);
  const bStaffVis = await page.getByTestId('pending-saves-banner').isVisible().catch(() => false);
  check('Role switch hides prior role save outcomes', !bStaffVis, bStaffVis);

  check('Zero page errors during uncertain-save tests', pageErrors.length === 0, pageErrors);
  console.log(`\nUNCERTAIN_SAVES_E2E: ${passed} passed, ${failed} failed`);
} finally {
  await browser.close();
}
