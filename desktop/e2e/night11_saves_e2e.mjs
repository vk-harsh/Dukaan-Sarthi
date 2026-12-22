// Night 11: a save whose answer was lost, and everything a person may do before looking at the records.
//   1. Supplier payment: the retry is refused → the first try is still on the list, with its own amount.
//   2. Supplier payment that never arrived: leave, come back, write it again → stopped until the records were looked at.
//   3. Purchase: reload, second window → the same form saves nothing twice. "Check records" empties the saved form.
//   4. Purchase changed to the same total between two lost tries → the app does not guess which one was saved.
//   5. Refund: dialog closed and opened again → not paid back twice.
//   6. Bill: refused on retry, or the MRP changed since → never called "not saved" while it is in the books.
//   7. Scan, Enter and F9 before the product list has arrived → nothing saved, and the screen says so.
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const apiBase = url.searchParams.get('api_base');
const headers = { 'X-Dukaan-Token': url.searchParams.get('launch_token'), 'Content-Type': 'application/json' };
const api = async (method, path, body) => {
  const r = await fetch(apiBase + path, { method, headers, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`);
  return r.json();
};
let passed = 0, failed = 0;
const check = (name, ok, got) => {
  if (ok) passed += 1;
  else { failed += 1; process.exitCode = 1; }
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got: ${JSON.stringify(got)?.slice(0, 700)}`}`);
};

const tea = (await api('POST', '/api/products', { product_name: 'N11 Tea', unit_price: 50, mrp: 50, opening_stock: 100, barcode: '8901234567894' })).product;
const sup = (await api('POST', '/api/purchases', {
  supplier_name: 'N11 Traders', items: [{ product_id: tea.id, quantity: 50, unit_cost: 40 }], confirmed: true, idempotency_key: 'n11-seed',
})).purchase.supplier_id;
const stock = async () => (await api('GET', '/api/products')).products.find((p) => p.id === tea.id).stock;
const due = async () => (await api('GET', '/api/suppliers')).suppliers.find((s) => s.id === sup).balance_due;
const bills = async () => (await api('GET', '/api/bills')).bills.length;

setTimeout(() => { console.log('FAIL  the run did not finish in 90 s'); process.exit(1); }, 90000).unref();
const browser = await chromium.launch({ headless: true });
try {
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 } });
  const errors = [];
  const open = async () => {
    const p = await context.newPage();
    p.setDefaultTimeout(8000);
    p.on('pageerror', (e) => errors.push(e.message));
    await p.goto(url.href, { waitUntil: 'networkidle' });
    return p;
  };
  const page = await open();
  const at = (id, p = page) => p.locator(`[data-sarthi-id="${id}"]`);
  const banner = async (p = page) => ((await p.getByTestId('pending-saves-banner').count()) ? p.getByTestId('pending-saves-banner').innerText() : '');
  const enabled = (id) => page.waitForFunction((i) => !document.querySelector(`[data-sarthi-id="${i}"]`)?.disabled, id);
  /** saved: the server does the work and the window never hears of it. Otherwise the request never arrives. */
  const lose = async (pattern, act, saved = true) => {
    let seen;
    const gone = new Promise((done) => { seen = done; });
    const handler = async (route) => {
      if (route.request().method() !== 'POST') return route.continue();
      if (saved) await route.fetch();
      await route.abort('connectionreset');
      seen();
    };
    await page.route(pattern, handler);
    await act();
    await Promise.race([gone, new Promise((_, no) => setTimeout(() => no(new Error(`no request to ${pattern}`)), 8000))]);
    await page.unroute(pattern, handler);
    await page.waitForTimeout(150);
  };
  const refuse = async (pattern, status, detail, act) => {
    const handler = (route) => (route.request().method() === 'POST'
      ? route.fulfill({ status, contentType: 'application/json', body: JSON.stringify({ detail }) }) : route.continue());
    await page.route(pattern, handler);
    await act();
    await page.waitForTimeout(400);
    await page.unroute(pattern, handler);
  };
  const answer = (part) => page.waitForResponse((r) => r.request().method() === 'POST' && r.url().includes(part));
  const checkRecords = async () => {
    const looked = page.waitForResponse((r) => r.url().includes('/api/saves/lookup'));
    await page.getByTestId('pending-save-check-btn').first().click();
    const got = await (await looked).json();
    await page.waitForTimeout(400);
    return got;
  };
  const dismissAll = async () => {
    while (await page.getByTestId('pending-save-dismiss-btn').count()) await page.getByTestId('pending-save-dismiss-btn').first().click();
  };

  await at('section.dashboard_kpis').waitFor();
  await at('nav.more').click();
  await at('lang.en').click();
  await page.waitForFunction(() => document.documentElement.lang === 'en');
  await page.keyboard.press('Escape');

  // 1
  const payPath = `**/api/suppliers/${sup}/payments`;
  const openPay = async () => {
    await at('nav.maal').click();
    await at('maal.tab.suppliers').click();
    if (!(await at('maal.supplier.pay_amount').count())) await at('maal.supplier.pay').click();
  };
  await openPay();
  await at('maal.supplier.pay_amount').fill('500');
  await lose(payPath, () => at('maal.supplier.pay_save').click());
  await enabled('maal.supplier.pay_save');
  await at('maal.supplier.pay_amount').fill('700');
  await refuse(payPath, 403, 'Owner only', () => at('maal.supplier.pay_save').click());
  check('A refused retry leaves the first payment on the list, with its own amount', /Could not confirm save \(Supplier payment · N11 Traders · ₹500/.test(await banner()), await banner());
  await at('maal.supplier.pay_amount').fill('500');
  const found = await checkRecords();
  check('Its record is found: ₹500', found.found && found.amount === 500, found);
  const text1 = await page.locator('main').innerText();
  check('The form that shows that payment is closed and says so', !(await at('maal.supplier.pay_amount').count()) && /Recorded ₹500(\.00)? paid to N11 Traders/.test(text1), text1.slice(0, 400));
  check('₹2,000 less ₹500 is due, on screen too', (await due()) === 1500 && /1,500/.test(text1), await due());
  await dismissAll();

  // 2
  await openPay();
  await at('maal.supplier.pay_amount').fill('300');
  await lose(payPath, () => at('maal.supplier.pay_save').click(), false);
  await at('nav.khata').click();
  await openPay();
  await at('maal.supplier.pay_amount').fill('300');
  let sent = 0;
  const count = (r) => { if (r.method() === 'POST' && r.url().endsWith('/payments')) sent += 1; };
  page.on('request', count);
  await at('maal.supplier.pay_save').click();
  await page.waitForTimeout(300);
  check('Written again on a new form: stopped before anything is sent', sent === 0 && (await page.locator('main').innerText()).includes('Check the previous save in the banner first'));
  check('The record really is not there', (await checkRecords()).found === false);
  await at('maal.supplier.pay_save').click();
  await page.waitForTimeout(300);
  const text2 = await page.locator('main').innerText();
  check('After looking, the form says what to press next', sent === 0 && /press Dismiss above, then save/.test(text2), text2.slice(0, 500));
  await dismissAll();
  const third = answer('/payments');
  await at('maal.supplier.pay_save').click();
  check('Then it is saved once', (await third).ok() && (await due()) === 1200, await due());
  page.off('request', count);

  // 3
  const fillPurchase = async (quantity, cost) => {
    await at('nav.maal').click();
    await at('maal.tab.purchase').click();
    await at('maal.purchase.supplier').fill('N11 Traders');
    await at('maal.purchase.line.name').first().fill('N11 Tea');
    await page.keyboard.press('Enter');
    await at('maal.purchase.line.quantity').first().fill(quantity);
    await at('maal.purchase.line.cost').first().fill(cost);
  };
  await fillPurchase('5', '40');
  await lose('**/api/purchases', () => at('maal.purchase.save').click());
  const afterFirst = await stock();
  await page.reload({ waitUntil: 'networkidle' });
  check('After a reload the purchase is still on the list', /Purchase · N11 Traders · ₹200/.test(await banner()), await banner());
  const second = await open();
  check('A second window shows it too', /Purchase · N11 Traders · ₹200/.test(await banner(second)), await banner(second));
  await at('nav.maal', second).click();
  await at('maal.tab.purchase', second).click();
  const replay = second.waitForResponse((r) => r.request().method() === 'POST' && r.url().endsWith('/api/purchases'));
  await at('maal.purchase.save', second).click();
  const again = await (await replay).json();
  await second.waitForTimeout(300);
  check('Saved from there it is the same purchase', again.purchase?.idempotent_replay === true && (await stock()) === afterFirst && afterFirst === 155, { again, afterFirst });
  check('Both windows stop asking about it', !(await banner(second)) && !(await banner()), [await banner(second), await banner()]);
  await second.close();

  await page.reload({ waitUntil: 'networkidle' });
  await fillPurchase('2', '40');
  await lose('**/api/purchases', () => at('maal.purchase.save').click());
  await enabled('maal.purchase.save');
  await checkRecords();
  check('"Check records" empties the form that was saved', (await at('maal.purchase.supplier').inputValue()) === '' && /Saved \(\d+\): Purchase/.test(await banner()), await banner());
  check('and the purchase is there once', (await stock()) === 157, await stock());
  await dismissAll();

  // 4
  await fillPurchase('10', '40');
  await lose('**/api/purchases', () => at('maal.purchase.save').click());
  await enabled('maal.purchase.save');
  await at('maal.purchase.line.quantity').first().fill('8');
  await at('maal.purchase.line.cost').first().fill('50');
  await lose('**/api/purchases', () => at('maal.purchase.save').click());
  await enabled('maal.purchase.save');
  await checkRecords();
  const mixed = await banner();
  check('Two versions with one total: it says to compare', /One save was found .*compare/.test(mixed), mixed);
  check('and leaves the form as it is', (await at('maal.purchase.line.quantity').first().inputValue()) === '8');
  const judged = answer('/api/purchases');
  await at('maal.purchase.save').click();
  check('The server refuses the second version', (await judged).status() === 409 && (await stock()) === 167, await stock());
  await at('maal.purchase.clear').click();
  await dismissAll();

  // 5
  const sold = await api('POST', '/api/bills/commit', { customer_name: 'Walk-in', items: [{ product_id: tea.id, quantity: 3, unit_price: 50 }], payment_mode: 'cash', confirmed: true, idempotency_key: 'n11-bill' });
  await page.reload({ waitUntil: 'networkidle' });
  await at('nav.billing').click();
  const openReturn = async () => {
    await at('billing.return').first().click();
    await at('bill.return.quantity').first().fill('1');
    await enabled('bill.return.save');
    await at('bill.return.reason').fill('torn');
  };
  await openReturn();
  await lose(/\/returns$/, () => at('bill.return.save').click());
  await enabled('bill.return.save');
  await at('bill.return.close').click();
  await openReturn();
  const before = await stock();
  await at('bill.return.save').click();
  await page.waitForTimeout(300);
  check('A new return of the same bill waits for the first', (await page.getByRole('dialog').innerText()).includes('Check the previous save') && (await stock()) === before && before === 165, before);
  await at('bill.return.close').click();
  await checkRecords();
  check('The first return is found', new RegExp(`Saved \\(CN-[\\d-]+\\): Return · ${sold.invoice_no} · ₹50`).test(await banner()), await banner());
  await at('billing.return').first().click();
  await at('bill.return.quantity').first().waitFor();
  check('The bill opened again shows it', /previously returned: 1/.test(await page.getByRole('dialog').innerText()));
  await at('bill.return.close').click();
  await dismissAll();

  // 6
  const add = async () => {
    await at('billing.search').fill('N11 Tea');
    await page.getByText('N11 Tea').first().click();
  };
  await add();
  await lose('**/api/bills/commit', () => at('billing.save').click());
  await enabled('billing.save');
  await refuse('**/api/bills/commit', 400, 'Shop is busy', () => at('billing.save').click());
  check('A bill refused on retry is still "not known"', /Could not confirm save \(Bill/.test(await banner()) && !/Not saved/.test(await banner()), await banner());
  const billsNow = await bills();
  await api('PATCH', `/api/products/${tea.id}`, { unit_price: 45, mrp: 45 });
  const late = answer('/api/bills/commit');
  await at('billing.save').click();
  check('With the MRP lowered since, the answer is "an earlier version is saved"', (await late).status() === 409);
  await api('PATCH', `/api/products/${tea.id}`, { unit_price: 50, mrp: 50 });
  await page.waitForTimeout(300);
  check('One bill, not two', (await bills()) === billsNow && billsNow === 2, billsNow);
  await dismissAll();

  // 7
  await page.reload({ waitUntil: 'networkidle' }); // the refused bill (one tea) is still being written
  await at('nav.billing').click();
  await page.waitForFunction(() => /N11 Tea/.test(document.querySelector('main').innerText));
  const oneTea = await bills();
  let release;
  const held = new Promise((done) => { release = done; });
  await page.route('**/api/bills/catalog*', async (route) => { await held; await route.continue(); });
  let commits = 0;
  page.on('request', (r) => { if (r.url().includes('/api/bills/commit')) commits += 1; });
  await page.goto(url.href);
  await at('nav.billing').click();
  await at('billing.search').waitFor();
  await page.keyboard.type('8901234567894');
  await page.keyboard.press('Enter');
  await page.keyboard.press('F9');
  await page.waitForTimeout(400);
  const waiting = await page.locator('main').innerText();
  check('Before the list has arrived nothing is saved', commits === 0 && (await bills()) === oneTea);
  check('and the screen says why', /not saved|Nothing (was )?saved/i.test(waiting), waiting.slice(0, 600));
  release();
  await page.waitForTimeout(1200);
  const later = await page.locator('main').innerText();
  check('The scanned item then arrives in the bill, still unsaved', /N11 Tea/.test(later) && commits === 0 && (await bills()) === oneTea, later.slice(0, 600));
  check('and still says so', /not saved/i.test(later), later.slice(0, 600));
  await page.locator('main input[inputmode="decimal"]:visible').first().waitFor();
  const lines = await page.evaluate(() => JSON.parse(localStorage.getItem('dukaan.bill.v2')).lines.map((l) => [l.product_name, l.quantity]));
  check('It joins the tea already on the bill, not the next bill', JSON.stringify(lines) === '[["N11 Tea","2"]]', lines);

  const done = answer('/api/bills/commit');
  await page.keyboard.press('F9');
  check('F9 then saves both together, once', (await (await done).json()).total === 100 && (await bills()) === oneTea + 1, await bills());

  check('No page errors', errors.length === 0, errors);
  console.log(`\nNIGHT11_SAVES_E2E: ${passed} passed, ${failed} failed`);
} finally {
  await browser.close();
}
