// Night 8: unfamiliar Hindi, Hinglish and English sentences, judged by what the open form holds. Synthetic shop, no model, no microphone.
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
for (const [product_name, unit, unit_price] of [['Onion', 'kg', 40], ['Paneer', 'kg', 360], ['Lux Soap', 'piece', 35], ['Eggs', 'piece', 7], ['Surf Excel 1kg', 'packet', 140], ['Surf Excel 500g', 'packet', 72]]) {
  await post('/api/products', { product_name, unit, unit_price, opening_stock: 100 });
}
await post('/api/customers', { name: 'Meena', mobile: '9000000021', confirmed: true });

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
const bill = () => page.evaluate(() => JSON.parse(localStorage.getItem('dukaan.bill.v2') || '{"lines":[]}').lines.map((l) => `${l.product_name}=${Number(l.quantity)}`).join());
/** The form reaches this state, or the check fails showing what it held instead. */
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
  await at('nav.billing').click();
  await page.locator('[data-sarthi-id="assistant.toggle"], [data-agent-id="asistent-toggle"]').first().click();
  await at('mode.approve').click();

  await ask('आधा किलो पनीर और तीन लक्स साबुन बिल में डालो');
  await holds('Hindi names and half a kilo reach the bill', bill, 'Paneer=0.5,Lux Soap=3');
  await ask('एक दर्जन अंडे भी जोड़ दो');
  await holds('"Also a dozen eggs" is added and the rest stays', bill, 'Paneer=0.5,Lux Soap=3,Eggs=12');
  await ask('दूसरे को पांच कर दो');
  await holds('"Make the second one five" changes only that line', bill, 'Paneer=0.5,Lux Soap=5,Eggs=12');
  await ask('आज की बिक्री कितनी हुई');
  await holds('A question in between keeps the bill', bill, 'Paneer=0.5,Lux Soap=5,Eggs=12');
  await ask('पनीर हटा दो');
  await holds('"Take the paneer off" removes that line', bill, 'Lux Soap=5,Eggs=12');
  const which = await ask('सर्फ एक्सेल का एक पैकेट बिल में डालो');
  check('Two sizes are asked, not guessed', which.clarification_options?.length === 2 && (await bill()) === 'Lux Soap=5,Eggs=12', which.message);
  await page.screenshot({ path: `${shots}/night8_language_bill_hi.png` });
  await ask('रहने दो');
  await holds('"Leave it" drops the question and keeps the bill', bill, 'Lux Soap=5,Eggs=12');
  await ask('200 ka pyaaz bill mein daalo');
  await holds('₹200 of onion is 5 kg, not 200 kg', bill, 'Lux Soap=5,Eggs=12,Onion=5');

  const amount = () => page.getByTestId('khata-amount-input').inputValue().catch(() => '');
  await ask('Meena ka sava do sau udhaar likho');
  await holds('"Sava do sau" is ₹225', amount, '225');
  await ask('नहीं, साढ़े तीन सौ');
  await holds('"No, saadhe teen sau" corrects it to ₹350', amount, '350');
  await ask('doosra wala 3 kar do');
  await holds('Words about a bill line leave the khata amount alone', amount, '350');
  await ask('Meena ne 500 nahi diye');
  await holds('"Did not pay 500" writes nothing', amount, '350');
  await page.screenshot({ path: `${shots}/night8_language_khata_hi.png` });
  check('No sentence saved anything', (await saved()) === 0, await saved());
  check('No page errors', errors.length === 0, errors);
} finally {
  await browser.close();
}
console.log(`\nNIGHT8_LANGUAGE_E2E: ${failed ? `${failed} FAILED` : 'all passed'}`);
