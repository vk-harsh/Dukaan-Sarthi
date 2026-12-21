// Billing in a real browser, against the real backend. Run: python scripts/run_playwright_e2e.py billing_e2e.mjs
import fs from 'node:fs';
import { chromium } from '@playwright/test';
import { transformWithEsbuild } from 'vite';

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
const id = (name) => `[data-sarthi-id="${name}"]`;

const product = (body) => call('POST', '/api/products', body);
await product({ product_name: 'Amul Butter 500g', unit_price: 280, cost_price: 250, mrp: 285, opening_stock: 10, barcode: '8901262010016' });
await product({ product_name: 'Cotton Kurta M', unit_price: 650, opening_stock: 3 });
await product({ product_name: 'Chini', unit_price: 45.55, opening_stock: 50, unit: 'kg', gst_rate: 5 });
await product({ product_name: 'Cold Cream', unit_price: 100, mrp: 100, opening_stock: 5, gst_rate: 18 });
await product({ product_name: 'Redmi Phone', unit_price: 9999, opening_stock: 5, gst_rate: 18 });

const bills = async () => (await call('GET', '/api/bills')).bills;
const stockOf = async (name) => (await call('GET', '/api/products')).products.find((p) => p.product_name === name).stock;
const owed = async (name) => (await call('GET', '/api/khata/balances')).balances.find((b) => b.customer === name)?.balance ?? 0;

const cash = async () => (await call('GET', '/api/daybook/summary')).expected_cash;

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
const errors = [];
page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
page.on('pageerror', (e) => errors.push(String(e)));

const pos = page.locator(id('billing.pos'));
const field = (name) => page.locator(id(name));
const keys = page.keyboard;
const typeAndEnter = async (text) => {
  await keys.type(text);
  await keys.press('Enter');
};
const total = async () => Number((await field('billing.total').innerText()).replace(/[₹,]/g, ''));
/** Save with F9; the screen total must be exactly what the server stored. */
const save = async (name) => {
  const shown = await total();
  const before = (await bills()).length;
  await keys.press('F9');
  await page.waitForSelector('text=/Bill DS-.*save ho gaya/');
  const saved = await bills();
  check(`${name}: screen total equals the saved bill`, saved.length === before + 1 && saved[0].total === shown, [shown, saved[0]]);
  return saved[0];
};
/** The page scrolls smoothly; measuring or capturing halfway gives a shifted picture. */
const settled = () =>
  page.evaluate(
    () =>
      new Promise((done) => {
        let last = window.scrollY;
        let still = 0;
        const look = () => {
          still = window.scrollY === last ? still + 1 : 0;
          last = window.scrollY;
          if (still > 15) done();
          else requestAnimationFrame(look);
        };
        look();
      })
  );
const shot = async (name) => {
  await settled();
  await page.screenshot({ path: `${dir}/${name}.png` });
};
const openBilling = async () => {
  await page.locator('[data-agent-id="nav-dashboard"]').click();
  await page.locator('[data-agent-id="nav-billing"]').click();
  await pos.locator('button', { hasText: 'Amul Butter 500g' }).waitFor({ timeout: 8000 });
};

try {
  await page.goto(url.href, { waitUntil: 'networkidle' });
  await page.waitForSelector('text=Engine Online');
  await openBilling();

  // ---- keyboard only: nothing is clicked until the next section
  check('search is focused on open', await field('billing.search').evaluate((el) => el === document.activeElement));
  await typeAndEnter('butter');
  await typeAndEnter('8901262010016');
  await typeAndEnter('0.25 chini');
  check('name, barcode and loose quantity', (await total()) === 571.39, await total());
  check('barcode raised the quantity', (await field('billing.line_quantity').first().inputValue()) === '2');
  await shot('billing_1280');
  await page.locator('[data-agent-id="nav-shop"]').click();
  await page.locator('[data-sarthi-id="form.khata_add"]').waitFor();
  await openBilling();
  check('leaving billing keeps the draft', (await total()) === 571.39, await total());
  let bill = await save('keyboard bill');
  check('cash bill is fully paid', bill.payment_mode === 'cash' && bill.amount_paid === bill.total, bill);
  check('search is focused after saving', await field('billing.search').evaluate((el) => el === document.activeElement));
  check('bill is empty after saving', (await pos.locator(id('billing.line')).count()) === 0);
  await page.waitForFunction(() => document.body.innerText.includes('Stock: 8'));

  // ---- typing 0.25 over a quantity, line discount, GST inside the rate
  await typeAndEnter('chini');
  await field('billing.line_quantity').fill('');
  await keys.type('0.755');
  await field('billing.line_discount').fill('7.5');
  await field('billing.line_discount').press('Enter');
  check('Enter in the bill goes back to search', await field('billing.search').evaluate((el) => el === document.activeElement));
  await field('billing.gst_inclusive').check();
  await save('discount with GST inside the rate');
  await typeAndEnter('chini');
  await field('billing.gst_inclusive').uncheck();
  await typeAndEnter('cold cream');
  check('GST on top of MRP is refused', (await pos.innerText()).includes('GST jodkar ₹118'));
  await page.getByRole('button', { name: 'Cold Cream hatayein' }).click();

  // ---- a scan while a button has focus still lands in the search
  await page.getByRole('button', { name: 'Chini ek aur' }).click();
  await typeAndEnter('8901262010016');
  check('scan after a button click adds the item', (await pos.locator(id('billing.line')).count()) === 2 && (await field('billing.line_quantity').first().inputValue()) === '2', await total());
  await page.getByRole('button', { name: 'Amul Butter 500g hatayein' }).click();

  // ---- loose item with its own GST
  await typeAndEnter('rassi');
  await field('billing.loose_open').click();
  await field('billing.loose_rate').fill('33.35');
  await field('billing.loose_gst').fill('18');
  await field('billing.loose_rate').press('Enter');
  check('loose item is added with its typed name', (await pos.locator(id('billing.line')).last().innerText()).includes('rassi') && (await field('billing.loose_rate').count()) === 0);
  await field('billing.given').fill('500');
  check('change to return is shown', (await pos.innerText()).includes(`Wapas dein: ₹${(500 - (await total())).toFixed(2)}`), await pos.innerText());
  bill = await save('loose item with GST and change');
  check('only the bill amount is recorded as paid', bill.amount_paid === bill.total && bill.items_count === 2 && bill.gst === 10.56, bill);

  // ---- part payment needs a name, then goes to khata once
  await typeAndEnter('butter');
  await keys.press('F4');
  for (let i = 0; i < 3; i++) await keys.press('Tab');
  await keys.type('100');
  await keys.press('F9');
  await page.waitForSelector('text=Udhaar ke liye grahak ka naam likhein');
  check('part payment without a name is refused', await field('billing.customer').evaluate((el) => el === document.activeElement));
  await settled();
  const nameBox = await field('billing.customer').boundingBox();
  const bar = await page.locator(':has(> [role="alert"])').last().boundingBox();
  check('the name box is not hidden behind the total bar', nameBox.y + nameBox.height <= bar.y, [nameBox, bar]);
  await keys.type('Ramesh');
  check('khata amount is shown before saving', (await pos.innerText()).includes('Khate mein jayega: ₹180'));
  await shot('billing_part_payment');
  bill = await save('part payment');
  check('khata got the rest once', (await owed('Ramesh')) === 180, await owed('Ramesh'));
  check('next bill starts fresh', (await field('billing.customer').inputValue()) === '' && (await field('billing.given').inputValue()) === '' && (await field('billing.pay_cash').getAttribute('aria-pressed')) === 'true');

  // ---- udhaar for a known customer
  await typeAndEnter('kurta');
  await field('billing.pay_udhaar').click();
  await field('billing.customer').fill('ramesh');
  await page.waitForSelector('text=Purana udhaar: ₹180');
  bill = await save('udhaar');
  check('udhaar adds to the same khata', (await owed('Ramesh')) === 830, await owed('Ramesh'));

  // ---- print the bill itself, not the app
  await keys.press('F8');
  const frame = page.locator('iframe[title="A4 Bill Receipt"]');
  await frame.waitFor();
  await frame.evaluate((el) => {
    window.print = () => (window.printed = 'whole app');
    el.contentWindow.print = () => (window.printed = el.contentDocument.body.innerText);
  });
  await field('billing.print_now').click();
  const printed = await page.evaluate(() => window.printed);
  check('print sends only the bill', printed.includes(bill.invoice_no) && printed.includes('Cotton Kurta M'), printed);
  await shot('billing_print');
  await page.getByRole('button', { name: 'Close' }).click();

  // ---- cancel puts everything back
  const kurtas = await stockOf('Cotton Kurta M');
  await field('btn.cancel_bill').first().click();
  await page.waitForSelector('text=/khate se ₹650 udhaar hat jayega/');
  await field('billing.cancel_confirm').click();
  await page.waitForSelector('text=Cancel karne ki wajah likhein.');
  check('cancel needs a reason', !(await bills())[0].is_cancelled);
  await shot('billing_cancel');
  await field('billing.cancel_reason').fill('galat maal');
  await keys.press('Enter');
  await page.waitForSelector('text=/Bill DS-.* cancel ho gaya/');
  check('cancel returns stock and khata', (await stockOf('Cotton Kurta M')) === kurtas + 1 && (await owed('Ramesh')) === 180);

  // ---- return one of two items on a part-paid bill: the unpaid part comes off first, the rest is paid back
  await keys.press('F2');
  await typeAndEnter('2 butter');
  await typeAndEnter('kurta');
  await field('billing.given').fill('700');
  await field('billing.customer').fill('Sita');
  bill = await save('bill to return from');
  const before = { kurta: await stockOf('Cotton Kurta M'), butter: await stockOf('Amul Butter 500g'), cash: await cash() };
  check('Sita owes the unpaid part', (await owed('Sita')) === 510, await owed('Sita'));
  const row = page.locator(`${id('billing.recent')} li`, { hasText: bill.invoice_no });
  await row.locator(id('billing.return')).click();
  const quantity = field('bill.return.quantity');
  await quantity.nth(1).waitFor();
  check('cursor starts in the first quantity', await quantity.first().evaluate((el) => el === document.activeElement));
  await quantity.nth(1).fill('2');
  await page.waitForSelector('text=sirf 1 wapas ho sakta hai');
  await quantity.nth(1).fill('1');
  await page.waitForSelector('text=Grahak ko dein: ₹140');
  await field('bill.return.save').click();
  await page.waitForSelector('text=Kyun wapas aaya, likhein.');
  await shot('billing_return');
  await field('bill.return.reason').fill('chhota size');
  await keys.press('Enter');
  const told = page.getByText('Grahak ko ₹140 cash se wapas. Sita ke khate se ₹510 kam hua.');
  await told.waitFor();
  await settled();
  const toldBox = await told.boundingBox();
  check('the result is on screen next to the bills', toldBox.y >= 0 && toldBox.y + toldBox.height <= 720, toldBox);
  await row.getByText('Maal wapas: ₹650').waitFor();
  const after = { kurta: await stockOf('Cotton Kurta M'), butter: await stockOf('Amul Butter 500g'), cash: await cash() };
  check('return: only that item is back in stock', after.kurta === before.kurta + 1 && after.butter === before.butter, [before, after]);
  check('return: khata cleared and the rest left the drawer', (await owed('Sita')) === 0 && after.cash === before.cash - 140, [before, after]);
  check('a bill with returns offers no cancel', (await row.locator(id('btn.cancel_bill')).count()) === 0 && (await row.locator(id('billing.return')).count()) === 1);
  await shot('billing_after_return');

  // ---- mobile shop: IMEI on the line
  await call('POST', '/api/packs/active', { pack_id: 'mobile' });
  await openBilling();
  await page.waitForFunction(() => document.activeElement?.getAttribute('data-sarthi-id') === 'billing.search');
  await typeAndEnter('redmi');
  const imei = field('packs.field.imei');
  await imei.first().fill('490154203237519');
  await page.waitForSelector('text=IMEI sahi nahi lag raha');
  await imei.first().fill('490154203237518');
  check('a correct IMEI has no warning', !(await pos.innerText()).includes('IMEI sahi nahi'));
  await imei.first().press('Enter');
  await typeAndEnter('redmi');
  check('second phone gets its own line', (await imei.count()) === 2);
  await imei.nth(1).fill('4901 5420 3237 518');
  await keys.press('F9');
  await page.waitForSelector('[role="alert"]:has-text("do baar")');
  await shot('billing_imei');
  await imei.nth(1).fill('356938035643809');
  bill = await save('two phones');
  await keys.press('F8');
  await frame.waitFor();
  const receipt = await page.frameLocator('iframe[title="A4 Bill Receipt"]').locator('body').innerText();
  check('both IMEIs are on the printed bill', receipt.includes('490154203237518') && receipt.includes('356938035643809'), receipt);
  await keys.press('Escape');
  await frame.waitFor({ state: 'detached' });

  // ---- voice and assistant
  const send = (event, detail) => page.evaluate(([e, d]) => window.dispatchEvent(new CustomEvent(e, { detail: d })), [event, detail]);
  await send('sarthi:bill-prefill', { text: '2 Amul Butter 500g ka bill banao' });
  await page.waitForSelector('text=Bill bhar diya hai');
  check('spoken bill fills name, quantity and rate', (await total()) === 560, await total());
  await send('sarthi:bill-clear');
  await page.waitForFunction(() => !document.querySelector('[data-sarthi-id="billing.line"]'));
  await send('sarthi:bill-prefill', { text: '1 Amul Butter 500g ka bill banao' });
  await page.waitForSelector('text=Bill bhar diya hai');
  const count = (await bills()).length;
  await send('sarthi:bill-submit');
  check('unbound event cannot save a bill', (await bills()).length === count);
  await keys.press('F9');
  await page.waitForSelector('text=/Bill DS-.*save ho gaya/');
  check('manual save of assistant draft', (await bills()).length === count + 1);

  await page.setViewportSize({ width: 1024, height: 768 });
  await typeAndEnter('butter');
  await shot('billing_1024');
  check('no sideways scrolling at 1024', await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  check('no NaN or undefined on the screen', !/NaN|undefined/.test(await pos.innerText()));

  await page.reload({ waitUntil: 'networkidle' });
  const home = await page.locator('body').innerText();
  check('home has no NaN or undefined', !/NaN|undefined/.test(home));
  // One 400 is expected: returning more than was sold.
  check('no other browser errors', errors.filter((e) => !e.includes('400 (Bad Request)')).length === 0 && errors.length === 1, errors);

  // ---- money.ts against the real backend, to the paisa
  const source = fs.readFileSync(new URL('../src/screens/bill/money.ts', import.meta.url), 'utf8');
  const { code } = await transformWithEsbuild(source, 'money.ts');
  const { lineTotals, billTotals } = await import(`data:text/javascript,${encodeURIComponent(code)}`);
  const one = (list) => list[Math.floor(Math.random() * list.length)];
  const upTo = (max, places) => Math.ceil(Math.random() * max * 10 ** places) / 10 ** places;
  const wrong = [];
  let compared = 0;
  for (let b = 0; b < 40; b++) {
    const items = Array.from({ length: 50 }, () => ({
      product_name: 'Loose',
      // Short values often land exactly on half a paisa; the others cover the full range.
      quantity: one([0.5, 0.25, 0.125, 1.5, upTo(30, 3), upTo(5, 3)]),
      unit_price: one([0.05, 0.1, 1.01, upTo(100, 2), upTo(90000, 2)]),
      gst_rate: one([0, 0.25, 3, 5, 12, 18, 28, 40]),
      discount_pct: one([0, 0, 5, 12.5, 50, 100, upTo(100, 2)]),
    }));
    const gst_inclusive = b % 2 === 1;
    const saved = await call('POST', '/api/bills/commit', { items, gst_inclusive, confirmed: true });
    items.forEach((item, i) => {
      const mine = lineTotals(item, gst_inclusive);
      const real = saved.items[i];
      compared += 1;
      if (mine.taxable !== real.taxable_paise || mine.cgst !== real.cgst_paise || mine.sgst !== real.sgst_paise || mine.total !== real.total_paise) {
        wrong.push({ item, gst_inclusive, mine, real });
      }
    });
    const sum = billTotals(items, gst_inclusive);
    for (const key of ['taxable', 'gst', 'cgst', 'sgst', 'total']) {
      if (Math.round(saved[key] * 100) !== sum[key]) wrong.push({ key, saved: saved[key], sum: sum[key] });
    }
  }
  check(`screen and server agree on ${compared} random lines`, compared === 2000 && wrong.length === 0, wrong.slice(0, 3));
} catch (e) {
  await page.screenshot({ path: `${dir}/fail.png` });
  console.log('FAIL', e.message, errors);
  process.exitCode = 1;
} finally {
  await browser.close();
}
