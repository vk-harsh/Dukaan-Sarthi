// Menu, Home and Hisaab in a real browser, against the real backend. Run: python scripts/run_playwright_e2e.py home_e2e.mjs
import fs from 'node:fs';
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const api = url.searchParams.get('api_base');
const token = url.searchParams.get('launch_token');
const dir = process.env.E2E_SCREENSHOT_DIR;
fs.mkdirSync(dir, { recursive: true });

const call = async (method, path, body) => {
  const r = await fetch(api + path, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Dukaan-Token': token },
    body: body && JSON.stringify(body),
  });
  const j = await r.json();
  if (!r.ok) throw new Error(`${path}: ${JSON.stringify(j)}`);
  return j;
};
const check = (name, ok, got) => {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : '  got: ' + JSON.stringify(got)}`);
  if (!ok) process.exitCode = 1;
};
const bill = (name, quantity, unit_price, rest = {}) =>
  call('POST', '/api/bills/commit', {
    customer_name: 'Walk-in',
    payment_mode: 'cash',
    confirmed: true,
    items: [{ product_name: name, quantity, unit_price }],
    ...rest,
  });

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
page.setDefaultTimeout(8000);
const errors = [];
let expectErrors = false;
page.on('console', (m) => m.type() === 'error' && !expectErrors && errors.push(`${m.text()} ${m.location().url}`));
page.on('pageerror', (e) => errors.push(String(e)));
const scripts = [];
page.on('request', (r) => r.url().endsWith('.js') && scripts.push(r.url().split('/').pop()));

const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
const nav = (name) => page.locator(`[data-agent-id="nav-${name}"]`);
const amount = async (locator) => Number((await locator.innerText()).replace(/[₹,]/g, ''));
const fits = async (name) => {
  for (const [width, height] of [[1024, 768], [1280, 720]]) {
    await page.setViewportSize({ width, height });
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    check(`${name} fits ${width}x${height}`, wide <= 0, wide);
    await page.screenshot({ path: `${dir}/${name}_${width}.png`, fullPage: true });
  }
};
const focused = () => page.evaluate(() => document.activeElement?.getAttribute('data-sarthi-id'));
const open = async () => {
  await page.goto(url.href, { waitUntil: 'networkidle' });
  await at('section.dashboard_kpis').waitFor();
};

try {
  // ---- a shop that opened today
  await open();
  await page.locator('[data-testid="first-steps"]').waitFor();
  check('new shop sees first steps, not zeros', (await page.locator('[data-testid="home-sales"]').count()) === 0);
  check('charts are not loaded for the first screen', !scripts.some((s) => s.startsWith('HisaabScreen')), scripts);
  check('assistant panel starts closed', !(await page.locator('[data-testid="assistant-panel"]').isVisible()));
  check('menu has five screens', (await page.locator('aside nav button').allInnerTexts()).join() === 'Home,Bill,Maal,Khata,Hisaab');
  await fits('home_new');
  await nav('insights').click();
  await at('hisaab.first_bill').waitFor();
  await fits('hisaab_new');
  await nav('dashboard').click();
  await at('home.first.maal').click();
  await at('maal.screen').waitFor();

  // ---- a running shop
  await call('POST', '/api/products', { product_name: 'Aata 10kg', unit_price: 400, cost_price: 350, opening_stock: 20, category: 'Grocery' });
  await call('POST', '/api/products', { product_name: 'Sabun', unit_price: 40, opening_stock: 3, reorder_level: 5 });
  const first = await bill('Aata 10kg', 3, 400);
  await bill('Sabun', 1, 40, { payment_mode: 'upi' });
  await bill('Aata 10kg', 1, 400, { payment_mode: 'udhaar', customer_name: 'Ramesh' });
  await open();
  const home = await call('GET', '/api/home');
  check('today sales match the bills', (await amount(page.locator('[data-testid="home-sales"]'))) === 1640 && home.sales === 1640, home.sales);
  check('cash, udhaar and low stock match', (await at('home.cash').innerText()).includes('₹1,200') &&
    (await at('home.khata').innerText()).includes('₹400') &&
    (await at('home.low_stock').innerText()).includes('1 cheez'), await at('home.cash').innerText());
  const jobs = await call('GET', '/api/home/jobs');
  check("every one of today's jobs is shown with its reason", (await page.locator('[data-testid="home-jobs"] li').count()) === jobs.jobs.length && jobs.jobs.length > 0 &&
    (await page.locator('[data-testid="home-jobs"]').innerText()).includes(jobs.jobs[0].reason), jobs);
  await fits('home');

  for (const [id, shown] of [
    ['home.new_bill', at('billing.pos')],
    ['home.add_udhaar', at('form.khata_add')],
    ['home.stock_in', page.locator('[data-sarthi-id="maal.tab.purchase"][aria-current="page"]')],
    ['home.cash', page.locator('input[placeholder*="Note"]')],
    ['home.khata', at('form.khata_add')],
    ['home.low_stock', page.locator('[data-sarthi-id="maal.tab.stock"][aria-current="page"]')],
    ['home.open_hisaab', at('hisaab.sales')],
  ]) {
    await nav('dashboard').click();
    await at(id).click();
    check(`${id} opens its screen`, await shown.first().waitFor().then(() => true, () => false));
  }

  // ---- the same numbers in Hisaab
  const total = page.locator('[data-testid="hisaab-total"]');
  check('hisaab total matches', (await amount(total)) === 1640, await total.innerText());
  const profit = await page.locator('[data-testid="hisaab-profit"]').innerText();
  check('profit says how much of the sales it covers', profit.includes('₹200') && profit.includes('97%'), profit);
  check('forecast says why there is none yet', (await page.locator('[data-testid="forecast-message"]').innerText()).length > 10);
  await at('hisaab.numbers').click();
  check('numbers can be read without the chart', (await at('hisaab.sales').locator('tr').allInnerTexts()).join().includes('₹1,640'));
  check('the chart starts at the first bill, not at weeks of zero', (await at('hisaab.sales').locator('tbody tr').count()) === 1);
  await fits('hisaab');

  await call('POST', `/api/bills/${first.invoice_no}/returns`, {
    items: [{ line_no: 0, quantity: 1 }], refund_mode: 'cash', reason: 'phata hua', confirmed: true, idempotency_key: 'home-e2e',
  });
  await at('hisaab.days.7').focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => document.querySelector('[data-testid="hisaab-total"]').textContent === '₹1,240');
  check('a returned item lowers the sales', true);
  const bars = async (id) => (await at(id).locator('li').allInnerTexts()).map((r) => r.replace(/\n+/g, ' '));
  check('payments add up to the sales', (await bars('hisaab.payments')).join().includes('₹800') && (await bars('hisaab.payments')).join().includes('₹400') && (await bars('hisaab.payments')).join().includes('₹40') && (await bars('hisaab.payments')).join().includes('Cash') && (await bars('hisaab.payments')).join().includes('Udhaar') && (await bars('hisaab.payments')).join().includes('UPI'), await bars('hisaab.payments'));
  await at('hisaab.products.action').click();
  await at('maal.screen').waitFor();

  // ---- a day that was never closed. Bills cannot be back-dated, so only the list of days is altered here.
  await page.route('**/api/hisaab?*', async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.by_day.at(-2).total = 500;
    await route.fulfill({ response, json: data });
  });
  await nav('insights').click();
  await at('hisaab.close_day').waitFor();
  await at('hisaab.close_day.counted').fill('25');
  check('missing or extra cash is shown before saving', (await at('hisaab.close_day').innerText()).includes('₹25 zyada'));
  await at('hisaab.close_day.save').click();
  await page.locator('text=ka hisaab band ho gaya').waitFor();
  const yesterday = (await call('GET', '/api/hisaab?days=2')).by_day[0].business_date;
  check('the day is closed', (await call('GET', `/api/daybook/summary?business_date=${yesterday}`)).is_closed);
  await page.unroute('**/api/hisaab?*');

  // ---- "Aur" menu: keyboard, and choices that survive a restart
  await at('nav.more').focus();
  await page.keyboard.press('Enter');
  await at('lang.hi').waitFor();
  await page.keyboard.press('Escape');
  check('Esc closes the menu and returns the cursor', (await at('lang.hi').count()) === 0 && (await focused()) === 'nav.more', await focused());
  await at('nav.more').click();
  await at('lang.hi').click();
  await at('theme.dark').click();
  await page.screenshot({ path: `${dir}/more_menu.png` });
  await open();
  check('language and dark mode are remembered', (await nav('insights').innerText()) === 'हिसाब' && (await page.evaluate(() => document.documentElement.classList.contains('dark'))));
  await fits('home_hindi_dark');
  await nav('insights').click();
  await at('hisaab.sales').waitFor();
  await fits('hisaab_hindi_dark');
  await at('nav.more').click();
  await at('lang.hinglish').click();

  // ---- settings: the places "naam likho" and "backup lo" lead to
  await nav('settings').click();
  await at('settings.shop.shop_name').fill('Gupta Store');
  await at('settings.shop.save').click();
  await page.locator('text=Agle bill par yahi chhapega').waitFor();
  check('shop name is saved', (await call('GET', '/api/shop/profile')).shop_name === 'Gupta Store');
  await at('settings.backup').click();
  await page.locator('text=Backup ho gaya').waitFor();
  check('backup is made', (await call('GET', '/api/backups')).backups.length > 0);
  check('kind of shop can be chosen', (await at('packs.picker').locator('button').count()) > 1);

  // ---- staff
  await at('nav.more').click();
  await at('role.staff').click();
  await at('pin.value').fill('1234');
  await at('pin.again').fill('1234');
  await at('pin.save').click();
  check('an easy PIN is refused', await page.locator('text=koi bhi pehchaan lega').waitFor().then(() => true, () => false));
  await at('pin.value').fill('4071');
  await at('pin.again').fill('4071');
  await at('pin.save').click();
  const recovery = await at('pin.recovery').innerText();
  await fits('pin_recovery');
  await at('pin.noted').click();
  await page.locator('[data-testid="role-badge"]:has-text("Staff")').waitFor();
  check('staff leave the owner-only screen', await at('section.dashboard_kpis').waitFor().then(() => true, () => false));
  check('staff are not offered purchases', (await at('home.stock_in').count()) === 0);
  await nav('insights').click();
  await at('hisaab.sales').waitFor();
  check('staff see no profit', !/munafa|profit|kharid/i.test(await page.locator('main').innerText()), await page.locator('main').innerText());
  await fits('hisaab_staff');

  // ---- staff cannot become owner without the PIN, not even after a restart
  await page.evaluate(() => sessionStorage.clear());
  await open();
  const badge = (who) => page.locator(`[data-testid="role-badge"]:has-text("${who}")`).waitFor().then(() => true, () => false);
  check('staff stays staff after a restart', await badge('Staff'));
  expectErrors = true;
  await at('nav.more').click();
  await at('role.owner').click();
  await at('pin.value').fill('1234');
  await at('pin.value').press('Enter');
  check('a wrong PIN is refused', await page.locator('text=PIN galat hai').waitFor().then(() => true, () => false));
  await at('pin.forgot').click();
  await at('pin.code').fill(recovery);
  await at('pin.value').fill('8062');
  await at('pin.again').fill('8062');
  await at('pin.save').click();
  check('the recovery code changes after use', (await at('pin.recovery').innerText()) !== recovery);
  await at('pin.noted').click();
  check('the recovery code opens the owner role', await badge('Maalik'));

  // ---- one part fails, the rest stays
  expectErrors = true;
  await page.route(/\/api\/(home\/jobs|forecast\/sales)/, (route) => route.abort());
  await open();
  await page.locator('[data-testid="jobs-missing"]').waitFor();
  check('home works without the jobs', (await amount(page.locator('[data-testid="home-sales"]'))) === 1240);
  await nav('insights').click();
  await page.locator('[data-testid="forecast-missing"]').waitFor();
  check('hisaab works without the forecast', (await amount(total)) === 1240);
  await page.route(/\/api\/home$/, (route) => route.abort());
  await open();
  check('a failed home offers another try', await page.getByRole('button', { name: 'Dobara koshish' }).waitFor().then(() => true, () => false));
  check('no NaN or undefined on the screen', !/NaN|undefined/.test(await page.locator('body').innerText()));
  check('no unexpected browser errors', errors.length === 0, errors);
} catch (e) {
  check('the run finished', false, String(e));
  await page.screenshot({ path: `${dir}/failure.png` });
} finally {
  await browser.close();
}
