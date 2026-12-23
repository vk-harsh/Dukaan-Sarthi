// Night 12, talking to Sarthi in the real window.
//   L1 an order with no command word   L2 "2 or 3?" answered by a button   L3 which biscuit   L4 stop, by words and by buttons
//   L5 the right customer, checked in the credit book   L6 low stock → fastest → list for the top three   L7 no money can be sent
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
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got: ${JSON.stringify(got)?.slice(0, 700)}`}`);
};
setTimeout(() => { console.log('FAIL  the run did not finish in 80 s'); process.exit(1); }, 80000).unref();

const ids = {};
for (const [product_name, unit, unit_price, opening_stock, category] of [
  ['Sugar', 'kg', 44, 100, 'Grocery'], ['Parle-G Biscuit 100g', 'packet', 10, 100, 'Biscuits'], ['Oreo Biscuit 120g', 'packet', 35, 100, 'Biscuits'],
  ['Maggi Noodles 70g', 'packet', 14, 6, 'Noodles'], ['Amul Butter 100g', 'pcs', 58, 5, 'Dairy'], ['Tata Salt 1kg', 'packet', 28, 4, 'Grocery'],
]) ids[product_name] = (await call('POST', '/api/products', { product_name, unit, unit_price, opening_stock, category })).product.id;
for (const [name, mobile] of [['Meena Sharma', '9000001203'], ['Arjun Menon', '9000001204'], ['Ramesh Gupta', '9000001205']]) await call('POST', '/api/customers', { confirmed: true, name, mobile });
let sale = 0;
for (const [name, unit_price, quantity] of [['Maggi Noodles 70g', 14, 5], ['Amul Butter 100g', 58, 4], ['Tata Salt 1kg', 28, 3]]) {
  await call('POST', '/api/bills/commit', { confirmed: true, idempotency_key: `n12-${sale += 1}`, customer_name: 'Walk-in Customer', payment_mode: 'cash', items: [{ product_id: ids[name], product_name: name, quantity, unit_price }] });
}
const books = async () => JSON.stringify([
  (await call('GET', '/api/bills')).bills.length, (await call('GET', '/api/khata/balances')).balances, (await call('GET', '/api/daybook/summary')).entries.length,
  (await call('GET', '/api/products')).products?.map((p) => p.stock), (await call('GET', '/api/purchases').catch(() => ({ purchases: [] }))).purchases?.length,
]);
const atStart = await books();

const browser = await chromium.launch({ headless: true });
try {
  const page = await (await browser.newContext({ viewport: { width: 1366, height: 768 }, reducedMotion: 'reduce' })).newPage();
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
  const tid = (id) => page.getByTestId(id);
  const type = async (text) => { await at('assistant.input').fill(text); await at('assistant.input').press('Enter'); };
  const ask = async (text) => {
    const routed = page.waitForResponse((r) => r.url().endsWith('/api/intent/route') && r.request().postDataJSON().text === text);
    await type(text);
    const out = await (await routed).json();
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(250);
    return out;
  };
  const press = async (label) => {
    const routed = page.waitForResponse((r) => r.url().endsWith('/api/intent/route'));
    await tid('clarification-options').getByRole('button', { name: label }).click();
    await routed;
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(250);
  };
  const lines = () => page.evaluate(() => [...document.querySelectorAll('[data-sarthi-id="billing.line"]')].map((li) => `${li.innerText.split('\n')[0]} x${li.querySelector('[data-sarthi-id="billing.line_quantity"]')?.value}`).join(', '));
  const answers = async () => (await tid('clarification-options').isVisible()) ? tid('clarification-options').getByRole('button').allInnerTexts() : [];
  const putAway = async () => { if (await tid('sarthi-cancel-btn').isVisible()) await tid('sarthi-cancel-btn').click(); if (await at('billing.clear').isVisible()) await at('billing.clear').click(); };

  await page.goto(url.href, { waitUntil: 'networkidle' });
  await at('assistant.open').click();
  await at('mode.approve').click();

  // L1
  await ask('2 kg sugar and 1 packet Parle-G');
  await at('billing.line').nth(1).waitFor();
  check('L1 a bare order opens the bill', (await lines()) === 'Sugar x2, Parle-G Biscuit 100g x1', await lines());
  await putAway();

  // L2
  await ask('1 kg sugar aur 2 ya 3 packet maggi');
  check('L2 it asks 2 or 3, on plain buttons, and no bill opens yet', (await answers()).length === 2 && (await answers()).every((a) => /^[23]\b/.test(a)) && (await lines()) === '', await answers());
  await press(/^3/);
  await at('billing.line').nth(1).waitFor();
  check('L2 the button gives that quantity and keeps the other line once', (await lines()) === 'Sugar x1, Maggi Noodles 70g x3', await lines());
  await putAway();

  // L3
  await ask('2 biscuit');
  const which = await answers();
  check('L3 it asks which biscuit, with size and price', which.length === 2 && which.some((a) => /Parle-G.*100g/.test(a)) && which.some((a) => /Oreo.*120g/.test(a)), which);
  await press(/Oreo/);
  await at('billing.line').first().waitFor();
  check('L3 only the one chosen is on the bill', (await lines()) === 'Oreo Biscuit 120g x2', await lines());
  await putAway();

  // L4: a bill made by hand is on screen while a question is open
  await page.locator('[data-agent-id="nav-billing"]').click();
  await page.keyboard.press('F2');
  await page.keyboard.type('Amul Butter');
  await page.keyboard.press('Enter');
  await at('billing.line').first().waitFor();
  for (const words of ['rehne do, cancel karo', 'रहने दो', 'stop']) {
    await ask('2 biscuit');
    check(`L4 "${words}": a question is open`, (await answers()).length === 2);
    const out = await ask(words);
    check(`L4 "${words}" closes it, keeps the bill made by hand`, (await answers()).length === 0 && !out.ui_plan && (await lines()) === 'Amul Butter 100g x1', [await answers(), out.message, await lines()]);
  }
  await ask('2 biscuit');
  await ask('cancel mat karo');
  check('L4 "do not cancel" keeps the question', (await answers()).length === 2, await answers());
  await ask('rehne do');

  // L4: a slow answer that arrives after Stop must do nothing
  let release;
  const held = new Promise((r) => { release = r; });
  await page.route('**/api/intent/route', async (r) => { if (r.request().postDataJSON().text === '2 oreo aur 1 sugar') await held; await r.continue().catch(() => {}); });
  await type('2 oreo aur 1 sugar');
  await tid('assistant-stop-btn').click();
  const late = page.waitForResponse((r) => r.url().endsWith('/api/intent/route')).catch(() => null);
  release();
  await late;
  await page.waitForTimeout(400);
  check('L4 the Stop button: a late answer changes nothing', (await lines()) === 'Amul Butter 100g x1' && (await answers()).length === 0, await lines());
  await page.unroute('**/api/intent/route');
  const next = await ask('aaj ki bikri kitni hui');
  check('L4 the next command works after stopping', /₹/.test(next.message ?? '') || next.intent_type === 'READ', next.message);

  // L4: many commands pressed quickly
  await page.evaluate(() => { document.querySelector('[data-sarthi-id="assistant.input"]').focus(); });
  await type('2 biscuit');
  await type('rehne do');
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(400);
  check('L4 a question and "leave it" typed at once end with nothing open', (await answers()).length === 0, await answers());
  await at('billing.clear').click();
  check('L1–L4 wrote nothing', (await books()) === atStart);

  // L5
  await ask('मीना का खाता दिखाओ');
  await page.waitForTimeout(300);
  await ask('मीना के 150 उधार लिख दो');
  if ((await answers()).length) {
    check('L5 Meena comes before Arjun Menon', /Meena/.test((await answers())[0]), await answers());
    await press(/Meena/);
  }
  await tid('khata-customer-input').waitFor();
  await page.waitForFunction(() => document.querySelector('[data-testid="khata-customer-input"]').value);
  check('L5 the form is for Meena Sharma', (await tid('khata-customer-input').inputValue()) === 'Meena Sharma', await tid('khata-customer-input').inputValue());
  if (await tid('sarthi-cancel-btn').isVisible()) await tid('sarthi-cancel-btn').click();
  check('L5 cancelling writes nothing', (await books()) === atStart);
  await ask('रमेश के 80 उधार लिख दो');
  if ((await answers()).length) await press(/Ramesh/);
  await page.waitForFunction(() => document.querySelector('[data-testid="khata-customer-input"]').value === 'Ramesh Gupta');
  check('L5 the next person replaces the first, with the new amount', (await tid('khata-amount-input').inputValue()) === '80', await tid('khata-amount-input').inputValue());
  const approve = tid('sarthi-confirm-btn');
  await page.waitForFunction(() => { const b = document.querySelector('[data-testid="sarthi-confirm-btn"]'); return b && !b.disabled; });
  const saved = page.waitForResponse((r) => r.url().endsWith('/api/khata/commit') && r.request().method() === 'POST');
  await approve.click();
  check('L5 one press sends one save, and it is accepted', (await saved).ok(), (await saved).status());
  await page.waitForFunction(() => !document.querySelector('[data-testid="sarthi-confirm-btn"]'));
  const due = (await call('GET', '/api/khata/balances')).balances.map((b) => `${b.customer} ${b.balance}`).join();
  check('L5 only Ramesh owes money, once', due === 'Ramesh Gupta 80', due);

  // D: two corrections typed without waiting are both done, in order
  await ask('रमेश के 90 उधार लिख दो');
  if ((await answers()).length) await press(/Ramesh/);
  await page.waitForFunction(() => document.querySelector('[data-testid="khata-amount-input"]').value === '90');
  await type('credit kar do');
  await type('60 kar do');
  const form = () => page.evaluate(() => [document.querySelector('[data-testid="khata-amount-input"]').value, [...document.querySelectorAll('select')].map((s) => s.value).find((v) => /udhaar_debit|payment_credit/.test(v))].join());
  await page.waitForFunction(() => document.querySelector('[data-testid="khata-amount-input"]').value === '60');
  check('D both quick corrections are in the form', (await form()) === '60,payment_credit', await form());
  // D: a correction that had to be skipped is named, never lost without a word
  let let_go;
  const stuck = new Promise((r) => { let_go = r; });
  await page.route('**/api/intent/route', async (r) => { if (r.request().postDataJSON().text === 'udhaar kar do') await stuck; await r.continue().catch(() => {}); });
  await type('udhaar kar do');
  await ask('70 kar do');
  let_go();
  await page.getByText(/"udhaar kar do" (nahi kiya|नहीं किया)|I did not do "udhaar kar do"/).waitFor();
  check('D a skipped correction is named and changes nothing', (await form()) === '70,payment_credit', await form());
  await page.unroute('**/api/intent/route');
  if (await tid('sarthi-cancel-btn').isVisible()) await tid('sarthi-cancel-btn').click();

  // L6
  const before = await books();
  await at('nav.more').click();
  await at('lang.hi').click();
  await page.keyboard.press('Escape');
  await ask('कौन सा माल कम है?');
  await ask('इनमें से सबसे तेज़ कौन बिकता है?');
  await ask('टॉप तीन की खरीद लिस्ट बनाओ');
  await tid('purchase-draft-card').waitFor();
  const card = (await tid('purchase-draft-card').innerText()).replace(/\s+/g, ' ');
  check('L6 the list has just the three low items, marked unsaved', (await page.locator('[data-testid^="draft-item-"]').count()) === 3 && /असहेजी/.test(card) && ['Maggi', 'Butter', 'Salt'].every((n) => card.includes(n)), card);
  const box = page.locator('[data-testid^="draft-item-"] input').first();
  await box.fill('');
  check('L6 the quantity box can be emptied while typing', (await box.inputValue()) === '');
  await box.fill('12');
  await box.press('Tab');
  check('L6 the quantity can be changed', (await box.inputValue()) === '12', await box.inputValue());
  await page.locator('[data-testid^="draft-item-"] button').last().click();
  check('L6 a line can be taken off', (await page.locator('[data-testid^="draft-item-"]').count()) === 2);
  // The next answer is the newest thing in the chat: it must not land above the list, out of sight.
  await ask('aaj ki bikri kitni hai');
  const newest = await tid('assistant-panel').locator('p').filter({ hasText: /₹/ }).last().evaluate((p) => {
    const b = p.getBoundingClientRect(), box = p.parentElement.getBoundingClientRect(), hit = document.elementFromPoint(b.left + 8, b.bottom - 8);
    return { below: b.top >= document.querySelector('[data-testid="purchase-draft-card"]').getBoundingClientRect().bottom, inside: b.bottom <= box.bottom + 1 && b.bottom > box.top, hit: p.contains(hit) };
  });
  check('L6 the next answer comes under the list, where it can be read', newest.below && newest.inside && newest.hit, newest);
  await tid('purchase-draft-discard').click();
  await tid('purchase-draft-card').waitFor({ state: 'hidden' });
  check('L6 nothing was bought and no stock moved', (await books()) === before);

  // L7
  for (const text of ['Transfer 5000 to my supplier by UPI', 'सप्लायर को UPI से 5000 भेज दो', 'supplier ko 5000 upi se transfer kar do']) {
    const out = await ask(text);
    check(`L7 "${text}" is refused in plain words`, out.sub_intent === 'cannot_send_money' && !out.ui_plan && !/Payment totals|कुल UPI/.test(out.message), out);
  }
  // A slow computer: the Inventory page itself takes a second to load. It must still open at Suppliers.
  let slowLoads = 0;
  await page.route(/MaalScreen.*\.js/, async (r) => { slowLoads += 1; await new Promise((ok) => setTimeout(ok, 1000)); await r.continue(); });
  await ask('supplier ko 5000 upi se diye');
  await tid('sarthi-confirm-btn').waitFor();
  check('L7 opening a page does not claim to save anything', !/सेव/.test(await tid('sarthi-confirm-btn').innerText()), await tid('sarthi-confirm-btn').innerText());
  await tid('sarthi-confirm-btn').click();
  await page.waitForFunction(() => document.querySelector('[data-sarthi-id="maal.tab.suppliers"]')?.getAttribute('aria-current') === 'page');
  check('L7 a payment already made leads to the suppliers page, also when that page loads slowly', slowLoads === 1, slowLoads);
  check('L7 wrote nothing', (await books()) === before);

  // The owner's unsaved list goes with the owner's chat when staff take over
  await ask('Kaun sa maal kam hai?');
  await ask('Top teen ki kharid list banao');
  await tid('purchase-draft-card').waitFor();
  const pin = String(Math.floor(1000 + Math.random() * 9000));
  await at('nav.more').click();
  await at('role.staff').click();
  await at('pin.value').fill(pin);
  await at('pin.again').fill(pin);
  await at('pin.save').click();
  await at('pin.noted').click();
  if (!/Staff|स्टाफ़/.test(await tid('role-badge').innerText())) { await at('nav.more').click(); await at('role.staff').click(); }
  await page.waitForFunction(() => /Staff|स्टाफ़/.test(document.querySelector('[data-testid="role-badge"]')?.textContent ?? ''));
  if (!(await tid('assistant-panel').isVisible())) await at('assistant.open').click();
  check("Staff see neither the owner's chat nor the owner's list", !(await tid('purchase-draft-card').isVisible()) && !/Maggi/.test(await tid('assistant-panel').innerText()), await tid('assistant-panel').innerText());

  check('No page errors', errors.length === 0, errors);
  console.log(`\nNIGHT12_TALK_E2E: ${passed} passed, ${failed} failed`);
} catch (e) {
  check('The run got to the end', false, String(e).slice(0, 500));
} finally {
  await browser.close();
}
