// Night 9B: credit entries in everyday Hindi and Hinglish, judged by what the live khata form holds.
// A question keeps the amount, a choice by "pehli wali", a credit/debit switch, a correction after a question in between,
// a sentence that forbids itself, a slow reply stopped with Esc twice, and focus staying in the message box.
// Synthetic shop, no model, no microphone, nothing saved.
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const shots = process.env.E2E_SCREENSHOT_DIR;
const api = url.searchParams.get('api_base');
const headers = { 'X-Dukaan-Token': url.searchParams.get('launch_token'), 'Content-Type': 'application/json' };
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
for (const [name, mobile] of [['Meena Gupta', '9000000031'], ['Meena Sharma', '9000000032'], ['Lakshmi', '9000000033'], ['Farooq', '9000000034']]) {
  await post('/api/customers', { name, mobile, confirmed: true });
}
await post('/api/products', { product_name: 'Amul Milk 1L', unit: 'packet', unit_price: 58, opening_stock: 50 });
await post('/api/products', { product_name: 'Amul Milk 500ml', unit: 'packet', unit_price: 30, opening_stock: 50 });

const browser = await chromium.launch();
const page = await (await browser.newContext({ viewport: { width: 1366, height: 768 }, reducedMotion: 'reduce' })).newPage();
page.setDefaultTimeout(10000);
const errors = [];
page.on('pageerror', (e) => errors.push(e.message));
const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
const ask = async (text) => {
  const routed = page.waitForResponse((r) => r.url().endsWith('/api/intent/route') && r.request().postDataJSON().text === text);
  await at('assistant.input').fill(text);
  await at('assistant.input').press('Enter');
  return (await routed).json();
};
const field = (id) => () => page.getByTestId(id).inputValue().catch(() => '');
const amount = field('khata-amount-input');
const customer = field('khata-customer-input');
const kind = field('khata-action-select');
const bill = () => page.evaluate(() => JSON.parse(localStorage.getItem('dukaan.bill.v2') || '{"lines":[]}').lines.map((l) => `${l.product_name}=${Number(l.quantity)}`).join());
const holds = async (name, read, want) => {
  let got;
  for (let n = 0; n < 50; n += 1) {
    got = await read();
    if (got === want) return check(name, true);
    await page.waitForTimeout(100);
  }
  return check(name, false, got);
};
const saved = async () => (await get('/api/bills')).bills.length + (await get('/api/khata/entries')).entries.length;

try {
  await page.goto(url.href);
  await at('nav.more').click();
  await at('lang.hi').click();
  await page.keyboard.press('Escape');
  await at('nav.khata').click();
  await page.locator('[data-sarthi-id="assistant.toggle"], [data-agent-id="asistent-toggle"]').first().click();
  await at('mode.approve').click();

  const which = await ask('Meena ke 450 udhaar likho');
  check('Two Meenas are asked, with the amount in the question', which.clarification_options?.length === 2 && which.message.includes('450'), which.message);
  check('Nothing is in the form while asking', (await amount()) === '', await amount());
  await ask('pehli wali');
  await holds('"Pehli wali" picks the first Meena', customer, 'Meena Gupta');
  await holds('The amount said before the question is kept', amount, '450');
  await holds('It is credit given (udhaar)', kind, 'udhaar_debit');
  await ask('udhaar nahi, jama');
  await holds('"Udhaar nahi, jama" switches it to a payment', kind, 'payment_credit');
  await holds('The switch leaves the name alone', customer, 'Meena Gupta');
  await ask('sabka kitna udhaar baaki hai?');
  await ask('theek hai, 500 kar do');
  await holds('After a question in between, "theek hai, 500 kar do" changes the amount', amount, '500');
  const focused = await page.evaluate(() => document.activeElement?.getAttribute('data-sarthi-id'));
  check('Focus stays in the message box', focused === 'assistant.input', focused);
  await page.screenshot({ path: `${shots}/night9b_khata_hi.png` });

  const forbidden = await ask('Lakshmi ko 300 udhaar likho, nahi, mat likho');
  check('A sentence that forbids itself drafts nothing', forbidden.cancelled === true && (await amount()) === '500', [forbidden.sub_intent, await amount()]);
  const bad = await ask('Farooq ke 0 rupaye udhaar likho');
  check('A zero amount is asked again', bad.execution_status === 'needs_clarification' && (await amount()) === '500', [bad.message, await amount()]);

  // A slow reply, stopped with Esc twice: when it arrives late it must not fill the form.
  let release;
  const gate = new Promise((r) => { release = r; });
  await page.route('**/api/intent/route', async (route) => {
    if (route.request().postDataJSON().text === 'Farooq ke 700 udhaar likho') await gate;
    await route.continue();
  });
  await at('assistant.input').fill('Farooq ke 700 udhaar likho');
  await at('assistant.input').press('Enter');
  await page.waitForTimeout(300);
  await page.keyboard.press('Escape');
  await page.keyboard.press('Escape');
  await holds('Esc twice says it stopped', async () => ((await page.locator('body').innerText()).includes('रोक दिया') ? 'stopped' : 'not stopped'), 'stopped');
  const late = page.waitForResponse((r) => r.url().endsWith('/api/intent/route'));
  release();
  await late;
  await page.waitForTimeout(800);
  check('A reply that arrives after Stop changes nothing', (await amount()) === '500' && (await customer()) === 'Meena Gupta', [await customer(), await amount()]);
  await page.unroute('**/api/intent/route');
  const after = await ask('aaj ki bikri kitni hui?');
  check('Sarthi answers again after Stop', after.execution_status === 'succeeded', after.execution_status);

  await at('nav.billing').click();
  await ask('एक लीटर वाला अमूल दूध बिल में डालो');
  await holds('"Ek litre wala" picks the 1 L pack, one of it', bill, 'Amul Milk 1L=1');
  check('No sentence saved anything', (await saved()) === 0, await saved());
  check('No page errors', errors.length === 0, errors);
} finally {
  await browser.close();
}
console.log(`\nNIGHT9B_E2E: ${failed ? `${failed} FAILED` : 'all passed'}`);
