// Night 12, what the shopkeeper sees (90-day demo shop, E2E_SEED_DAYS=90).
//   L8  money in "More analysis" has at most two decimals
//   L9  Inventory's order list, Reports and Sarthi give the same quantities
//   L11 long names in the credit book are readable in large text, in both themes, by keyboard and on touch
//   L12 the shop name in the menu follows the saved name; a refused save changes nothing
//   L13 the open assistant covers nothing at four sizes, and saving a bill beside it saves one bill
//   "Cancel bill" opens the reviewed cancel dialog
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

const LONG = ['श्रीमती लक्ष्मीनारायणी विश्वनाथन कृष्णमूर्ति', 'Mohammed Abdulrahman Siddiqui (Shop 14, Lajpat Nagar)'];
for (const [i, name] of LONG.entries()) {
  await call('POST', '/api/khata/commit', { confirmed: true, idempotency_key: `n12-${i}`, customer: name, item: 'Udhaar', action: 'udhaar_debit', amount: 98765.5, quantity: 1, unit: 'unit' });
}

const browser = await chromium.launch({ headless: true });
const errors = [];
const open = async (width, height, more = {}) => {
  const context = await browser.newContext({ viewport: { width, height }, reducedMotion: 'reduce', ...more });
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  page.on('pageerror', (e) => errors.push(e.message));
  const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
  await page.goto(url.href, { waitUntil: 'networkidle' });
  const set = async (id) => { await at('nav.more').click(); await at(id).click(); await page.keyboard.press('Escape'); };
  const nav = async (name) => { await page.locator(`[data-agent-id="nav-${name}"]`).click(); await page.waitForLoadState('networkidle'); };
  return { context, page, at, set, nav };
};
/** Is the middle of this element really what a click there would hit, and is all of it inside the window? */
const reachable = (locator) => locator.evaluate((el) => {
  el.scrollIntoView({ block: 'nearest' });
  const b = el.getBoundingClientRect();
  const points = [[0.5, 0.5], [0.04, 0.5], [0.96, 0.5]].map(([x, y]) => document.elementFromPoint(b.left + b.width * x, b.top + b.height * y));
  return b.left >= 0 && b.right <= innerWidth && b.top >= 0 && b.bottom <= innerHeight + 1 && points.every((p) => p && (el.contains(p) || p.contains(el)));
});

const money = async () => {
  const { page, at, nav, set, context } = await open(1366, 768);
  await set('lang.en');
  await nav('insights');
  await page.getByRole('button', { name: 'More analysis' }).click();
  for (const ask of ['profit by product', 'What sold the most?']) {
    await at('input.ask_business').fill(ask);
    await at('hisaab.ask').click();
    await page.locator('[data-agent-id="inline-direct-answer"]').waitFor();
    await page.waitForLoadState('networkidle');
    const text = await page.locator('main').innerText();
    const long = text.match(/₹?-?\d[\d,]*\.\d{4,}/g) ?? [];
    check(`L8 "${ask}" shows no long decimals`, long.length === 0 && !/NaN|undefined/.test(text), long);
  }
  await context.close();
};

const orders = async () => {
  const { page, at, nav, set, context } = await open(1366, 768);
  await set('lang.en');
  await nav('maal');
  await page.getByRole('button', { name: /select all low/i }).click();
  await page.getByRole('button', { name: /order list/i }).click();
  await page.locator('textarea').first().waitFor();
  const list = await page.locator('textarea').first().inputValue();
  const inventory = Object.fromEntries(list.split('\n').map((l) => l.match(/^(.*) - ([\d.,]+) /)).filter(Boolean).map((m) => [m[1], Number(m[2].replace(',', ''))]));
  await page.keyboard.press('Escape');
  await nav('insights');
  const card = page.getByTestId('demand-reorder-card');
  await card.waitFor();
  const reports = Object.fromEntries((await card.locator('li').allInnerTexts()).map((t) => t.split('\n')).map((t) => [t[0], parseFloat(t[t.length - 1])]));
  await at('assistant.open').click();
  await at('assistant.input').fill('What should I reorder?');
  await at('assistant.input').press('Enter');
  await page.getByText(/Suggested reorders/).waitFor();
  const said = await page.getByText(/Suggested reorders/).innerText();
  const sarthi = Object.fromEntries([...said.matchAll(/([A-Z][^(;]*?) \([^)]*?order ([\d.]+) /g)].map((m) => [m[1].replace(/^[^]*Suggested reorders: /, '').trim(), Number(m[2])]));
  const names = Object.keys(reports);
  check('L9 Reports lists items with the same quantity as Inventory', names.length > 0 && names.every((n) => reports[n] === inventory[n]), { inventory, reports });
  check('L9 Sarthi gives the same quantities', Object.keys(sarthi).length >= 5 && Object.keys(sarthi).every((n) => sarthi[n] === inventory[n]), { inventory, sarthi, said });
  await context.close();
};

const forecast = async () => {
  const { page, at, nav, set, context } = await open(1366, 768);
  await set('lang.en');
  await nav('insights');
  const card = page.getByTestId('forecast-eval-card');
  await page.getByTestId('week-forecast').waitFor();
  const n = (text) => Number(text.replace(/[^\d.]/g, ''));
  const shown = { tomorrow: n(await page.getByTestId('tomorrow-forecast').innerText()), week: n(await page.getByTestId('week-forecast').innerText()), mean: n((await page.getByTestId('week-daily-mean').innerText()).split(' ')[0]) };
  const day = (add) => { const d = new Date(); d.setDate(d.getDate() + add); return d; };
  const short = (d) => new RegExp(`\\b0?${d.getDate()} ${d.toLocaleString('en', { month: 'short' })}`);
  const text = await card.innerText();
  check('Forecast: Reports dates tomorrow and the week', [day(1), day(7)].every((d) => short(d).test(text)), text.slice(0, 400));
  await at('assistant.open').click();
  const said = async (q, find) => { await at('assistant.input').fill(q); await at('assistant.input').press('Enter'); await page.getByText(find).last().waitFor(); return [...(await page.getByText(find).last().innerText()).matchAll(/₹([\d,.]*\d)/g)].map((m) => n(m[1])); };
  const one = await said("What are tomorrow's expected sales?", /Expected sales for tomorrow/);
  const seven = await said('Expected sales for the next 7 days', /Expected sales for next 7 days/);
  check('Forecast: Sarthi says the same tomorrow, week and daily mean', one[0] === shown.tomorrow && seven[0] === shown.week && seven[1] === shown.mean, { shown, one, seven });
  const api = await Promise.all([1, 7, 14].map((h) => call('GET', `/api/forecast/sales?days=${h}&lang=en`)));
  check('Forecast: the service gives them for 1, 7 and 14 days alike', api.every((r) => r.tomorrow.expected === shown.tomorrow && r.week.expected === shown.week), api.map((r) => [r.tomorrow, r.week]));
  await context.close();
};

const names = async () => {
  for (const [w, h, theme, hasTouch] of [[1024, 768, 'light', false], [1024, 768, 'dark', true], [1366, 768, 'light', false]]) {
    const { page, set, nav, context } = await open(w, h, { hasTouch });
    if (theme === 'dark') await set('theme.dark');
    await set('text.large');
    await nav('shop');
    await page.getByTestId('khata-due').first().waitFor();
    for (const zoom of [1, 1.25]) {
      await page.evaluate((z) => { document.body.style.zoom = z; }, zoom);
      for (const name of LONG) {
        const row = page.getByTestId('khata-due').filter({ hasText: name });
        await row.scrollIntoViewIfNeeded();
        const seen = await row.evaluate((el, full) => {
          const span = el.querySelector('span span');
          const lines = new Set([...document.createRange().constructor === Range ? (() => { const r = document.createRange(); r.selectNodeContents(span); return [...r.getClientRects()].map((b) => Math.round(b.top)); })() : []]).size;
          const longest = Math.max(...full.split(' ').map((word) => { const c = span.cloneNode(); c.textContent = word; c.style.cssText = 'position:absolute;white-space:nowrap'; span.append(c); const v = c.getBoundingClientRect().width; c.remove(); return v; }));
          const box = span.getBoundingClientRect(), out = el.getBoundingClientRect();
          return { whole: span.innerText === full, wordFits: longest <= box.width + 1, lines, clipped: span.scrollWidth > span.clientWidth + 1 || box.right > out.right || box.bottom > out.bottom || getComputedStyle(span).textOverflow === 'ellipsis' };
        }, name);
        check(`L11 ${w} ${theme} x${zoom} "${name.slice(0, 14)}…" is whole, no word is cut`, seen.whole && seen.wordFits && !seen.clipped && seen.lines <= 4, seen);
      }
    }
    await page.evaluate(() => { document.body.style.zoom = 1; });
    const row = page.getByTestId('khata-due').filter({ hasText: LONG[0] });
    if (hasTouch) await row.tap();
    else { await row.focus(); await page.keyboard.press('Enter'); }
    check(`L11 ${w} ${theme} the row opens by ${hasTouch ? 'touch' : 'keyboard'} with the full name`, (await page.getByTestId('khata-customer-input').inputValue()) === LONG[0]);
    check(`L11 ${w} ${theme} nothing runs off the side`, (await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)) <= 1);
    await context.close();
  }
};

const shopName = async () => {
  const { page, at, nav, set, context } = await open(1366, 768);
  await set('lang.en');
  const menu = page.getByTestId('shop-name');
  const was = await menu.innerText();
  await at('nav.more').click();
  await nav('settings');
  const field = page.getByLabel('Shop name');
  let loads = 0;
  page.on('framenavigated', () => { loads += 1; });
  await page.route('**/api/shop/profile', (r) => (r.request().method() === 'POST' ? r.fulfill({ status: 500, body: '{"detail":"disk full"}' }) : r.continue()));
  await field.fill('Not Kept Store');
  await at('settings.shop.save').click();
  await page.getByText(/disk full|could not|try again/i).first().waitFor();
  check('L12 a refused save leaves the menu name alone', (await menu.innerText()) === was, await menu.innerText());
  await page.unroute('**/api/shop/profile');
  const long = 'Shree Ganesh Kirana, General Store aur Daily Needs, Sector 21';
  await field.fill(`  ${long}  `);
  await at('settings.shop.save').click();
  await page.waitForFunction((t) => document.querySelector('[data-testid="shop-name"]')?.textContent === t, long);
  check('L12 the menu shows the saved name at once, trimmed, without a reload', loads === 0, loads);
  check('L12 a long name stays inside the menu', await menu.evaluate((el) => el.getBoundingClientRect().right <= el.closest('aside').getBoundingClientRect().right));
  await field.fill('   ');
  await at('settings.shop.save').click();
  await page.waitForTimeout(400);
  check('L12 a blank name is not kept', (await menu.innerText()) === long && (await call('GET', '/api/shop/profile')).shop_name === long);
  await page.reload({ waitUntil: 'networkidle' });
  check('L12 and it is still there after a reload', (await menu.innerText()) === long);
  check('English is still chosen after opening again, on screen and for Sarthi', (await page.evaluate(() => document.documentElement.lang)) === 'en' && !/[\u0900-\u097F]/.test(await page.locator('main').innerText()));
  await context.close();
};

const beside = async () => {
  for (const [w, h, big, lang] of [[1024, 768, true, 'lang.hi'], [1366, 768, false, 'lang.en'], [1600, 900, true, 'lang.hi'], [1920, 1080, false, 'lang.hinglish']]) {
    const { page, at, set, nav, context } = await open(w, h);
    const size = `${w}x${h}${big ? ' large' : ''}`;
    await set(lang);
    if (big) await set('text.large');
    await nav('billing');
    await page.keyboard.type('Aashirvaad Atta 5kg');
    await page.keyboard.press('Enter');
    await at('billing.line').first().waitFor();
    await at('assistant.open').click();
    await page.getByTestId('assistant-panel').waitFor();
    const parts = { total: at('billing.total'), quantity: at('billing.line_quantity').first(), rate: at('billing.line_rate').first(), clear: at('billing.clear'), save: at('billing.save') };
    const covered = async () => { const bad = []; for (const [n, l] of Object.entries(parts)) if (!(await reachable(l))) bad.push(n); return bad; };
    check(`L13 ${size} open: every bill control can be seen and clicked`, (await covered()).length === 0, await covered());
    check(`L13 ${size} open: nothing runs off the side`, (await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)) <= 1);
    check(`L13 ${size} open: Sarthi's own box can be used`, await reachable(at('assistant.input')));
    await page.getByTestId('assistant-minimize-btn').click();
    await page.waitForFunction(() => document.activeElement?.getAttribute('data-testid') === 'assistant-expand-btn');
    check(`L13 ${size} small: every bill control can be seen and clicked`, (await covered()).length === 0, await covered());
    check(`L13 ${size} small: focus is on the button that opens it again`, true);
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => document.activeElement?.getAttribute('data-sarthi-id') === 'assistant.input');
    if (w === 1024) {
      // An Enter that is not on Save, and a typed "yes", save nothing. One press of Save saves one bill.
      const newest = async () => (await call('GET', '/api/bills')).bills[0].invoice_no;
      const number = (no) => Number(no.split(/\D/).pop());
      const before = await newest();
      await page.keyboard.press('Enter');
      await at('assistant.input').fill('haan, save kar do');
      await page.keyboard.press('Enter');
      await page.waitForLoadState('networkidle');
      await page.waitForTimeout(500);
      check('L13 Enter elsewhere and a typed yes save nothing', (await newest()) === before);
      if (await page.getByTestId('sarthi-cancel-btn').isVisible()) await page.getByTestId('sarthi-cancel-btn').click();
      await at('billing.save').click();
      await page.waitForFunction(() => !document.querySelector('[data-sarthi-id="billing.line"]'));
      check('L13 Save beside the open assistant saves one bill', number(await newest()) === number(before) + 1, [before, await newest()]);
    }
    await at('assistant.input').fill('');
    await at('assistant.input').press('Escape');
    await page.getByTestId('assistant-panel').waitFor({ state: 'hidden' });
    await page.waitForFunction(() => document.activeElement?.getAttribute('data-agent-id') === 'asistent-toggle');
    check(`L13 ${size} Escape puts Sarthi away and focus goes back to its button`, true);
    await context.close();
  }
};

const cancelBill = async () => {
  const { page, at, nav, set, context } = await open(1366, 768);
  await set('lang.en');
  await nav('billing');
  const kept = (await call('GET', '/api/bills')).bills.filter((b) => !b.is_cancelled).length;
  await at('btn.cancel_bill').first().click();
  const dialog = page.locator('dialog[open]');
  await dialog.waitFor();
  check('"Cancel" on a bill opens a review that needs a reason', /Cancel bill/.test(await dialog.innerText()));
  await dialog.locator('button[type="submit"]').click();
  check('Without a reason nothing is cancelled', (await call('GET', '/api/bills')).bills.filter((b) => !b.is_cancelled).length === kept);
  await page.keyboard.press('Escape');
  await dialog.waitFor({ state: 'hidden' });
  await context.close();
};

try {
  const jobs = { money, orders, forecast, names, shopName, beside, cancelBill };
  const only = process.env.E2E_ONLY?.split(',');
  for (const [name, job] of Object.entries(jobs)) {
    if (only && !only.includes(name)) continue;
    await job().catch((e) => check(`${name} ran to the end`, false, String(e).slice(0, 600)));
  }
  check('No page errors', errors.length === 0, errors);
  console.log(`\nNIGHT12_SCREENS_E2E: ${passed} passed, ${failed} failed`);
} finally {
  await browser.close();
}
