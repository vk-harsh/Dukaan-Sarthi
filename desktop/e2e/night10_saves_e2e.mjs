// Night 10: a save whose answer was lost, followed by what a busy shopkeeper does next.
//   1. Khata entry lost → an expense is written on the Daybook tab → the khata form is saved again: one debt, not two.
//   2. Supplier payment lost → the amount is changed → the app must not say the new amount is recorded.
//   3. Bill lost → its notice is dismissed → the bill is changed: refused in the shopkeeper's language, not in code words.
//   4. Purchase lost → changed: the form stays, and says that the earlier version was saved.
//   5. Refund lost → saved again: the money goes back once.
//   6. "Check records" while the records cannot be read: still not known, never "not saved".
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
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got: ${JSON.stringify(got)}`}`);
};

const tea = (await api('POST', '/api/products', { product_name: 'N10 Tea', unit_price: 50, opening_stock: 20 })).product;
const supplier = (await api('POST', '/api/purchases', {
  supplier_name: 'N10 Traders', items: [{ product_id: tea.id, quantity: 10, unit_cost: 100 }], confirmed: true, idempotency_key: 'n10-seed',
})).purchase.supplier_id;

// An unanswered step ends the run in good time, with the checks so far on screen.
setTimeout(() => { console.log('FAIL  the run did not finish in 75 s'); process.exit(1); }, 75000).unref();
const browser = await chromium.launch({ headless: true });
try {
  const page = await (await browser.newContext({ viewport: { width: 1366, height: 768 } })).newPage();
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
  /** The server does the work; the window never hears about it. */
  const loseAnswer = async (pattern, act) => {
    let seen;
    const answered = new Promise((done) => { seen = done; });
    const handler = async (route) => {
      if (route.request().method() !== 'POST') return route.continue();
      await route.fetch();
      await route.abort('connectionreset');
      seen();
    };
    await page.route(pattern, handler);
    await act();
    await Promise.race([answered, new Promise((_, no) => setTimeout(() => no(new Error(`no request to ${pattern}`)), 8000))]);
    await page.unroute(pattern, handler);
  };
  const checkOwnerSave = async (kind, amount) => {
    const record = await page.evaluate((wanted) => {
      const k = Object.keys(localStorage).find(k => k.startsWith('dukaan.unresolved.v2.' + wanted + ':'));
      return k ? JSON.parse(localStorage.getItem(k)) : null;
    }, kind);
    check(kind + ' stays pending after a lost reply', record?.role === 'owner' && record?.status === 'uncertain');
    if (!record) return;
    const query = new URLSearchParams({ kind, key: record.key, role: record.role, scope: record.scope });
    const result = await api('GET', '/api/saves/lookup?' + query);
    check(kind + ' reconciles using its original key', result.found && result.amount === amount &&
      result.customer === record.customer && !!result.reference, result);
  };
  const answer = (path) => page.waitForResponse((r) => r.request().method() === 'POST' && r.url().includes(path));

  await page.goto(url.href, { waitUntil: 'networkidle' });
  await at('section.dashboard_kpis').waitFor();
  await at('nav.more').click();
  await at('lang.hi').click();
  await page.waitForFunction(() => document.documentElement.lang === 'hi');
  await page.keyboard.press('Escape');

  // 1
  await at('nav.khata').click();
  await page.getByTestId('khata-customer-input').fill('Meena');
  await page.getByTestId('khata-amount-input').fill('450');
  await loseAnswer('**/api/khata/commit', () => page.getByTestId('khata-submit-btn').click());
  await page.getByRole('button', { name: 'रोज़नामचा', exact: true }).click();
  await page.locator('main input[type="number"]:visible').first().fill('20');
  const wrote = answer('/api/daybook/entry');
  await page.locator('main form button[type="submit"]:visible').first().click();
  check('Expense on the Daybook tab is saved', (await wrote).ok());
  await page.getByRole('button', { name: 'खाता / उधार', exact: true }).click();
  check('The unsure khata form is still there', (await page.getByTestId('khata-amount-input').inputValue()) === '450');
  const again = answer('/api/khata/commit');
  await page.getByTestId('khata-submit-btn').click();
  const second = await (await again).json();
  const entries = (await api('GET', '/api/khata/entries')).entries;
  check('Saving it again finds the first save: one entry of ₹450', entries.length === 1 && second.idempotent_replay === true, { n: entries.length, second });
  check('Meena owes 450, not 900', (await api('GET', '/api/khata/account?customer=Meena')).balance === 450);

  // 2
  await at('nav.maal').click();
  await at('maal.tab.suppliers').click();
  await at('maal.supplier.pay').click();
  await at('maal.supplier.pay_amount').fill('500');
  const payPath = `**/api/suppliers/${supplier}/payments`;
  await loseAnswer(payPath, () => page.keyboard.press('Enter'));
  await page.waitForFunction(() => !document.querySelector('[data-sarthi-id="maal.supplier.pay_amount"]')?.closest('fieldset')?.disabled);
  await page.waitForTimeout(200);
  await checkOwnerSave('supplier_payment', 500);
  await at('maal.supplier.pay_amount').fill('600');
  const paid = answer(`/api/suppliers/${supplier}/payments`);
  await page.keyboard.press('Enter');
  const paidStatus = (await paid).status();
  await page.waitForTimeout(300);
  const shown = await page.locator('main').innerText();
  const due = (await api('GET', '/api/suppliers')).suppliers.find((s) => s.id === supplier).balance_due;
  check('Only the first payment is in the books', due === 500, due);
  check('The app does not say ₹600 was recorded', paidStatus === 409 && !/600.*(दिया|लिख लिया)/.test(shown), { paidStatus, shown: shown.slice(0, 400) });
  check('It says an earlier version was saved', shown.includes('पहले वाला रूप सेव हो चुका है'), shown.slice(0, 400));

  // 3
  await at('nav.billing').click();
  await at('billing.search').fill('N10 Tea');
  await page.getByText('N10 Tea').first().click();
  await loseAnswer('**/api/bills/commit', () => at('billing.save').click());
  await page.getByTestId('pending-save-dismiss-btn').first().waitFor();
  while (await page.getByTestId('pending-save-dismiss-btn').count()) await page.getByTestId('pending-save-dismiss-btn').first().click();
  await at('billing.search').fill('N10 Tea');
  await page.getByText('N10 Tea').first().click();
  const refused = answer('/api/bills/commit');
  await at('billing.save').click();
  check('A changed bill under the old key is refused', (await refused).status() === 409);
  await page.waitForTimeout(300);
  const billText = await page.locator('body').innerText();
  check('The reason is in Hindi, without code words', billText.includes('पहले वाला रूप सेव हो चुका है') && !billText.includes('SAVE_CONFLICT'), billText.slice(0, 500));
  check('One bill in the records', (await api('GET', '/api/bills')).bills.length === 1);
  const kept = answer('/api/bills/commit');
  await at('billing.save').click();
  const keptBill = await (await kept).json();
  check('After looking, the changed bill can be saved as its own bill', keptBill.total === 100 && !keptBill.idempotent_replay, keptBill);
  const stock = (await api('GET', '/api/products')).products.find((p) => p.id === tea.id).stock;
  check('Stock matches both bills (30 - 1 - 2)', stock === 27, stock);

  // 4. The purchase was saved, nobody heard, and the quantity is then changed
  await at('nav.maal').click();
  await at('maal.tab.purchase').click();
  await at('maal.purchase.supplier').fill('N10 Traders');
  await at('maal.purchase.line.name').first().fill('N10 Tea');
  await page.keyboard.press('Enter');
  await at('maal.purchase.line.quantity').first().fill('5');
  await at('maal.purchase.line.cost').first().fill('100');
  const stockNow = async () => (await api('GET', '/api/products')).products.find((p) => p.id === tea.id).stock;
  await loseAnswer('**/api/purchases', () => at('maal.purchase.save').click());
  await page.waitForFunction(() => !document.querySelector('[data-sarthi-id="maal.purchase.save"]').disabled);
  await checkOwnerSave('purchase', 500);
  check('The purchase is in the books once', (await stockNow()) === 32, await stockNow());
  await at('maal.purchase.line.quantity').first().fill('6');
  const changedBuy = answer('/api/purchases');
  await at('maal.purchase.save').click();
  check('The changed purchase is refused', (await changedBuy).status() === 409);
  await page.waitForTimeout(300);
  const buyText = await at('maal.screen').innerText();
  check('It says an earlier purchase was saved and keeps the form', buyText.includes('पहले वाला रूप सेव हो चुका है')
    && (await at('maal.purchase.line.quantity').first().inputValue()) === '6' && (await stockNow()) === 32, buyText.slice(0, 300));

  // 5. A refund whose answer was lost: the bill opened again must show it, and the rest only can be returned
  await at('nav.billing').click();
  const invoice = keptBill.invoice_no;
  const row = page.locator('[data-sarthi-id="billing.recent"] li, [data-sarthi-id="billing.recent"] tr').filter({ hasText: invoice }).first();
  const openReturn = () => (async () => {
    if (await row.count()) await row.locator('[data-sarthi-id="billing.return"]').click();
    else await at('billing.return').first().click();
    await at('bill.return.quantity').first().waitFor();
  })();
  await openReturn();
  await at('bill.return.quantity').first().fill('1');
  await page.waitForFunction(() => !document.querySelector('[data-sarthi-id="bill.return.save"]').disabled);
  await at('bill.return.reason').fill('टूटा पैकेट');
  await loseAnswer(/\/returns$/, () => at('bill.return.save').click());
  await page.waitForFunction(() => !document.querySelector('[data-sarthi-id="bill.return.save"]').disabled);
  await checkOwnerSave('refund', 50);
  const dialog = await page.getByRole('dialog').innerText();
  check('A lost refund is explained in Hindi', dialog.includes('पता नहीं चला') && !/Failed to fetch|Network/i.test(dialog), dialog.slice(-400));
  const madeReturn = () => page.waitForResponse((r) => /\/returns$/.test(r.url()) && r.request().method() === 'POST');
  await at('bill.return.reason').fill('खराब');
  let retried = madeReturn();
  await at('bill.return.save').click();
  check('A changed refund under the same key is refused', (await retried).status() === 409);
  await page.waitForFunction(() => !document.querySelector('[data-sarthi-id="bill.return.save"]').disabled);
  const told = await page.getByRole('dialog').innerText();
  check('The dialog says so and shows the bill as it is now', told.includes('पहले वाला रूप सेव हो चुका है') && (await stockNow()) === 33, told);
  retried = madeReturn();
  await at('bill.return.save').click();
  check('The second piece can then be returned on purpose', (await retried).status() === 200);
  check('Both pieces are back, once each', (await stockNow()) === 34, await stockNow());

  // 6. The records cannot be read when the shopkeeper asks: still "not known", never "not saved"
  await at('nav.khata').click();
  await page.getByTestId('khata-customer-input').fill('Gita');
  await page.getByTestId('khata-amount-input').fill('70');
  await loseAnswer('**/api/khata/commit', () => page.getByTestId('khata-submit-btn').click());
  await page.route('**/api/saves/lookup?**', (route) => route.fulfill({ status: 500, body: '{"detail":"x"}' }));
  const notice = page.getByTestId('pending-saves-banner');
  await page.getByTestId('pending-save-check-btn').first().click();
  await page.waitForTimeout(400);
  check('An unreadable record is still "not known"', /पता नहीं चला \(उधार · Gita/.test(await notice.innerText()), await notice.innerText());
  await page.unroute('**/api/saves/lookup?**');
  await page.getByTestId('pending-save-check-btn').first().click();
  await page.waitForFunction(() => /सेव हो गया \(KH-\d+\): उधार · Gita/.test(document.querySelector('[data-testid="pending-saves-banner"]')?.innerText ?? ''));
  check('Asked again, it is found', true);
  check('Gita owes 70 once', (await api('GET', '/api/khata/account?customer=Gita')).balance === 70);

  check('No page errors', errors.length === 0, errors);
  console.log(`\nNIGHT10_SAVES_E2E: ${passed} passed, ${failed} failed`);
} finally {
  await browser.close();
}
