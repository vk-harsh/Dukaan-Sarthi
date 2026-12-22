// Night 10: the bill's search box. A number in front of a name is how many, whatever digits the name has,
// and a scan made before the product list has opened is kept.
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const api = url.searchParams.get('api_base');
const headers = { 'X-Dukaan-Token': url.searchParams.get('launch_token'), 'Content-Type': 'application/json' };
let passed = 0, failed = 0;
const check = (name, ok, got) => { if (ok) passed += 1; else { failed += 1; process.exitCode = 1; } console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got: ${JSON.stringify(got)}`}`); };
setTimeout(() => { console.log('FAIL  the run did not finish in 70 s'); process.exit(1); }, 70000).unref();

for (const [product_name, unit_price, barcode] of [['Biskut Gold 250g', 25, '8900000000017'], ['Biskut Mitha 100g', 10, '8900000000024'], ['Aata Lal 5kg', 228], ['Aata Lal 10kg', 435], ['Toffee 5 Star', 5], ['7 Up 750ml', 40]]) {
  const r = await fetch(`${api}/api/products`, { method: 'POST', headers, body: JSON.stringify({ product_name, unit_price, barcode, opening_stock: 50 }) });
  if (!r.ok) throw new Error(await r.text());
}
const browser = await chromium.launch();
const page = await (await browser.newContext({ viewport: { width: 1024, height: 768 } })).newPage();
page.setDefaultTimeout(8000);
const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
const total = async () => (await page.locator('body').innerText()).match(/Total\s*(₹[\d,.]+)/)?.[1];
const type = async (text) => { await at('billing.search').fill(text); await at('billing.search').press('Enter'); await page.waitForTimeout(150); };
try {
  let open;
  const held = new Promise((r) => { open = r; });
  await page.route('**/api/bills/catalog*', async (route) => { await held; await route.continue(); });
  await page.goto(url.href, { waitUntil: 'domcontentloaded' });
  await at('nav.more').click();
  await at('lang.en').click();
  await page.keyboard.press('Escape');
  await at('nav.billing').click();
  await type('8900000000017');
  await type('2 biskut mitha');
  await type('8999999999999');
  check('scans made before the list opens are shown as waiting', /waiting/i.test(await page.locator('main').innerText()));
  open();
  await page.waitForTimeout(1200);
  check('they are on the bill once it opens', (await total()) === '₹45', await total());
  check('one that is not in the list is named, not dropped', (await page.locator('main').innerText()).includes('8999999999999'));

  const cases = [
    ['2 biskut gold', '₹50', 'two of a pack whose name has a 2 in it'],
    ['5 aata lal 10', '₹2,175', 'five of the 10kg bag'],
    ['5 kg aata', '₹228', 'the 5kg bag, once'],
    ['5 star', '₹5', 'a name that has the number in it, once'],
    ['7 up', '₹40', 'a name that starts with the number, once'],
    ['3 7 up', '₹120', 'three of that name'],
    ['2.5 biskut mitha', '₹25', 'part quantities as before'],
  ];
  for (const [text, want, what] of cases) {
    if (await at('billing.clear').count()) await at('billing.clear').click();
    const yes = page.locator('dialog[open]').getByRole('button').first();
    if (await yes.count()) await yes.click();
    await type(text);
    check(`"${text}" is ${what}`, (await total()) === want, await total());
  }
  await type('2 biskut gold');
  check('the note under the total says how many', /2 × Biskut Gold 250g/.test(await page.locator('main').innerText()));
} catch (e) {
  check('the run finished', false, e.message.slice(0, 400));
} finally {
  await browser.close();
}
console.log(`\nNIGHT10_COUNTER_E2E: ${passed} passed, ${failed} failed`);
