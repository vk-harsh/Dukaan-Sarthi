// Night 10: one Hindi khata entry from the first sentence to the reloaded record, and what a change of person leaves behind.
//   1. "मीना के 450 उधार लिखो" → "नहीं, 350" → "दूसरी वाली" → review → save by hand → reload: that Meena, ₹350, once.
//   2. A spoken-style yes writes nothing. Only the button does.
//   3. The owner's profit answer is gone when staff take over, also when the answer arrives late.
//   4. Stop drops an answer that is still on its way.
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
setTimeout(() => { console.log('FAIL  the run did not finish in 75 s'); process.exit(1); }, 75000).unref();

for (const [name, mobile] of [['Meena Gupta', '9000000031'], ['Meena Sharma', '9000000032'], ['Lakshmi', '9000000033']]) {
  await call('POST', '/api/customers', { name, mobile, confirmed: true });
}
await call('POST', '/api/products', { product_name: 'N10 Tea', unit_price: 50, cost_price: 30, opening_stock: 20 });
await call('POST', '/api/bills/commit', { customer_name: 'Walk-in', payment_mode: 'cash', confirmed: true, items: [{ product_name: 'N10 Tea', quantity: 3, unit_price: 50 }] });
await call('POST', '/api/auth/pin', { pin: '4321' });

const browser = await chromium.launch({ headless: true });
try {
  const page = await (await browser.newContext({ viewport: { width: 1366, height: 768 }, reducedMotion: 'reduce' })).newPage();
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
  const panel = page.getByTestId('assistant-panel');
  const openPanel = async () => { if (!(await panel.isVisible())) await at('assistant.open').click(); await panel.waitFor(); };
  const ask = async (text) => {
    await openPanel();
    const routed = page.waitForResponse((r) => r.url().endsWith('/api/intent/route') && r.request().postDataJSON().text === text);
    await at('assistant.input').fill(text);
    await at('assistant.input').press('Enter');
    return (await routed).json();
  };
  const language = async (code) => {
    await at('nav.more').click();
    await at(`lang.${code}`).click();
    await page.keyboard.press('Escape');
  };
  const role = async (which) => {
    await at('nav.more').click();
    await at(`role.${which}`).click();
    if (which === 'owner') {
      await at('pin.value').fill('4321');
      await at('pin.save').click();
    }
    await page.locator(`[data-testid="role-badge"]:has-text("${which === 'staff' ? 'Staff' : 'Maalik'}")`).waitFor();
    await page.keyboard.press('Escape');
  };
  const entries = async () => (await call('GET', '/api/khata/entries')).entries;

  await page.goto(url.href, { waitUntil: 'networkidle' });
  await language('hi');

  // 1 and 2
  await openPanel();
  await at('mode.approve').click();
  await ask('मीना के 450 उधार लिखो');
  const asked = await ask('नहीं, 350');
  const second = String(asked.clarification_options[1].payload?.customer_name ?? asked.clarification_options[1].label).replace(/\s*\(.*$/, '');
  check('The new amount is taken and the name is still asked', asked.message.includes('350') && asked.clarification_options.length >= 2, asked.message);
  await ask('दूसरी वाली');
  const review = page.getByTestId('sarthi-confirm-btn');
  await review.and(page.locator(':enabled')).waitFor();
  const form = async () => [await page.getByTestId('khata-customer-input').inputValue(), Number(await page.getByTestId('khata-amount-input').inputValue())];
  check('The form holds the second Meena and ₹350', JSON.stringify(await form()) === JSON.stringify([second, 350]), [await form(), second]);
  check('Nothing is written before the button', (await entries()).length === 0);
  await ask('हाँ');
  await page.waitForTimeout(400);
  check('A yes in words writes nothing', (await entries()).length === 0, await entries());
  if (await review.count() && await review.isEnabled()) await review.click();
  else await page.getByTestId('khata-submit-btn').click();
  for (let n = 0; n < 40 && !(await entries()).length; n += 1) await page.waitForTimeout(100);
  await page.reload({ waitUntil: 'networkidle' });
  const saved = await entries();
  check('After a reload there is one entry: that Meena, ₹350, udhaar', saved.length === 1 && saved[0].customer === second && saved[0].amount === 350 && saved[0].action === 'udhaar_debit', saved);
  const other = second === 'Meena Gupta' ? 'Meena Sharma' : 'Meena Gupta';
  check('The other Meena owes nothing', ((await call('GET', `/api/khata/account?customer=${encodeURIComponent(other)}`)).balance ?? 0) === 0);

  // How it was paid reaches the form
  await language('hinglish');
  await ask('Lakshmi ne UPI se 80 diye');
  await page.waitForFunction(() => document.querySelector('[data-testid="khata-customer-input"]')?.value === 'Lakshmi');
  const paid = await page.locator('main select').evaluateAll((all) => all.map((s) => s.value));
  check('A UPI payment opens the form on UPI, not cash', paid.includes('upi'), paid);
  await ask('cancel that');

  // 3
  const profit = await ask('aaj ka munafa kitna hua');
  check('The owner sees the profit', profit.tool_name === 'get_owner_profit' && (await panel.innerText()).includes(profit.message.slice(0, 25)), profit.message);
  await role('staff');
  await openPanel();
  check('Staff do not see the owner’s earlier profit answer', !(await panel.innerText()).includes(profit.message.slice(0, 25)), (await panel.innerText()).slice(0, 400));
  await role('owner');
  await openPanel();

  let release;
  const held = new Promise((r) => { release = r; });
  const hold = async (route) => { const response = await route.fetch(); await held; await route.fulfill({ response }); };
  await page.route('**/api/intent/route', hold);
  await at('assistant.input').fill('aaj ka munafa batao');
  await at('assistant.input').press('Enter');
  await page.waitForTimeout(300);
  await role('staff');
  await openPanel();
  release();
  await page.waitForTimeout(700);
  check('An owner answer that arrives late is not shown to staff', !/munafa|profit/i.test((await panel.innerText()).replace(/aaj ka munafa batao/g, '')) && !(await panel.innerText()).includes(profit.message.slice(0, 25)), (await panel.innerText()).slice(0, 400));
  await page.unroute('**/api/intent/route', hold);
  await role('owner');

  // 4
  await openPanel();
  let release2;
  const held2 = new Promise((r) => { release2 = r; });
  const hold2 = async (route) => { const response = await route.fetch(); await held2; await route.fulfill({ response }); };
  await page.route('**/api/intent/route', hold2);
  await at('assistant.input').fill('Lakshmi ke 90 udhaar likho');
  await at('assistant.input').press('Enter');
  await page.waitForTimeout(300);
  await page.getByTestId('assistant-stop-btn').click();
  release2();
  await page.waitForTimeout(700);
  check('Stop drops the draft that was on its way', (await page.getByTestId('sarthi-confirm-btn').count()) === 0
    && !(await page.getByTestId('khata-amount-input').inputValue().catch(() => '')).includes('90'));
  check('Still one entry in the khata', (await entries()).length === 1);
  check('No page errors', errors.length === 0, errors);
  console.log(`\nNIGHT10_ASSISTANT_E2E: ${passed} passed, ${failed} failed`);
} finally {
  await browser.close();
}
