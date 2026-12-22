// Stock, purchases and suppliers in a real browser. Run: python scripts/run_playwright_e2e.py maal_e2e.mjs
import fs from 'node:fs';
import { chromium } from '@playwright/test';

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
const products = async () => Object.fromEntries((await call('GET', '/api/products')).products.map((p) => [p.product_name, p]));
const suppliers = async () => Object.fromEntries((await call('GET', '/api/suppliers')).suppliers.map((s) => [s.name, s.balance_due]));

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
page.setDefaultTimeout(8000);
const errors = [];
page.on('console', (m) => m.type() === 'error' && errors.push(`${m.text()} ${m.location().url}`));
page.on('pageerror', (e) => errors.push(String(e)));

const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
const screen = at('maal.screen');
const focused = () => page.evaluate(() => document.activeElement?.getAttribute('data-sarthi-id'));
const type = async (...parts) => {
  for (const text of parts) {
    await page.keyboard.type(text);
    await page.keyboard.press('Enter');
  }
};
const shoot = async (name) => {
  for (const [width, height] of [[1024, 768], [1280, 720]]) {
    await page.setViewportSize({ width, height });
    const sideways = await page.evaluate(() => {
      const main = document.querySelector('[data-sarthi-id="maal.screen"]');
      return document.documentElement.scrollWidth > window.innerWidth || main.scrollWidth > main.clientWidth;
    });
    check(`${name} fits ${width}x${height}`, !sideways);
    await page.screenshot({ path: `${dir}/maal_${name}_${width}.png` });
  }
};

try {
  await page.goto(url.href, { waitUntil: 'networkidle' });
  await page.locator('[data-agent-id="nav-maal"]').click();

  // ---- a new shop adds its first product
  await page.waitForSelector('text=Abhi koi maal nahi hai');
  await at('maal.stock.add').click();
  check('cursor starts in the name', (await focused()) === 'maal.product.name', await focused());
  await page.keyboard.type('Amul Butter 500g');
  await at('maal.product.unit_price').fill('280');
  await at('maal.product.mrp').fill('275');
  await at('maal.product.save').click();
  await page.waitForSelector('text=MRP se zyada nahi');
  await at('maal.product.mrp').fill('285');
  await at('maal.product.cost_price').fill('250');
  await at('maal.product.opening_stock').fill('10');
  await at('maal.product.barcode').fill('8901262010016');
  await shoot('add');
  await at('maal.product.save').click();
  await page.waitForSelector('text=Amul Butter 500g jud gaya');
  const butter = (await products())['Amul Butter 500g'];
  check('product is saved with price, cost and stock', butter.unit_price === 280 && butter.cost_price === 250 && butter.stock === 10, butter);

  // ---- a paper bill, keyboard only
  await at('maal.tab.purchase').focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => document.activeElement?.getAttribute('data-sarthi-id') === 'maal.purchase.supplier');
  await type('Gupta Traders', 'G-101');
  await type('amul', '20', '285'); // known product, cost above the selling price
  await page.waitForSelector('text=Dhyan dein');
  check('old cost is shown', (await screen.innerText()).includes('Purana kharid daam ₹250'));
  await type('Parle-G 100g', '48', '4.25', '5'); // new product: its selling price is asked in place
  await type('8901262010016');
  check('a scanned barcode finds the product', (await at('maal.purchase.line.name').nth(2).inputValue()) === 'Amul Butter 500g');
  await type('2', '250');
  check('cost Enter opens the next line', (await focused()) === 'maal.purchase.line.name', await focused());
  await shoot('purchase');
  await page.keyboard.press('Enter'); // empty line: go to payment
  check('empty line goes to payment', (await focused()) === 'maal.purchase.pay', await focused());
  await page.keyboard.press('ArrowDown'); // part payment
  await page.keyboard.press('Tab');
  await page.keyboard.type('1000');
  check('dues show before saving', (await screen.innerText()).includes('₹5,404'), await screen.innerText());
  await page.keyboard.press('Tab');
  await page.keyboard.press('Tab');
  check('save is the next stop', (await focused()) === 'maal.purchase.save', await focused());
  await page.keyboard.press('Enter');
  await page.waitForSelector('text=Maal stock mein jud gaya');
  check('cursor is ready for the next bill', (await focused()) === 'maal.purchase.supplier', await focused());

  let list = await products();
  check('purchase raised stock and created the new product', list['Amul Butter 500g'].stock === 32 && list['Parle-G 100g'].stock === 48, list);
  check('new product has its selling price and cost', list['Parle-G 100g'].unit_price === 5 && list['Parle-G 100g'].cost_price === 4.25, list['Parle-G 100g']);
  check('supplier dues are total less paid', (await suppliers())['Gupta Traders'] === 5404, await suppliers());

  // ---- paid in full with GST on top: nothing may stay due, not even a paisa
  await type('Sharma Agency', '');
  await type('parle', '3', '4.33');
  await at('maal.purchase.line.gst').first().fill('18');
  await at('maal.purchase.pay').selectOption('full');
  await at('maal.purchase.save').click();
  await page.waitForSelector('text=Sharma Agency ka bill ₹15.33, baaki ₹0');
  check('full payment leaves nothing due', (await suppliers())['Sharma Agency'] === 0, await suppliers());

  // ---- an answer lost on the way: the half-typed bill survives a reload and saves once
  await page.route('**/api/purchases', async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    await route.fetch();
    await route.abort();
  });
  await type('Gupta Traders', 'G-102');
  await type('parle', '10', '4');
  await at('maal.purchase.save').click();
  await page.waitForSelector('text=Yeh do baar nahi likha jayega');
  await page.unroute('**/api/purchases');
  await page.reload({ waitUntil: 'networkidle' });
  await page.locator('[data-agent-id="nav-maal"]').click();
  await at('maal.tab.purchase').click();
  await page.waitForSelector('text=adhoora bill wapas khula hai');
  check('typed bill is still there', (await at('maal.purchase.line.quantity').first().inputValue()) === '10');
  await at('maal.purchase.save').click();
  await page.waitForSelector('text=pehle hi save ho chuka tha');
  list = await products();
  check('retry did not add the stock twice', list['Parle-G 100g'].stock === 61, list['Parle-G 100g'].stock);

  // ---- cancel it
  await at('maal.past.open').first().click();
  await at('maal.past.cancel').click();
  await shoot('cancel');
  await at('maal.past.cancel_reason').fill('Galat bill');
  await at('maal.past.cancel_yes').click();
  await page.waitForSelector('text=Cancel ho chuki');
  check('cancel put stock and dues back', (await products())['Parle-G 100g'].stock === 51 && (await suppliers())['Gupta Traders'] === 5404);

  // ---- supplier payment
  await at('maal.tab.suppliers').click();
  await at('maal.supplier.pay').first().click();
  await at('maal.supplier.pay_amount').fill('404');
  await shoot('suppliers');
  await at('maal.supplier.pay_save').click();
  await page.waitForSelector('text=Gupta Traders ko ₹404 diya');
  check('cursor returns to the pay button', (await focused()) === 'maal.supplier.pay', await focused());
  check('payment reduced the dues', (await suppliers())['Gupta Traders'] === 5000, await suppliers());

  // ---- stock list, search by scan, count, history
  const bill = await call('POST', '/api/bills/commit', {
    customer_name: 'Walk-in',
    confirmed: true,
    items: [{ product_id: list['Parle-G 100g'].id, product_name: 'Parle-G 100g', quantity: 45, unit_price: 5 }],
  });
  await call('POST', '/api/products', { product_name: 'Surf Excel 1kg', unit_price: 220 });
  await at('maal.tab.stock').click();
  await page.waitForSelector('text=maal mangwana hai');
  const names = (await at('maal.stock.open').allInnerTexts()).map((text) => text.split('\n')[0]);
  check('out first, then low, then the rest', names.join() === 'Surf Excel 1kg,Parle-G 100g,Amul Butter 500g', names);
  check('rough advice is said plainly', (await screen.innerText()).includes('andaza kachcha hai'));
  await at('maal.stock.select_low').click();
  await shoot('stock');
  await at('maal.stock.order_list').click();
  const order = await at('maal.order.text').inputValue();
  check('order list is product and quantity', order === 'Surf Excel 1kg - 1 pcs\nParle-G 100g - 39 pcs', order);
  await shoot('order');
  await at('maal.back').click();

  await at('maal.stock.search').fill('8901262010016');
  await page.keyboard.press('Enter');
  await at('maal.count.value').fill('30');
  await at('maal.count.reason').selectOption({ label: 'Toot gaya ya kharab hua' });
  await at('maal.count.save').click();
  await page.waitForSelector('text=Stock ab 30 pcs hai');
  await page.waitForSelector('text=Ginti mein 2 kam nikle (Toot gaya ya kharab hua)');
  check('count is saved', (await products())['Amul Butter 500g'].stock === 30);
  await shoot('product');
  await at('maal.back').click();
  check('cursor returns to the search box', (await focused()) === 'maal.stock.search', await focused());
  const sold = (await call('GET', `/api/bills/${encodeURIComponent(bill.invoice_no)}`)).bill.lines[0];
  const { bill_return } = await call('POST', `/api/bills/${encodeURIComponent(bill.invoice_no)}/returns`, {
    items: [{ line_no: sold.line_no, quantity: 5 }],
    refund_mode: 'cash',
    reason: 'Kharab nikla',
    confirmed: true,
    idempotency_key: 'maal-e2e-return',
  });
  await at('maal.stock.search').fill('');
  await at('maal.stock.open').nth(1).click();
  await page.waitForSelector(`text=Bill ${bill.invoice_no} se 45 gaye`);
  await page.waitForSelector(`text=Grahak ne 5 wapas kiye (${bill_return.return_no})`);
  await at('maal.product.unit_price').fill('6');
  await at('maal.product.save').click();
  await page.waitForSelector('text=Badlav save ho gaya');
  const parle = (await products())['Parle-G 100g'];
  check('edit changed the price and nothing else', parle.unit_price === 6 && parle.cost_price !== null && parle.stock === 11, parle);
  await at('maal.back').click();
  check('cursor returns to the product', (await page.evaluate(() => document.activeElement?.textContent)).startsWith('Parle-G 100g'));

  // ---- Hindi
  await page.evaluate(() => window.dispatchEvent(new CustomEvent('sarthi:set-lang', { detail: { lang: 'hi' } })));
  await page.waitForSelector('text=माल मँगवाना है');
  await shoot('stock_hindi');
  await page.evaluate(() => window.dispatchEvent(new CustomEvent('sarthi:set-lang', { detail: { lang: 'hinglish' } })));

  // ---- staff
  const sent = [];
  page.on('response', async (r) => r.url().includes('/api/stock/status') && sent.push(await r.text()));
  await page.evaluate(() => window.dispatchEvent(new CustomEvent('sarthi:set-role', { detail: { role: 'staff' } })));
  await at('pin.value').fill('4071');
  await at('pin.again').fill('4071');
  await at('pin.save').click();
  await at('pin.noted').click();
  await at('maal.tab.purchase').waitFor({ state: 'detached' });
  await page.waitForSelector('text=Surf Excel 1kg');
  const staffText = await screen.innerText();
  check('staff see the stock but no cost, supplier or edit', !/kharid|supplier|naya maal|order list/i.test(staffText) && (await at('maal.stock.open').count()) === 0, staffText);
  check('cost never reached the staff screen', sent.length > 0 && !sent.some((s) => s.includes('cost_price')), sent.length);
  await shoot('staff');

  // Expected: the aborted save above.
  const unexpected = errors.filter((e) => !/ERR_FAILED/.test(e));
  check('no unexpected browser errors', unexpected.length === 0, unexpected);
} catch (e) {
  await page.screenshot({ path: `${dir}/fail.png`, fullPage: true });
  console.log('FAIL', e.message, errors);
  process.exitCode = 1;
} finally {
  await browser.close();
}
