// Night 8: the presentation in docs/night8/DEMO.md, step by step, on the 90-day synthetic shop (E2E_SEED_DAYS=90).
// Any request that would leave this computer is blocked and fails the test. Prints how long the steps take without talking.
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const shots = process.env.E2E_SCREENSHOT_DIR;
const api = url.searchParams.get('api_base');
const headers = { 'X-Dukaan-Token': url.searchParams.get('launch_token'), 'Content-Type': 'application/json' };
const PIN = '4071';
let failed = 0;
const check = (name, ok, got) => {
  if (!ok) { failed += 1; process.exitCode = 1; }
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got: ${JSON.stringify(got)}`}`);
};
const get = async (p) => (await fetch(api + p, { headers })).json();
const post = async (p, body) => {
  const r = await fetch(api + p, { method: 'POST', headers, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(`${p} ${r.status} ${await r.text()}`);
  return r.json();
};
/** The books of the shop, read independently of the screens. */
const books = async () => {
  const [bills, entries, products] = [(await get('/api/bills')).bills, (await get('/api/khata/entries')).entries, (await get('/api/products')).products];
  return JSON.stringify({
    bills: bills.length, last: bills[0]?.invoice_no, sales: bills.reduce((n, b) => n + Math.round(b.total * 100), 0), khata: entries.length,
    dues: (await get('/api/khata/account?customer=Suresh%20Sharma')).balance, stock: products.map((p) => [p.product_name, p.stock]).sort(),
  });
};
for (const [product_name, unit_price] of [['Demo Soap', 30], ['Taaza Dahi 500ml', 28], ['Taaza Dahi 1L', 56]]) {
  await post('/api/products', { product_name, unit_price, unit: 'pcs', opening_stock: 50 });
}
for (const [name, mobile] of [['Ramesh Sharma', '9000000031'], ['Suresh Sharma', '9000000032']]) await post('/api/customers', { name, mobile, confirmed: true });
await post('/api/auth/pin', { pin: PIN });

const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1366, height: 768 }, reducedMotion: 'reduce' });
const outside = [];
await context.route('**/*', (r) => (new URL(r.request().url()).hostname === '127.0.0.1' || !r.request().url().startsWith('http') ? r.continue() : (outside.push(r.request().url()), r.abort())));
const page = await context.newPage();
page.setDefaultTimeout(12000);
const errors = [];
page.on('pageerror', (e) => errors.push(e.message));
const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
const tid = (id) => page.getByTestId(id);
const chat = () => tid('assistant-panel').innerText();
const ask = async (text) => {
  const routed = page.waitForResponse((r) => r.url().endsWith('/api/intent/route') && r.request().postDataJSON().text === text);
  await at('assistant.input').fill(text);
  await at('assistant.input').press('Enter');
  return (await routed).json();
};
const seen = async (name, read, pattern) => {
  let got = '';
  for (let n = 0; n < 60; n += 1) {
    got = await read();
    if (pattern.test(got)) return check(name, true);
    await page.waitForTimeout(100);
  }
  return check(name, false, got.slice(-300));
};

try {
  await page.goto(url.href);
  await at('nav.more').click();
  await at('lang.en').click();
  await page.keyboard.press('Escape');
  const started = Date.now();

  await at('nav.billing').click();
  await page.locator('[data-sarthi-id="assistant.toggle"], [data-agent-id="asistent-toggle"]').first().click();
  await at('mode.approve').click();
  await ask('2 Demo Soap bill mein daalo');
  await seen('1. Two soaps land on the bill', () => at('billing.total').innerText(), /60/);
  await ask('What did we sell today?');
  await seen('2. Today\'s sales are answered', chat, /Today[^\n]*₹/);
  check('2. The bill is still there', /60/.test(await at('billing.total').innerText()));
  await ask('2 Taaza Dahi bill mein daalo');
  await seen('3. It asks which size', chat, /500ml[\s\S]*1L/);
  await ask('Rehne do');
  await ask('Sharma ji ke 500 udhaar likho');
  await seen('4. It asks which Sharma', chat, /Ramesh Sharma[\s\S]*Suresh Sharma/);
  const picked = await ask('Suresh wala');
  await seen('5. The entry is for Suresh, ₹500', () => tid('sarthi-review-box').innerText().catch(() => ''), /Suresh[\s\S]*500/);
  if (failed) console.log('NOTE', picked.sub_intent, picked.message);
  const fixed = await ask('नहीं, साढ़े तीन सौ');
  if (fixed.sub_intent !== 'update_khata_draft') console.log('NOTE', fixed.sub_intent, fixed.message);
  await seen('5. The review shows Suresh and ₹350', () => tid('sarthi-review-box').innerText(), /Suresh[\s\S]*350/);
  await tid('sarthi-confirm-btn').click();
  await page.waitForFunction(() => !document.querySelector('[data-testid="sarthi-confirm-btn"]'));
  const mine = (await get('/api/khata/entries')).entries.filter((e) => e.customer === 'Suresh Sharma');
  check('5. One click saved one ₹350 entry', mine.length === 1 && mine[0].amount === 350, mine);
  await ask("What are tomorrow's expected sales?");
  await seen('6. The forecast gives a range, not one number', chat, /Expected sales[\s\S]*₹[\d,]+[\s\S]*(?:–|-|to)[\s\S]*₹[\d,]+/);
  await page.screenshot({ path: `${shots}/night8_demo_forecast.png` });

  // The books are backed up, then a mistake is made, then the owner goes back.
  const before = await books();
  await page.locator('[data-sarthi-id="assistant.toggle"], [data-agent-id="asistent-toggle"]').first().click().catch(() => undefined);
  await post('/api/backup');
  await post('/api/khata/commit', { customer: 'Suresh Sharma', item: 'Mistake', quantity: 1, action: 'udhaar_debit', amount: 9999, confirmed: true });
  check('7. A wrong entry is in the books', (await books()) !== before);
  await at('billing.clear').click().catch(() => undefined);
  await at('nav.more').click();
  await at('nav.settings').click();
  await tid('restore-open').click();
  await tid('restore-choose').first().click();
  await tid('restore-preview').waitFor();
  await page.screenshot({ path: `${shots}/night8_demo_restore.png` });
  await tid('restore-agree').check();
  await tid('restore-pin').fill(PIN);
  await tid('restore-commit').click();
  await tid('restored-notice').waitFor({ timeout: 25000 });
  check('8. After the restore every balance, bill, number and stock is as it was', (await books()) === before, { before, after: await books() });
  console.log(`Steps took ${Math.round((Date.now() - started) / 1000)} s without talking`);
  check('Nothing tried to leave this computer', outside.length === 0, outside);
  check('No page errors', errors.length === 0, errors);
} finally {
  await browser.close();
}
console.log(`\nNIGHT8_DEMO_E2E: ${failed ? `${failed} FAILED` : 'all passed'}`);
