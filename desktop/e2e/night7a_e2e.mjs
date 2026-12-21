// Night 7A: Sarthi on an open bill or khata entry. Synthetic shop, no model, no microphone.
//  1. Spoken items are added to the cashier's bill; questions are answered without leaving it
//  2. Exact product wins, two sizes are asked, an unknown item cannot be approved
//  3. Corrections change the open form and its review; nothing is saved by a sentence
//  4. A late reply never acts over a newer sentence
//  5. A lost reply cannot swallow the next khata entry
//  6. The review stays readable at 1024x768 and 1366x768 in Hindi with a long bill
import fs from 'node:fs';
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const dir = process.env.E2E_SCREENSHOT_DIR;
fs.mkdirSync(dir, { recursive: true });
const api = url.searchParams.get('api_base');
const headers = { 'X-Dukaan-Token': url.searchParams.get('launch_token') };

let passed = 0;
let failed = 0;
const check = (name, ok, got) => {
  if (ok) passed += 1;
  else {
    failed += 1;
    process.exitCode = 1;
  }
  console.log(ok ? `PASS  ${name}` : `FAIL  ${name}  got: ${JSON.stringify(got)}`);
};

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1920, height: 900 }, reducedMotion: 'reduce' });
const page = await ctx.newPage();
page.setDefaultTimeout(8000);
const errors = [];
page.on('pageerror', (e) => errors.push(String(e).slice(0, 200)));

const get = async (path) => (await page.request.get(api + path, { headers })).json();
const post = async (path, data) => {
  const r = await page.request.post(api + path, { headers, data });
  if (!r.ok()) throw Error(`${path} ${r.status()} ${await r.text()}`);
  return r.json();
};
const products = [
  ['Soap', 30], ['Dettol', 45], ['Amul Taaza 500ml', 28], ['Amul Taaza 1L', 56], ['Maggi', 14],
  ['Basmati Chawal Purana Super Long Grain Premium 5 kg Family Pack', 640], ['Tata Salt', 28], ['Parle-G', 10],
];
for (const [product_name, unit_price] of products) await post('/api/products', { product_name, unit_price, unit: 'pcs', opening_stock: 100 });
for (const [name, mobile] of [['Ramesh Sharma', '9000000011'], ['Suresh Sharma', '9000000012']]) {
  await post('/api/customers', { name, mobile, confirmed: true });
}

const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
const lang = async (code) => {
  await at('nav.more').click();
  await at(`lang.${code}`).click();
  await page.keyboard.press('Escape');
  await page.getByTestId('more-menu').waitFor({ state: 'hidden' });
};
const ask = async (text) => {
  const routed = page.waitForResponse((r) => r.url().endsWith('/api/intent/route') && r.request().postDataJSON().text === text);
  await at('assistant.input').fill(text);
  await at('assistant.input').press('Enter');
  const body = await (await routed).json();
  await page.waitForTimeout(500);
  return body;
};
const bill = () => page.evaluate(() => JSON.parse(localStorage.getItem('dukaan.bill.v2') || '{"lines":[]}').lines.map((l) => [l.product_name, l.quantity, l.rate]));
const chat = () => page.getByTestId('assistant-panel').innerText();
const approve = page.getByTestId('sarthi-confirm-btn');
const review = page.getByTestId('sarthi-review-box');
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

await page.goto(url.href, { waitUntil: 'networkidle' });
await lang('en');
await at('nav.billing').click();
await page.locator('[data-sarthi-id="assistant.toggle"], [data-agent-id="asistent-toggle"], button:has-text("Sarthi")').first().click();
await at('assistant.input').waitFor();
await at('mode.approve').click();

// 1 + 2
await at('billing.search').fill('Dettol');
await at('billing.search').press('Enter');
await page.waitForTimeout(200);
await at('billing.pay_upi').click();
await ask('2 Soap bill mein daalo');
check('Spoken soap joins the cashier\'s Dettol at its own price', same(await bill(), [['Dettol', '1', '45'], ['Soap', '2', '30']]), await bill());
check('Chosen payment is kept', /UPI/.test(await review.innerText()), await review.innerText());
await ask('What did we sell today?');
check('Sales answer keeps the bill on screen', (await at('billing.search').isVisible()) && /₹0/.test(await chat()) && (await bill()).length === 2, (await chat()).slice(-200));
await ask('sabse kam stock wala saman kaunsa brand ka hai');
check('Any other question keeps the bill on screen', await at('billing.search').isVisible(), page.url());
await ask('Make it 5');
check('"Make it 5" changes the spoken item only', same(await bill(), [['Dettol', '1', '45'], ['Soap', '5', '30']]), await bill());
await ask('5 ki jagah 3');
check('"5 ki jagah 3" changes that quantity', (await bill())[1][1] === '3', await bill());

await ask('2 Amul Taaza bill mein daalo');
await page.getByTestId('clarification-options').waitFor();
check('Two sizes are asked, none is added', !(await bill()).some(([n]) => n.startsWith('Amul')), await bill());
await page.getByTestId('clarification-options').getByRole('button').filter({ hasText: '500ml' }).click();
await page.waitForTimeout(600);
check('Picking a size adds exactly that product', (await bill()).some((l) => same(l, ['Amul Taaza 500ml', '2', '28'])), await bill());

await ask('1 Colgate bill mein daalo');
await review.getByText('no price').waitFor();
check('An item without a price cannot be approved', await approve.isDisabled(), await review.innerText());
await page.screenshot({ path: `${dir}/n7a_unknown_item.png` });
await ask('colgate hatao');
check('Removing it makes the bill ready again', await approve.isEnabled() && !(await bill()).some(([n]) => n === 'Colgate'), await bill());
await ask('Abhi save mat karna');
await ask('haan');
check('Neither "don\'t save" nor a typed yes saves', (await get('/api/bills')).bills.length === 0, null);
await ask('Rehne do');
check('Stopping keeps the unsaved bill', (await bill()).length >= 3 && !(await review.isVisible()), await bill());

// 3
await ask('Sharma ji ke 500 udhaar likho');
const options = await page.getByTestId('clarification-options').innerText();
check('Two Sharmas are asked without full numbers', /Ramesh/.test(options) && /Suresh/.test(options) && !/90000000/.test(options), options);
await ask('doosra wala');
await review.getByText('Suresh Sharma').waitFor();
await approve.and(page.locator(':enabled')).waitFor();
await ask('Nahi, 350');
await review.getByText('₹350').waitFor();
check('Correction reaches the form', (await page.getByTestId('khata-amount-input').inputValue()) === '350', await review.innerText());
await approve.and(page.locator(':enabled')).waitFor();
const committed = page.waitForResponse((r) => r.url().endsWith('/api/khata/commit'));
await approve.click();
const entry = (await (await committed).json()).entry;
check('A click saves the corrected entry once', entry.customer === 'Suresh Sharma' && entry.amount === 350 && (await get('/api/khata/balances')).balances.length === 1, entry);
await page.waitForTimeout(400);
const closed = await ask('make it 900');
check('A saved entry can no longer be changed by a sentence', closed.error_code === 'NO_ACTIVE_DRAFT', closed);

// 4
await page.route('**/api/intent/route', async (route) => {
  if (route.request().postDataJSON().text === 'Suresh Sharma ke 111 udhaar likho') await new Promise((r) => setTimeout(r, 1500));
  await route.continue();
});
await at('assistant.input').fill('Suresh Sharma ke 111 udhaar likho');
await at('assistant.input').press('Enter');
await page.waitForTimeout(100);
await ask('Ramesh Sharma ke 222 udhaar likho');
await page.waitForTimeout(1800);
check('A late reply does not replace the newer entry', (await page.getByTestId('khata-amount-input').inputValue()) === '222' && /Ramesh/.test(await review.innerText()), await review.innerText());
await page.unroute('**/api/intent/route');
await ask('Rehne do');

// 5
let lost = true;
await page.route('**/api/khata/commit', async (route) => {
  if (!lost) return route.continue();
  lost = false;
  await route.fetch();
  await route.abort();
});
await page.getByTestId('khata-submit-btn').click();
await page.waitForTimeout(500);
await page.getByTestId('khata-customer-input').fill('Ramesh Sharma');
await page.getByTestId('khata-amount-input').fill('77');
await page.getByTestId('khata-submit-btn').click();
await page.getByRole('alert').filter({ hasText: /Check the previous save/ }).first().waitFor();
await page.getByTestId('pending-save-check-btn').click();
await page.getByTestId('pending-save-check-btn').waitFor({ state: 'detached' });
check('The entry on screen is kept and not called saved', (await page.getByTestId('khata-amount-input').inputValue()) === '77', null);
await page.getByTestId('khata-submit-btn').click();
await page.waitForTimeout(500);
const due = (await get('/api/khata/balances')).balances.find((b) => b.customer === 'Ramesh Sharma')?.balance;
check('Both entries exist exactly once', due === 299, due);

// 6
await at('nav.billing').click();
await lang('hi');
await ask('1 Maggi, 2 Tata Salt, 3 Parle-G, 1 Dettol bill mein daalo');
await ask('1 Basmati bill mein daalo');
await ask('haan');
await at('billing.pay_cash').click();
await at('billing.customer').fill('श्रीमती लक्ष्मीनारायण विश्वनाथन अय्यर जी किराना वाले');
await at('billing.given').fill('100');
await approve.and(page.locator(':enabled')).waitFor();
for (const [width, zoom] of [[1366, 1], [1024, 1], [1024, 1.15]]) {
  await page.setViewportSize({ width, height: 768 });
  await page.evaluate((z) => { document.documentElement.style.fontSize = `${16 * z}px`; }, zoom);
  await page.waitForTimeout(250);
  const seen = await page.evaluate(() => {
    const box = (sel) => document.querySelector(sel).getBoundingClientRect();
    const [pill, ok, no, dock] = ['[data-testid="sarthi-cursor-pill"]', '[data-testid="sarthi-confirm-btn"]', '[data-testid="sarthi-cancel-btn"]', '[data-testid="assistant-panel"]'].map(box);
    const card = box('[data-testid="sarthi-review-box"] > div');
    const due = [...document.querySelectorAll('[data-testid="sarthi-review-box"] strong')].find((el) => el.textContent.startsWith('उधार'))?.getBoundingClientRect();
    return { due: Boolean(due) && due.bottom <= card.bottom, top: pill.top, bottom: pill.bottom, okBottom: ok.bottom, okTop: ok.top, noRight: no.right, pillRight: pill.right, dock: dock.bottom, spill: document.documentElement.scrollWidth - innerWidth };
  });
  check(`Review and its buttons fit at ${width}x768, text ${zoom}x`, seen.due && seen.top >= 0 && seen.okTop > seen.top && seen.okBottom <= seen.bottom && seen.bottom <= 768 && seen.noRight <= seen.pillRight && seen.dock <= seen.top + 1 && seen.spill <= 1, seen);
  await page.screenshot({ path: `${dir}/n7a_review_${width}_${zoom}.png` });
}
check('Review shows the total, what was paid and what stays due', /कुल/.test(await review.innerText()) && /₹100/.test(await review.innerText()) && /उधार/.test(await review.innerText()), await review.innerText());
await page.evaluate(() => { document.documentElement.style.fontSize = ''; });
await page.setViewportSize({ width: 1366, height: 768 });
await lang('en');
await ask('Rehne do');
await at('mode.auto').click();
await ask('dark mode');
await page.waitForFunction(() => document.documentElement.classList.contains('dark'), null, { timeout: 4000 }).catch(() => {});
await ask('dark mode');
await page.waitForTimeout(600);
check('Dark mode is switched on and a repeat does not undo it', await page.evaluate(() => document.documentElement.classList.contains('dark')), null);
await ask('Increase text size');
await page.waitForFunction(() => document.documentElement.style.fontSize === '115%', null, { timeout: 4000 }).catch(() => {});
check('Larger text is really applied', await page.evaluate(() => document.documentElement.style.fontSize) === '115%', null);

check('No page errors', errors.length === 0, errors);

await browser.close();
console.log(`\nnight7a_e2e: ${passed} passed, ${failed} failed`);
