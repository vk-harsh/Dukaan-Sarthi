// Night 8: what the shop sees after a save whose answer was lost, when life goes on before anyone checks.
// The Night 7B test retries the very same form. Here the form is changed, reused, or open in two windows.
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const apiBase = url.searchParams.get('api_base');
const headers = { 'X-Dukaan-Token': url.searchParams.get('launch_token'), 'Content-Type': 'application/json' };
let failed = 0;
const check = (name, ok, got) => {
  if (!ok) { failed += 1; process.exitCode = 1; }
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got: ${JSON.stringify(got)}`}`);
};
const get = async (p) => (await fetch(apiBase + p, { headers })).json();
const post = async (p, body) => (await fetch(apiBase + p, { method: 'POST', headers, body: JSON.stringify(body) })).json();
const bills = async () => (await get('/api/bills')).bills;
const khata = async () => (await get('/api/khata/entries')).entries;

await post('/api/products', { product_name: 'Lost Tea', unit_price: 100, opening_stock: 50 });
await post('/api/products', { product_name: 'Next Soap', unit_price: 30, opening_stock: 50 });

const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1366, height: 768 } });
const page = await context.newPage();
const errors = [];
page.on('pageerror', (e) => errors.push(e.message));
const id = (name, p = page) => p.locator(`[data-sarthi-id="${name}"]`);
const tid = (name, p = page) => p.getByTestId(name);
const open = async (p) => { await p.goto(url.href); await id('section.dashboard_kpis', p).waitFor(); };
const add = async (name, p = page) => { await id('billing.search', p).fill(name); await p.getByText(name).first().click(); };
/** The server does the work, and the answer never arrives. */
const loseAnswer = async (path, act) => {
  let done;
  const reached = new Promise((r) => { done = r; });
  await page.route(`**${path}`, async (r) => { await r.fetch(); done(); await r.abort('connectionreset'); });
  await act();
  await reached;
  await tid('pending-save-check-btn').first().waitFor();
  await page.unroute(`**${path}`);
};
const answered = async (path, act) => {
  const reply = page.waitForResponse(`**${path}`);
  await act();
  return (await reply).json();
};
const banner = () => tid('pending-saves-banner').innerText();
const checkRecords = () => answered('/api/saves/lookup*', () => tid('pending-save-check-btn').first().click());

try {
  await open(page);
  await id('nav.more').click();
  await id('lang.en').click();
  await page.keyboard.press('Escape');

  // ── 1. A new customer's bill typed over a bill whose answer was lost ──
  await id('nav.billing').click();
  await add('Lost Tea');
  await loseAnswer('/api/bills/commit', () => id('billing.save').click());
  await id('billing.clear').click();
  await add('Next Soap');
  await checkRecords();
  await page.getByText(/^Saved \(DS-/).first().waitFor();
  check('Checking the old bill leaves the new one on screen', (await id('billing.total').innerText()).includes('30'));
  const second = await answered('/api/bills/commit', () => id('billing.save').click());
  check('First explicit save records the new bill', second.idempotent_replay === false && second.total === 30, second);
  check('Exactly two bills exist', (await bills()).map((b) => b.total).join() === '30,100', await bills());

  // ── 2. "Check records" on a mounted form: the saved bill leaves the screen, so the next sale has its own number ──
  await add('Lost Tea');
  await loseAnswer('/api/bills/commit', () => id('billing.save').click());
  await checkRecords();
  await page.getByText(/^Saved \(DS-/).first().waitFor();
  check('A confirmed bill leaves the form', await id('billing.save').isDisabled());
  await add('Lost Tea');
  const same = await answered('/api/bills/commit', () => id('billing.save').click());
  check('The next customer buying the same thing gets a bill', same.idempotent_replay === false && (await bills()).length === 4, same);

  // ── 3. An edited version of an unresolved bill must be checked before a second submission ──
  await add('Lost Tea');
  await loseAnswer('/api/bills/commit', () => id('billing.save').click());
  await add('Next Soap');
  const sent = [];
  const observe = r => { if (r.url().endsWith('/api/bills/commit')) sent.push(r); };
  page.on('request', observe);
  await id('billing.save').click();
  await page.getByText(/Check the previous save/).first().waitFor();
  page.off('request', observe);
  check('Changing an uncertain bill cannot submit another sale', sent.length === 0);
  await checkRecords();
  await page.getByText(/^Saved \(DS-/).first().waitFor();
  check('Banner only confirms the original bill', /₹100/.test(await banner()) && !/₹130/.test(await banner()), await banner());
  check('The changed bill is still there to save', (await id('billing.total').innerText()).includes('130'));
  await id('billing.clear').click();
  await tid('pending-save-dismiss-btn').first().click();

  // ── 4. A bill that never reached the server ──
  await add('Next Soap');
  const count = (await bills()).length;
  await page.route('**/api/bills/commit', (r) => r.abort('connectionrefused'));
  await id('billing.save').click();
  await tid('pending-save-check-btn').waitFor();
  await page.unroute('**/api/bills/commit');
  await checkRecords();
  await page.getByText(/Not found in records/).waitFor();
  check('Nothing is sent again by itself', (await bills()).length === count);
  await page.reload();
  await id('section.dashboard_kpis').waitFor();
  await id('nav.billing').click();
  await answered('/api/bills/commit', () => id('billing.save').click());
  check('Saving the kept bill after a restart writes it once', (await bills()).length === count + 1);

  // ── 5. Credit, then a payment on the same form: two books, two answers ──
  await id('nav.khata').click();
  await tid('khata-customer-input').fill('Gita');
  await tid('khata-amount-input').fill('250');
  const before = (await khata()).length;
  await loseAnswer('/api/khata/commit', () => tid('khata-submit-btn').click());
  await tid('khata-action-select').selectOption('payment_credit');
  await tid('khata-amount-input').fill('40');
  await answered('/api/daybook/entry', () => tid('khata-submit-btn').click());
  check('A payment does not answer for the credit entry', /Could not confirm save \(Credit/.test(await banner()), await banner());
  await checkRecords();
  await page.getByText(/^Saved \(KH-/).first().waitFor();
  check('One credit and one payment were written', (await khata()).length === before + 2);
  check('Balance is 250 - 40', (await get('/api/khata/account?customer=Gita')).balance === 210);

  // ── 6. Many later sales must not push an unanswered one out ──
  await tid('khata-customer-input').fill('Gita');
  await tid('khata-action-select').selectOption('udhaar_debit');
  await tid('khata-amount-input').fill('11');
  await loseAnswer('/api/khata/commit', () => tid('khata-submit-btn').click());
  await tid('khata-amount-input').fill('');
  await id('nav.billing').click();
  for (let n = 0; n < 6; n += 1) {
    await add('Next Soap');
    await answered('/api/bills/commit', () => id('billing.save').click());
    await page.waitForFunction(() => document.querySelector('[data-sarthi-id="billing.save"]').disabled);
  }
  const text = await banner();
  check('The unanswered entry is still shown after six sales', /Could not confirm save \(Credit · Gita · ₹11/.test(text), text);
  check('Finished sales do not pile up', (text.match(/Saved \(DS-/g) || []).length === 1, text);
  await checkRecords();

  // ── 7. A bank payment stays a bank payment after a restart ──
  await id('nav.khata').click();
  await tid('khata-customer-input').fill('Gita');
  await tid('khata-action-select').selectOption('payment_credit');
  await tid('khata-amount-input').fill('5');
  await page.getByLabel('Payment method').selectOption('bank');
  await page.reload();
  await id('section.dashboard_kpis').waitFor();
  await id('nav.khata').click();
  check('Bank is kept', (await page.getByLabel('Payment method').inputValue()) === 'bank');
  await tid('khata-amount-input').fill('');
  await tid('khata-customer-input').fill('');

  // ── 8. The same unfinished bill open in two windows ──
  await id('nav.billing').click();
  await add('Lost Tea');
  const other = await context.newPage();
  await open(other);
  await id('nav.billing', other).click();
  await id('billing.total', other).filter({ hasText: '100' }).waitFor();
  const total = (await bills()).length;
  await Promise.all([page, other].map(async (p) => {
    const reply = p.waitForResponse('**/api/bills/commit');
    await id('billing.save', p).click();
    await reply;
  }));
  check('Two windows save one bill', (await bills()).length === total + 1, (await bills()).length);

  const stock = (await get('/api/products')).products.reduce((all, p) => ({ ...all, [p.product_name]: p.stock }), {});
  const sold = (await bills()).reduce((n, b) => n + b.total, 0);
  check('Stock agrees with the bills', (50 - stock['Lost Tea']) * 100 + (50 - stock['Next Soap']) * 30 === sold, { stock, sold });
  await other.close();
  // New sale at the same price, same customer. Never replay the preceding invoice.
  await post('/api/products', { product_name: 'Equal Coffee', unit_price: 100, opening_stock: 20 });
  await open(page);
  await id('nav.billing').click();
  const beforeEqual = (await bills()).length;
  await add('Lost Tea');
  await loseAnswer('/api/bills/commit', () => id('billing.save').click());
  await id('billing.clear').click();
  await add('Equal Coffee');
  const coffee = await answered('/api/bills/commit', () => id('billing.save').click());
  check('Same price, different product is a distinct sale', !coffee.idempotent_replay &&
    coffee.items[0].product_name === 'Equal Coffee' && (await bills()).length === beforeEqual + 2);
  await checkRecords();
  await tid('pending-save-check-btn').waitFor({ state: 'detached' });
  await add('Lost Tea');
  await loseAnswer('/api/bills/commit', () => id('billing.save').click());
  await page.close();
  const restarted = await context.newPage();
  await open(restarted);
  await id('nav.billing', restarted).click();
  await tid('pending-save-check-btn', restarted).waitFor();
  check('A new session can check the lost reply', await id('billing.line', restarted).count() === 1);
  await tid('pending-save-check-btn', restarted).click();
  await id('billing.line', restarted).waitFor({ state: 'detached' });
  check('Check after reopening does not add a duplicate', (await bills()).length === beforeEqual + 3);
  check('No page errors', errors.length === 0, errors);
} finally {
  await browser.close();
}
console.log(`\nNIGHT8_SAVES_E2E: ${failed ? `${failed} FAILED` : 'all passed'}`);
