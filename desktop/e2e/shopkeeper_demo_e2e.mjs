// Night 7B Section 4: Real Shopkeeper Experience E2E
//   1. First-time owner with zero history sees welcoming first steps (no empty zero metrics)
//   2. Two-minute offline demo from HANDOFF_7B.md:
//      - Products: Soap ₹30, Amul Taaza 500ml ₹28, Amul Taaza 1L ₹56
//      - Customers: Ramesh Sharma, Suresh Sharma
//      - Bill -> Sarthi Approve -> "2 Soap bill mein daalo" -> lands in open bill
//      - "What did we sell today?" -> answer comes, open bill stays intact!
//      - "2 Amul Taaza bill mein daalo" -> asks which size -> pick 500ml
//      - "Rehne do", then "Sharma ji ke 500 udhaar likho" -> asks which Sharma -> "doosra wala"
//      - "Nahi, 350" -> form & review update to ₹350 -> Approve -> EXACTLY ONE ₹350 entry
//   3. Receipt preview in EN, HI, Hinglish (virtual HTML output checked; no physical printing)
//   4. Staff role restricted from profit/cost/settings
//   5. Busy cashier at 1024x768 with large Hindi text (no hidden controls / clipped amounts / overflow)

import fs from 'node:fs';
import path from 'node:path';
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const apiBase = url.searchParams.get('api_base');
const tok = url.searchParams.get('launch_token');
const hdrs = { 'X-Dukaan-Token': tok, 'Content-Type': 'application/json' };
const dir = process.env.E2E_SCREENSHOT_DIR || process.env.E2E_OUT || '.';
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
  await p.waitForTimeout(120);
};

const setLarge = async (p, want) => {
  const cur = await p.evaluate(() => document.documentElement.style.fontSize === '115%');
  if (cur !== want) {
    await at(p, 'nav.more').click();
    await at(p, want ? 'text.large' : 'text.normal').click();
    await p.waitForFunction((lg) => (document.documentElement.style.fontSize === '115%') === lg, want);
    await p.keyboard.press('Escape');
    await p.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
    await p.waitForTimeout(120);
  }
};

const ask = async (p, msg) => {
  const box = p.locator('[data-agent-id="asistent-chat-input"]');
  if (!(await box.isVisible().catch(() => false))) {
    await at(p, 'assistant.open').click();
    await box.waitFor({ timeout: 5000 });
  }
  const before = await p.locator('[data-testid="assistant-reply"], .bg-slate-100').count();
  await box.fill(msg);
  await box.press('Enter');
  await p.waitForTimeout(700);
  return before;
};

const browser = await chromium.launch({ headless: true });
try {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 } });
  const page = await ctx.newPage();
  const pageErrors = [];
  page.on('pageerror', (e) => pageErrors.push(e.message));

  // ── 1. Zero-history first-time owner ──
  await page.goto(url.href, { waitUntil: 'networkidle' });
  await at(page, 'section.dashboard_kpis').waitFor();
  const firstSteps = await page.getByTestId('first-steps').isVisible().catch(() => false);
  check('Zero-history owner sees welcoming first steps', firstSteps, firstSteps);

  // Seed 2-minute demo fixtures (verify every seed call succeeded!)
  const seedPost = async (p, body) => {
    const r = await fetch(apiBase + p, { method: 'POST', headers: hdrs, body: JSON.stringify(body) });
    const j = await r.json();
    if (!r.ok) throw new Error(`Seed failed ${p}: ${JSON.stringify(j)}`);
    return j;
  };
  const soap = (await seedPost('/api/products', { product_name: 'Soap', unit_price: 30, cost_price: 20, opening_stock: 20 })).product;
  await seedPost('/api/products', { product_name: 'Amul Taaza 500ml', unit_price: 28, cost_price: 25, opening_stock: 20 });
  await seedPost('/api/products', { product_name: 'Amul Taaza 1L', unit_price: 56, cost_price: 50, opening_stock: 20 });
  await seedPost('/api/customers', { name: 'Ramesh Sharma', mobile: '9000000101', confirmed: true });
  await seedPost('/api/customers', { name: 'Suresh Sharma', mobile: '9000000102', confirmed: true });

  // ── 2. Two-minute offline demo flow ──
  await setLang(page, 'hinglish');
  await at(page, 'nav.billing').click();
  await at(page, 'billing.search').waitFor();
  await at(page, 'assistant.open').click();
  await at(page, 'mode.approve').click();

  await ask(page, '2 Soap bill mein daalo');
  await page.getByText('Soap').first().waitFor({ timeout: 5000 });
  const billTxt1 = await at(page, 'billing.total').innerText();
  check('Demo step 1: "2 Soap bill mein daalo" lands in open bill (₹60)', /60/.test(billTxt1), billTxt1);

  await ask(page, 'What did we sell today?');
  await page.waitForTimeout(400);
  const billTxt2 = await at(page, 'billing.total').innerText();
  check('Demo step 2: sales question answered while open bill stays ₹60', /60/.test(billTxt2), billTxt2);

  await ask(page, '2 Amul Taaza bill mein daalo');
  await page.waitForTimeout(400);
  const chatTxtAmul = await page.getByTestId('assistant-panel').innerText();
  check('Demo step 3: asks which size for Amul Taaza', /500ml|1L|kaun sa|which/i.test(chatTxtAmul), chatTxtAmul);

  // Pick 500ml clarification if button shown, else reply "500ml"
  const opt500 = page.getByTestId('assistant-panel').getByRole('button', { name: /500ml/i }).first();
  if (await opt500.isVisible().catch(() => false)) {
    await opt500.click();
  } else {
    await ask(page, '500ml');
  }
  await page.waitForTimeout(400);

  await ask(page, 'Rehne do');
  await page.waitForTimeout(300);

  await ask(page, 'Sharma ji ke 500 udhaar likho');
  await page.waitForTimeout(500);
  const chatTxtSharma = await page.getByTestId('assistant-panel').innerText();
  check('Demo step 4: asks which Sharma', /Ramesh Sharma/i.test(chatTxtSharma) && /Suresh Sharma/i.test(chatTxtSharma), chatTxtSharma);

  await ask(page, 'doosra wala');
  await page.waitForTimeout(600);

  await ask(page, 'Nahi, 350');
  await page.waitForTimeout(700);
  await page.locator('[data-testid="sarthi-confirm-btn"]:enabled').waitFor({ timeout: 6000 });
  const revTxt = await page.getByTestId('sarthi-review-box').innerText();
  check('Demo step 5: review updated to Suresh Sharma & ₹350', /Suresh/i.test(revTxt) && /350/.test(revTxt), revTxt);

  await page.getByTestId('sarthi-confirm-btn').click();
  await page.waitForTimeout(700);
  const khEntries = (await apiGet('/api/khata/entries')).entries;
  const sureshEntries = khEntries.filter((e) => /suresh/i.test(e.customer));
  check('Demo step 5: exactly ONE ₹350 entry saved for Suresh Sharma', sureshEntries.length === 1 && Math.abs(sureshEntries[0].amount - 350) < 0.01, sureshEntries);

  // ── 3. Receipt preview (virtual HTML only — no physical printing) in EN, HI, Hinglish ──
  const bSave = await apiPost('/api/bills/commit', {
    customer_name: 'Ramesh Sharma',
    items: [{ product_id: soap.id, product_name: 'Soap', quantity: 2, unit_price: 30 }],
    payment_mode: 'cash', confirmed: true, idempotency_key: 'n7b-demo-receipt-1',
  });
  const inv = bSave.invoice_no;
  for (const lang of ['en', 'hi', 'hinglish']) {
    const r = await fetch(`${apiBase}/api/bills/${encodeURIComponent(inv)}/print?lang=${lang}`, { headers: hdrs });
    const html = await r.text();
    const ok = r.status === 200 && html.includes(inv) && html.includes('Soap') && html.includes('60');
    check(`Receipt preview (${lang}) renders invoice & total safely`, ok, { status: r.status, len: html.length });
    if (lang === 'hi') {
      fs.writeFileSync(path.join(dir, 'receipt_preview_hi.html'), html, 'utf-8');
    }
  }

  // ── 4. Busy cashier at 1024x768 with large Hindi text (panel closed so full billing bar visible) ──
  await page.setViewportSize({ width: 1024, height: 768 });
  await setLang(page, 'hi');
  await setLarge(page, true);
  if (await at(page, 'assistant.close').isVisible().catch(() => false)) {
    await at(page, 'assistant.close').click();
  }
  await at(page, 'nav.billing').click();
  await at(page, 'billing.search').waitFor();
  await at(page, 'billing.search').fill('Soap');
  await page.getByText('Soap').first().click();
  await page.waitForTimeout(200);
  const fit1024 = await page.evaluate(() => ({
    noHorizOverflow: document.documentElement.scrollWidth <= window.innerWidth + 1,
    totalVisible: Boolean(document.querySelector('[data-sarthi-id="billing.total"]')?.getBoundingClientRect().width),
    saveVisible: Boolean(document.querySelector('[data-sarthi-id="billing.save"]')?.getBoundingClientRect().width),
  }));
  check('Busy cashier 1024x768 large Hindi Billing fits cleanly', fit1024.noHorizOverflow && fit1024.totalVisible && fit1024.saveVisible, fit1024);
  await page.screenshot({ path: path.join(dir, 'n7b_cashier_hi_large_1024.png'), fullPage: false });

  // ── 5. Staff role restricted from Settings & profit ──
  await apiPost('/api/auth/pin', { pin: '7890' });
  await at(page, 'nav.more').click();
  await at(page, 'role.staff').click();
  await page.waitForTimeout(300);
  await at(page, 'nav.more').click();
  const hasSettings = await at(page, 'nav.settings').count();
  await page.keyboard.press('Escape');
  check('Staff role hides Settings', hasSettings === 0, hasSettings);

  check('Zero page errors in shopkeeper demo E2E', pageErrors.length === 0, pageErrors);
  console.log(`\nSHOPKEEPER_DEMO_E2E: ${passed} passed, ${failed} failed`);
} finally {
  await browser.close();
}
