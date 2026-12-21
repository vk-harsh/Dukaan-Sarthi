// Captures presentation-grade Night 3 screenshots against the 90-day synthetic "Sarthi General Store (Demo)" dataset.
// Run via: python scripts/capture_night3_demo_screens.py
import fs from 'node:fs';
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const dir = process.env.E2E_SCREENSHOT_DIR;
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

const at = (page, id) => page.locator(`[data-sarthi-id="${id}"]`);
const nav = (page, name) => page.locator(`[data-agent-id="nav-${name}"]`);

const setLang = async (page, lang) => {
  await at(page, 'nav.more').click();
  await at(page, `lang.${lang}`).click();
  const expected = lang === 'hi' ? 'hi' : lang === 'en' ? 'en' : 'hi-Latn';
  await page.waitForFunction((exp) => document.documentElement.lang === exp, expected);
  await page.keyboard.press('Escape');
  await page.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
  await page.waitForTimeout(300);
};

const setDark = async (page, wantDark) => {
  const isDark = await page.evaluate(() => document.documentElement.classList.contains('dark'));
  if (isDark !== wantDark) {
    await at(page, 'nav.more').click();
    await at(page, 'theme.dark').click();
    await page.waitForFunction((d) => document.documentElement.classList.contains('dark') === d, wantDark);
    await page.keyboard.press('Escape');
    await page.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
    await page.waitForTimeout(250);
  }
};

const assertClean = async (page, label) => {
  const res = await page.evaluate(() => ({
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    badText: /\b(NaN|Infinity|undefined)\b/.test(document.body.innerText),
  }));
  check(`${label} clean (overflow=${res.overflow})`, res.overflow <= 1 && !res.badText, res);
};

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
page.setDefaultTimeout(12000);
const errors = [];
page.on('console', (m) => m.type() === 'error' && errors.push(m.text().slice(0, 160)));
page.on('pageerror', (e) => errors.push(String(e).slice(0, 160)));

await page.goto(url.href, { waitUntil: 'networkidle' });
await at(page, 'section.dashboard_kpis').waitFor();
await setLang(page, 'en');
await setDark(page, false);

// 1. Simple Home light & dark
await at(page, 'home.mode.simple').click();
await page.waitForTimeout(350);
await assertClean(page, 'simple_home_light');
await page.screenshot({ path: `${dir}/simple_home_light_1280.png`, fullPage: false });

await setDark(page, true);
await assertClean(page, 'simple_home_dark');
await page.screenshot({ path: `${dir}/simple_home_dark_1280.png`, fullPage: false });

// 2. Detailed Home light & dark & responsive sizes
await setDark(page, false);
await at(page, 'home.mode.pro').click();
await page.waitForSelector('canvas', { timeout: 10000 });
await page.waitForTimeout(450);
await assertClean(page, 'detailed_home_light_1280');
await page.screenshot({ path: `${dir}/detailed_home_light_1280.png`, fullPage: true });

await setDark(page, true);
await page.waitForTimeout(350);
await assertClean(page, 'detailed_home_dark_1280');
await page.screenshot({ path: `${dir}/detailed_home_dark_1280.png`, fullPage: true });

await setDark(page, false);
for (const [w, h] of [
  [1024, 768],
  [1366, 768],
  [1920, 1080],
]) {
  await page.setViewportSize({ width: w, height: h });
  await page.waitForTimeout(350);
  await assertClean(page, `detailed_home_${w}x${h}`);
  await page.screenshot({ path: `${dir}/detailed_home_${w}x${h}.png`, fullPage: false });
}

// 3. Detailed Home Hindi & Hinglish (1280x720)
await page.setViewportSize({ width: 1280, height: 720 });
await setLang(page, 'hi');
await assertClean(page, 'detailed_home_hi_1280');
await page.screenshot({ path: `${dir}/detailed_home_hi_1280.png`, fullPage: false });

await setLang(page, 'hinglish');
await assertClean(page, 'detailed_home_hinglish_1280');
await page.screenshot({ path: `${dir}/detailed_home_hinglish_1280.png`, fullPage: false });

// Back to English for rest of screens
await setLang(page, 'en');

// 4. Reports (90 days of realistic data + ML forecast + payment mix + heatmap + inventory & credit health)
await nav(page, 'insights').click();
await at(page, 'hisaab.days.90').click();
await page.waitForSelector('canvas', { timeout: 10000 });
await page.waitForTimeout(500);
await assertClean(page, 'reports_90d_light');
await page.screenshot({ path: `${dir}/reports_90d_light_1280.png`, fullPage: true });

await at(page, 'hisaab.sales').scrollIntoViewIfNeeded();
await page.waitForTimeout(200);
await page.screenshot({ path: `${dir}/reports_sales_forecast_1280.png`, fullPage: false });

await at(page, 'hisaab.payments').scrollIntoViewIfNeeded();
await page.waitForTimeout(200);
await page.screenshot({ path: `${dir}/reports_payment_products_1280.png`, fullPage: false });

await at(page, 'hisaab.inventory_health').scrollIntoViewIfNeeded();
await page.waitForTimeout(200);
await page.screenshot({ path: `${dir}/reports_inventory_credit_1280.png`, fullPage: false });

// 5. Billing with multiple products (use search box since 72-item catalog paginates initial results)
await nav(page, 'billing').click();
const searchInput = page.locator('[data-sarthi-id="billing.search"]');
for (const name of ['Aashirvaad Atta 10kg', 'Amul Butter 100g', 'Tata Salt 1kg']) {
  await searchInput.fill(name);
  await page.getByRole('button', { name: new RegExp(name) }).first().click();
}
await searchInput.fill('');
await page.waitForTimeout(300);
await assertClean(page, 'billing_multi_item');
await page.screenshot({ path: `${dir}/billing_multi_item_1280.png`, fullPage: false });

// 6. Inventory with meaningful stock levels
await nav(page, 'maal').click();
await page.waitForTimeout(450);
await assertClean(page, 'inventory_light');
await page.screenshot({ path: `${dir}/inventory_stock_1280.png`, fullPage: false });

// 7. Customer Credit with fictional balances
await nav(page, 'shop').click();
await page.waitForTimeout(400);
await assertClean(page, 'credit_light');
await page.screenshot({ path: `${dir}/customer_credit_1280.png`, fullPage: false });

// 8. Settings (synthetic demo shop only — no real credentials or PINs)
await at(page, 'nav.more').click();
await nav(page, 'settings').click();
await page.waitForTimeout(400);
await assertClean(page, 'settings_light');
await page.screenshot({ path: `${dir}/settings_light_1280.png`, fullPage: false });

check('Zero console or page errors on 90-day demo', errors.length === 0, errors);

await browser.close();
console.log(`\nDEMO_SCREENS: ${passed} passed, ${failed} failed`);
