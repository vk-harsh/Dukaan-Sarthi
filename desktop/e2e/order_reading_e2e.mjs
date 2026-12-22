// An order with one unknown item, up to the bill that is saved by hand.
//   1. The known items are kept while one question asks about the rest. No bill opens before it is answered.
//   2. "Add them too": the unknown item has no price and the unclear one no quantity, and the bill cannot be saved like that.
//   3. "Make the bill without them": only the known items, and the answer still names what was left out.
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const api = url.searchParams.get('api_base');
const headers = { 'X-Dukaan-Token': url.searchParams.get('launch_token'), 'Content-Type': 'application/json' };
const call = async (method, path, body) => {
  const r = await fetch(api + path, { method, headers, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${path} ${r.status} ${await r.text()}`);
  return r.json();
};
let passed = 0, failed = 0;
const check = (name, ok, got) => {
  if (ok) passed += 1;
  else { failed += 1; process.exitCode = 1; }
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got: ${JSON.stringify(got)}`}`);
};
setTimeout(() => { console.log('FAIL  the run did not finish in 60 s'); process.exit(1); }, 60000).unref();

for (const [product_name, unit, unit_price] of [['Onion', 'kg', 40], ['Sugar', 'kg', 44], ['Paneer', 'kg', 400]]) {
  await call('POST', '/api/products', { product_name, unit, unit_price, opening_stock: 100 });
}

const browser = await chromium.launch({ headless: true });
try {
  const page = await (await browser.newContext({ viewport: { width: 1366, height: 768 }, reducedMotion: 'reduce' })).newPage();
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
  const panel = page.getByTestId('assistant-panel');
  const ask = async (text) => {
    if (!(await panel.isVisible())) await at('assistant.open').click();
    await panel.waitFor();
    const routed = page.waitForResponse((r) => r.url().endsWith('/api/intent/route') && r.request().postDataJSON().text === text);
    await at('assistant.input').fill(text);
    await at('assistant.input').press('Enter');
    return (await routed).json();
  };
  const lines = () => page.evaluate(() => [...document.querySelectorAll('[data-sarthi-id="billing.line"]')].map((li) => ({
    name: li.innerText.split('\n')[0],
    quantity: li.querySelector('[data-sarthi-id="billing.line_quantity"]')?.value,
    rate: li.querySelector('[data-sarthi-id="billing.line_rate"]')?.value,
  })));
  const bills = async () => (await call('GET', '/api/bills')).bills.length;
  const closePanel = async () => { if (await panel.isVisible()) await at('assistant.close').click(); };  // it covers the bill's buttons
  const settle = () => page.waitForTimeout(500);

  await page.goto(url.href, { waitUntil: 'networkidle' });
  if (!(await panel.isVisible())) await at('assistant.open').click();
  await at('mode.approve').click();

  // 1
  const order = 'Bill banao: bhaiya 2 kilo onion, 3 packet sabudana, 2 packet sugar, 1 kilo paneer bhej do';
  const asked = await ask(order);
  await settle();
  check('The known items and the open ones are both named', /2 x Onion.*1 x Paneer.*Sabudana.*Sugar/.test(asked.message), asked.message);
  check('No bill opens before the answer', !asked.ui_plan && (await lines()).length === 0, await lines());

  // 2
  await page.getByTestId('clarify-opt-2').click();
  await at('billing.line').nth(3).waitFor();
  await settle();
  const filled = await lines();
  check('All four lines are on the bill, in order', filled.map((l) => l.name.toLowerCase()).join() === 'onion,sabudana,sugar,paneer', filled);
  check('The unknown item has no price and the unclear one no quantity', filled[1]?.rate === '' && filled[1]?.quantity === '3' && filled[2]?.quantity === '' && filled[2]?.rate === '44', filled);
  const confirm = page.getByTestId('sarthi-confirm-btn');
  check('The review cannot be approved', !(await confirm.isVisible()) || (await confirm.isDisabled()));
  if (await page.getByTestId('sarthi-cancel-btn').isVisible()) await page.getByTestId('sarthi-cancel-btn').click();
  await closePanel();
  await at('billing.save').click();
  await settle();
  check('The bill cannot be saved by hand either', (await bills()) === 0);
  await at('billing.clear').click();

  // 3
  await ask(order);
  await page.getByTestId('clarify-opt-1').click();
  await at('billing.line').nth(1).waitFor();
  await settle();
  const known = await lines();
  check('Only the known items are on the bill', known.map((l) => `${l.name.toLowerCase()} ${l.quantity}`).join() === 'onion 2,paneer 1', known);
  check('The answer still names what was left out', /Sabudana/.test((await panel.innerText()).split('\n').slice(-12).join(' ')) || /Sabudana/.test(await page.locator('body').innerText()));
  check('Nothing is saved without a click', (await bills()) === 0);
  if (await page.getByTestId('sarthi-cancel-btn').isVisible()) await page.getByTestId('sarthi-cancel-btn').click();
  await closePanel();
  await at('billing.save').click();
  await settle();
  const saved = (await call('GET', '/api/bills')).bills;
  check('Saved by hand once, for ₹480', saved.length === 1 && Number(saved[0].total ?? saved[0].total_amount) === 480, saved);

  check('No page errors', errors.length === 0, errors);
  console.log(`\nORDER_READING_E2E: ${passed} passed, ${failed} failed`);
} finally {
  await browser.close();
}
