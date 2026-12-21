// Night 2 E2E: Complete English language flows, persistence, backend English, staff restrictions, and 3-language responsive matrix.
// Run via: python scripts/run_playwright_e2e.py english_e2e.mjs  (NIGHT2_GROUP=flows|responsive)
import fs from 'node:fs';
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const api = url.searchParams.get('api_base');
const token = url.searchParams.get('launch_token');
const dir = process.env.E2E_SCREENSHOT_DIR;
const group = process.env.NIGHT2_GROUP || 'flows';
fs.mkdirSync(dir, { recursive: true });

let passed = 0;
let failed = 0;

const check = (name, ok, got) => {
  if (ok) {
    passed += 1;
    console.log(`PASS  ${name}`);
  } else {
    failed += 1;
    process.exitCode = 1;
    console.log(`FAIL  ${name}  got: ${JSON.stringify(got)}`);
  }
};

const call = async (method, path, body, sessionId) => {
  const headers = { 'Content-Type': 'application/json', 'X-Dukaan-Token': token };
  if (sessionId) headers['X-Dukaan-Session'] = sessionId;
  const r = await fetch(api + path, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const j = await r.json();
  if (!r.ok) throw new Error(`${method} ${path} failed (${r.status}): ${JSON.stringify(j).slice(0, 200)}`);
  return j;
};

const seedShop = async () => {
  await call('POST', '/api/products', {
    product_name: 'Aata 10kg',
    unit_price: 400,
    cost_price: 350,
    opening_stock: 20,
    category: 'Grocery',
  });
  await call('POST', '/api/products', {
    product_name: 'Sabun',
    unit_price: 40,
    opening_stock: 3,
    reorder_level: 5,
  });
  await call('POST', '/api/bills/commit', {
    customer_name: 'Walk-in',
    payment_mode: 'cash',
    confirmed: true,
    items: [{ product_name: 'Aata 10kg', quantity: 3, unit_price: 400 }],
  });
  await call('POST', '/api/bills/commit', {
    customer_name: 'Walk-in',
    payment_mode: 'upi',
    confirmed: true,
    items: [{ product_name: 'Sabun', quantity: 1, unit_price: 40 }],
  });
  await call('POST', '/api/bills/commit', {
    customer_name: 'Ramesh',
    payment_mode: 'udhaar',
    confirmed: true,
    items: [{ product_name: 'Aata 10kg', quantity: 1, unit_price: 400 }],
  });
};

const DEVANAGARI = /[\u0900-\u097F]/;

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
page.setDefaultTimeout(8000);
const errors = [];
page.on('console', (m) => m.type() === 'error' && errors.push(m.text().slice(0, 140)));
page.on('pageerror', (e) => errors.push(String(e).slice(0, 140)));

const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
const nav = (name) => page.locator(`[data-agent-id="nav-${name}"]`);

const openHome = async () => {
  await page.goto(url.href, { waitUntil: 'networkidle' });
  await at('section.dashboard_kpis').waitFor();
};

const setLanguage = async (lang) => {
  await at('nav.more').click();
  await at(`lang.${lang}`).click();
  const expectedHtml = lang === 'hi' ? 'hi' : lang === 'en' ? 'en' : 'hi-Latn';
  await page.waitForFunction((exp) => document.documentElement.lang === exp, expectedHtml);
  await page.keyboard.press('Escape');
  await page.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
};

const setTheme = async (dark) => {
  const isDark = await page.evaluate(() => document.documentElement.classList.contains('dark'));
  if (isDark === dark) return;
  await at('nav.more').click();
  await at('theme.dark').click();
  await page.waitForFunction((exp) => document.documentElement.classList.contains('dark') === exp, dark);
  await page.keyboard.press('Escape');
  await page.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
};

const measure = async () =>
  page.evaluate(() => {
    const overflow = document.documentElement.scrollWidth - window.innerWidth;
    const buttons = [...document.querySelectorAll('aside button, main button')].filter((b) => b.getClientRects().length > 0);
    const small = buttons.filter((b) => b.getBoundingClientRect().height < 43.5).length;
    const badText = /\b(NaN|Infinity|undefined)\b/.test(document.body.innerText);
    return { overflow, small, badText, lang: document.documentElement.lang };
  });

const runFlows = async () => {
  await seedShop();

  // 11. Invalid & legacy saved language preferences
  await openHome();
  await page.evaluate(() => localStorage.setItem('dukaan_sarthi_lang', 'klingon'));
  await openHome();
  check('invalid saved lang falls back safely to hinglish', (await page.evaluate(() => document.documentElement.lang)) === 'hi-Latn');

  await page.evaluate(() => localStorage.setItem('dukaan_sarthi_lang', 'english'));
  await openHome();
  check('legacy "english" migrates cleanly to "en"', (await page.evaluate(() => document.documentElement.lang)) === 'en');

  await page.evaluate(() => localStorage.setItem('dukaan_sarthi_lang', 'hindi'));
  await openHome();
  check('legacy "hindi" migrates cleanly to "hi"', (await page.evaluate(() => document.documentElement.lang)) === 'hi');

  // 2 & 3. Switch all 3 languages + persistence after reload
  await setLanguage('hinglish');
  check('hinglish nav shows Maal/Khata/Hisaab', (await page.locator('aside nav').innerText()).includes('Maal'));
  await setLanguage('hi');
  check('hindi nav shows माल/खाता/हिसाब', (await page.locator('aside nav').innerText()).includes('माल'));
  await setLanguage('en');
  const enNav = await page.locator('aside nav').innerText();
  check(
    'english nav shows Inventory/Customer Credit/Reports',
    enNav.includes('Inventory') && enNav.includes('Customer Credit') && enNav.includes('Reports'),
    enNav
  );

  await openHome();
  check('english persists after reload', (await page.evaluate(() => localStorage.getItem('dukaan_sarthi_lang'))) === 'en' && (await page.evaluate(() => document.documentElement.lang)) === 'en');

  // 4. English Home Simple & Pro modes + 9. backend-generated English jobs
  await at('home.mode.simple').click();
  const simpleText = await page.locator('main').innerText();
  check(
    'English Simple Home renders key labels & zero Devanagari',
    simpleText.includes("Today's Shop") &&
      simpleText.includes("Today's Sales") &&
      simpleText.includes('New Bill') &&
      simpleText.includes('Record Credit') &&
      simpleText.includes('Record Purchase') &&
      simpleText.includes('Cash in drawer') &&
      simpleText.includes('Outstanding dues') &&
      !DEVANAGARI.test(simpleText),
    simpleText.slice(0, 260)
  );
  await page.screenshot({ path: `${dir}/en_home_simple_light_1280.png`, fullPage: true });

  await at('home.mode.pro').click();
  await page.locator('[data-testid="home-week-list"]').waitFor();
  const proText = await page.locator('main').innerText();
  check(
    'English Pro Home shows Average bill & 7-day breakdown',
    proText.includes('Average bill') && proText.includes('₹546.67') && proText.includes('Daily totals') && !DEVANAGARI.test(proText),
    proText.slice(0, 260)
  );
  await setTheme(true);
  await page.screenshot({ path: `${dir}/en_home_pro_dark_1280.png`, fullPage: true });
  await setTheme(false);

  // 5 & 12. Billing in English + language change preserves unfinished bill
  await nav('billing').click();
  await at('billing.pos').waitFor();
  await at('billing.search').fill('Aata');
  await page.locator('[data-sarthi-id="billing.pos"] button:has-text("Aata 10kg")').first().click();
  await page.waitForFunction(() => document.querySelector('[data-sarthi-id="billing.total"]')?.textContent?.trim() === '₹400');
  await at('billing.customer').fill('Suresh');
  const totalBefore = (await at('billing.total').innerText()).trim();
  await setLanguage('hi');
  await setLanguage('hinglish');
  await setLanguage('en');
  const totalAfter = (await at('billing.total').innerText()).trim();
  const customerAfter = await at('billing.customer').inputValue();
  check(
    'language switch preserves unfinished bill draft',
    totalBefore === totalAfter && totalAfter === '₹400' && customerAfter === 'Suresh',
    { totalBefore, totalAfter, customerAfter }
  );
  const billText = await page.locator('main').innerText();
  check(
    'Billing screen in English has expected terminology',
    billText.includes('New Bill') && billText.includes('Items on this bill') && billText.includes('Save bill (F9)') && !DEVANAGARI.test(billText),
    billText.slice(0, 260)
  );
  await page.screenshot({ path: `${dir}/en_billing_light_1280.png`, fullPage: true });

  await at('billing.save').click();
  await page.locator('text=Saved bill').waitFor();
  check('saving a bill shows English confirmation', true);

  // 6. Inventory in English
  await nav('maal').click();
  await at('maal.screen').waitFor();
  await at('maal.stock.search').waitFor();
  const invText = await page.locator('main').innerText();
  check(
    'Inventory screen in English shows tabs and status',
    invText.includes('Stock') && invText.includes('Record Purchase') && invText.includes('Suppliers') && invText.includes('Add item') && !DEVANAGARI.test(invText),
    invText.slice(0, 260)
  );
  await page.screenshot({ path: `${dir}/en_inventory_light_1280.png`, fullPage: true });

  // 7. Customer Credit in English
  await nav('shop').click();
  await at('form.khata_add').waitFor();
  const creditText = await page.locator('main').innerText();
  check(
    'Customer Credit screen in English distinguishes Record Credit & Payment Received',
    creditText.includes('Outstanding dues') &&
      creditText.includes('Customer Credit') &&
      creditText.includes('Record Credit') &&
      creditText.includes('Payment Received') &&
      !DEVANAGARI.test(creditText),
    creditText.slice(0, 260)
  );
  await page.screenshot({ path: `${dir}/en_credit_light_1280.png`, fullPage: true });

  // 8. Reports & Predictions in English
  await nav('insights').click();
  await at('hisaab.sales').waitFor();
  const reportsText = await page.locator('main').innerText();
  const forecastText = await page.locator('[data-testid="forecast-message"]').innerText();
  check(
    'Reports and forecast in English have zero Devanagari',
    reportsText.includes('Net sales (30 days)') && reportsText.toLowerCase().includes('profit') && forecastText.toLowerCase().includes('day') && !DEVANAGARI.test(reportsText),
    { forecastText }
  );
  await page.screenshot({ path: `${dir}/en_reports_light_1280.png`, fullPage: true });

  // 1. Selecting English during setup (Settings -> SetupAssistant)
  await at('nav.more').click();
  await nav('settings').click();
  await at('setup.lang.en').waitFor();
  await at('setup.lang.hi').click();
  await page.waitForFunction(() => document.documentElement.lang === 'hi');
  await at('setup.lang.en').click();
  await page.waitForFunction(() => document.documentElement.lang === 'en');
  await page.screenshot({ path: `${dir}/en_settings_setup_light_1280.png`, fullPage: true });
  check('SetupAssistant language picker switches UI immediately to English', (await page.evaluate(() => document.documentElement.lang)) === 'en');

  // 10. Staff restrictions in English
  await at('nav.more').click();
  await at('role.staff').click();
  await at('pin.value').fill('4071');
  await at('pin.again').fill('4071');
  await at('pin.save').click();
  await at('pin.noted').click();
  await page.locator('[data-testid="role-badge"]:has-text("Staff")').waitFor();
  await at('section.dashboard_kpis').waitFor();
  check(
    'Staff in English sees View Inventory and no Record Purchase',
    (await at('home.stock_in').count()) === 0 && (await at('home.stock').innerText()).includes('View Inventory')
  );
  await nav('insights').click();
  await at('hisaab.sales').waitFor();
  check('Staff in English Reports sees no Profit', !/\bprofit\b/i.test(await page.locator('main').innerText()));

  // Check API directly for English recommendations
  const jobsApi = await call('GET', '/api/home/jobs?lang=en');
  check('API /api/home/jobs?lang=en returns clean English', jobsApi.jobs.every((j) => !DEVANAGARI.test(j.title + j.reason)));
};

const runResponsive = async () => {
  await seedShop();
  await openHome();
  const langs = ['hinglish', 'hi', 'en'];
  const sizes = [
    [1024, 768],
    [1280, 720],
    [1366, 768],
  ];

  let cases = 0;
  for (const lang of langs) {
    await setLanguage(lang);
    for (const [w, h] of sizes) {
      await page.setViewportSize({ width: w, height: h });
      await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
      const m = await measure();
      cases += 1;
      const ok = m.overflow <= 0 && m.small === 0 && !m.badText;
      console.log(`RESP ${lang}|${w}x${h} overflow=${m.overflow} small=${m.small} badText=${m.badText} ok=${ok}`);
      if (!ok) check(`responsive ${lang} ${w}x${h}`, false, m);
      else passed += 1;
    }
  }
  check('visited all 9 lang x viewport cases', cases === 9, cases);

  // Large text English Pro at 1024x768 + dark mode check
  await setLanguage('en');
  await at('home.mode.pro').click();
  await page.setViewportSize({ width: 1024, height: 768 });
  await at('nav.more').click();
  await at('text.large').click();
  await page.waitForFunction(() => document.documentElement.style.fontSize === '115%');
  await page.keyboard.press('Escape');
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  const largeM = await measure();
  check('English Pro large text 1024x768 fits cleanly', largeM.overflow <= 0 && largeM.small === 0 && !largeM.badText, largeM);
  await page.screenshot({ path: `${dir}/en_home_pro_large_1024.png`, fullPage: true });

  // Verify More menu 3-button language picker fits in large text mode
  await at('nav.more').click();
  const menuCheck = await page.evaluate(() => {
    const menu = document.querySelector('[data-testid="more-menu"]');
    if (!menu) return { ok: false };
    const r = menu.getBoundingClientRect();
    const btns = ['lang.hinglish', 'lang.hi', 'lang.en'].map((id) => {
      const b = document.querySelector(`[data-sarthi-id="${id}"]`);
      const br = b?.getBoundingClientRect();
      return { id, h: br ? Math.round(br.height) : 0, clip: b ? b.scrollWidth > b.clientWidth + 2 : true };
    });
    return { ok: r.right <= window.innerWidth && btns.every((b) => b.h >= 44 && !b.clip), menuRight: Math.round(r.right), btns };
  });
  check('3-language picker fits inside More menu with large text', menuCheck.ok, menuCheck);
};

try {
  if (group === 'flows') await runFlows();
  else if (group === 'responsive') await runResponsive();
  check('no unexpected browser errors', errors.length === 0, errors);
  console.log(`SUMMARY group=${group} passed=${passed} failed=${failed}`);
} catch (e) {
  check('run finished without exception', false, String(e).slice(0, 300));
} finally {
  await browser.close();
}
