// Night 4 E2E: Predictive Intelligence UI, Forecast & Reliability, Technical Details, BI Insights,
// Demand/Reorder recommendations, en/hi/hinglish, light/dark, and synthetic screenshots.
import fs from 'node:fs';
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const dir = process.env.E2E_SCREENSHOT_DIR;
const mode = process.env.NIGHT4_MODE || 'demo';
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

const at = (p, id) => p.locator(`[data-sarthi-id="${id}"]`);
const nav = (p, name) => p.locator(`[data-agent-id="nav-${name}"]`);

const setLang = async (p, lang) => {
  await at(p, 'nav.more').click();
  await at(p, `lang.${lang}`).click();
  const exp = lang === 'hi' ? 'hi' : lang === 'en' ? 'en' : 'hi-Latn';
  await p.waitForFunction((e) => document.documentElement.lang === e, exp);
  await p.keyboard.press('Escape');
  await p.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
  await p.waitForTimeout(300);
};

const setDark = async (p, want) => {
  const cur = await p.evaluate(() => document.documentElement.classList.contains('dark'));
  if (cur !== want) {
    await at(p, 'nav.more').click();
    await at(p, 'theme.dark').click();
    await p.waitForFunction((d) => document.documentElement.classList.contains('dark') === d, want);
    await p.keyboard.press('Escape');
    await p.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
    await p.waitForTimeout(250);
  }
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

if (mode === 'demo') {
  // Detailed Home with 90-day predictions
  await at(page, 'home.mode.pro').click();
  await page.waitForSelector('canvas', { timeout: 10000 });
  await page.waitForTimeout(450);
  const homeOverflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check('Detailed Home light has no overflow', homeOverflow <= 1, homeOverflow);
  await page.screenshot({ path: `${dir}/n4_detailed_home_en_light.png`, fullPage: false });

  // Open Reports & verify PredictiveInsights cards
  await nav(page, 'insights').click();
  await page.locator('[data-testid="forecast-eval-card"]').waitFor();
  await page.locator('[data-testid="tomorrow-forecast"]').waitFor();
  await page.locator('[data-testid="bi-insights-card"]').waitFor();
  await page.locator('[data-testid="demand-reorder-card"]').waitFor();

  const tomorrowVal = (await page.locator('[data-testid="tomorrow-forecast"]').innerText()).trim();
  check('Tomorrow forecast renders rupee value', tomorrowVal.startsWith('₹') && tomorrowVal !== '₹0', tomorrowVal);

  // Expand "How was this calculated?" + "Technical details"
  await page.locator('[data-testid="how-calculated"] > summary').click();
  await page.locator('[data-testid="how-calculated"] details > summary').click();
  await page.waitForTimeout(250);
  const techText = await page.locator('[data-testid="how-calculated"]').innerText();
  check('Technical details shows MAE/WAPE/baseline', techText.includes('MAE') && techText.includes('WAPE') && techText.includes('Baseline'), techText);

  await page.locator('[data-testid="forecast-eval-card"]').scrollIntoViewIfNeeded();
  await page.waitForTimeout(200);
  await page.screenshot({ path: `${dir}/n4_forecast_eval_en_light.png`, fullPage: false });

  await page.locator('[data-testid="demand-reorder-card"]').scrollIntoViewIfNeeded();
  await page.waitForTimeout(200);
  await page.screenshot({ path: `${dir}/n4_demand_reorder_en_light.png`, fullPage: false });

  // Dark mode screenshot
  await setDark(page, true);
  await page.locator('[data-testid="forecast-eval-card"]').scrollIntoViewIfNeeded();
  await page.waitForTimeout(250);
  await page.screenshot({ path: `${dir}/n4_forecast_eval_en_dark.png`, fullPage: false });

  // Hindi & Hinglish verification
  await setDark(page, false);
  await setLang(page, 'hi');
  await page.locator('[data-testid="forecast-eval-card"]').scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  const hiText = await page.locator('[data-testid="forecast-eval-card"]').innerText();
  check('Hindi forecast card renders Devanagari', /[\u0900-\u097F]/.test(hiText), hiText.slice(0, 120));
  await page.screenshot({ path: `${dir}/n4_forecast_eval_hi_light.png`, fullPage: false });

  await setLang(page, 'hinglish');
  await page.locator('[data-testid="forecast-eval-card"]').scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${dir}/n4_forecast_eval_hinglish_light.png`, fullPage: false });

  // Verify zero console/page errors & no NaN/Infinity/undefined
  const bad = await page.evaluate(() => /\b(NaN|Infinity|undefined)\b/.test(document.body.innerText));
  check('No NaN/Infinity/undefined in Reports', !bad, bad);
  check('Zero console or page errors', errors.length === 0, errors);
}

await browser.close();
console.log(`\nNIGHT4_PREDICTIVE_E2E: ${passed} passed, ${failed} failed`);
