// Billing in a real browser: names, totals, stock, khata and voice fill. Run: python scripts/run_playwright_e2e.py billing_e2e.mjs
import fs from 'node:fs';
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const api = url.searchParams.get('api_base');
const token = url.searchParams.get('launch_token');
const dir = process.env.E2E_SCREENSHOT_DIR;
fs.mkdirSync(dir, { recursive: true });

const call = async (method, path, body) => {
  const r = await fetch(api + path, { method, headers: { 'Content-Type': 'application/json', 'X-Dukaan-Token': token }, body: body && JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw new Error(`${path}: ${JSON.stringify(j)}`);
  return j;
};
const check = (name, ok, got) => {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : '  got: ' + JSON.stringify(got)}`);
  if (!ok) process.exitCode = 1;
};

await call('POST', '/api/products', { product_name: 'Amul Butter 500g', unit_price: 280, cost_price: 250, mrp: 285, opening_stock: 10, category: 'Dairy' });
await call('POST', '/api/products', { product_name: 'Cotton Kurta M', unit_price: 650, opening_stock: 3, category: 'Clothing' });

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
const errors = [];
page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
page.on('pageerror', (e) => errors.push(String(e)));
try {
  await page.goto(url.href, { waitUntil: 'networkidle' });
  await page.waitForSelector('text=Engine Online');
  await page.locator('[data-agent-id="nav-billing"]').click();
  const pos = page.locator('[data-sarthi-id="billing.pos"]');
  const card = pos.locator('button', { hasText: 'Amul Butter 500g' });
  await card.waitFor({ timeout: 8000 });
  check('product names show on the cards', (await card.innerText()).includes('Stock: 10'), await card.innerText());

  await card.click();
  await card.click();
  await pos.locator('select').selectOption('udhaar');
  await page.locator('[data-sarthi-id="billing.save"]').click();
  await page.waitForSelector('text=Udhaar needs a customer name');
  check('udhaar without a name is refused', (await call('GET', '/api/bills')).bills.length === 0);

  await pos.locator('input[list="billing-customers-list"]').fill('Ramesh');
  await page.locator('[data-sarthi-id="billing.save"]').click();
  await page.waitForSelector('text=save ho gaya');
  await page.waitForFunction(() => document.body.innerText.includes('Stock: 8'));
  const text = await pos.innerText();
  check('no NaN anywhere on the screen', !text.includes('NaN'), text.match(/.*NaN.*/)?.[0]);
  check('recent bill shows the real total', /Ramesh[\s\S]*₹560\.00/.test(text), text.slice(-300));
  check('next customer starts as Walk-in, cash', (await pos.locator('input[list="billing-customers-list"]').inputValue()) === 'Walk-in' && (await pos.locator('select').inputValue()) === 'cash');
  const bal = (await call('GET', '/api/khata/balances')).balances;
  check('khata got the udhaar once', bal.length === 1 && bal[0].balance === 560, bal);

  await page.evaluate(() => window.dispatchEvent(new CustomEvent('sarthi:bill-prefill', { detail: { text: '2 Amul Butter 500g ka bill banao' } })));
  await page.waitForSelector('text=Bill cart pre-filled');
  const cart = await pos.locator('table').first().innerText();
  check('spoken bill fills name, quantity and rate', cart.includes('Amul Butter 500g') && cart.includes('₹560.00'), cart);
  await page.screenshot({ path: `${dir}/billing.png` });

  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${dir}/home.png` });
  const home = await page.locator('body').innerText();
  check('home shows the real sale', home.includes('560'), home.slice(0, 600));
  check('home has no NaN or undefined', !/NaN|undefined/.test(home));
  // One 400 is expected: the udhaar refusal above.
  check('no unexpected browser errors', errors.filter((e) => !e.includes('400 (Bad Request)')).length === 0 && errors.length === 1, errors);
} catch (e) {
  await page.screenshot({ path: `${dir}/fail.png` });
  console.log('FAIL', e.message, errors);
  process.exitCode = 1;
} finally {
  await browser.close();
}
