// Night 5A E2E: Assistant Foundation (negation safety, compound nav, live forecast & FIFO ageing tools,
// tense-aware `kal` clarification + ordinal resolution, emergency stop, staff RBAC, EN/HI, light/dark)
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

const at = (p, id) => p.locator(`[data-sarthi-id="${id}"]`);

const setLang = async (p, lang) => {
  await at(p, 'nav.more').click();
  await at(p, `lang.${lang}`).click();
  const exp = lang === 'hi' ? 'hi' : lang === 'en' ? 'en' : 'hi-Latn';
  await p.waitForFunction((e) => document.documentElement.lang === e, exp);
  await p.keyboard.press('Escape');
  await p.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
  await p.waitForTimeout(250);
};

const setDark = async (p, want) => {
  const cur = await p.evaluate(() => document.documentElement.classList.contains('dark'));
  if (cur !== want) {
    await at(p, 'nav.more').click();
    await at(p, 'theme.dark').click();
    await p.waitForFunction((d) => document.documentElement.classList.contains('dark') === d, want);
    await p.keyboard.press('Escape');
    await p.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
    await p.waitForTimeout(200);
  }
};

const openSarthi = async (p) => {
  const input = p.locator('[data-sarthi-id="assistant.input"]');
  if (!(await input.isVisible().catch(() => false))) {
    const btn = p.locator('[data-sarthi-id="assistant.toggle"], [data-agent-id="asistent-toggle"], button:has-text("Sarthi"), button:has-text("सारथी")').first();
    await btn.click();
    await input.waitFor({ state: 'visible', timeout: 5000 });
  }
};

const ask = async (p, text) => {
  const replies = p.locator('[data-testid="assistant-panel"] p .sr-only', { hasText: 'Sarthi:' });
  const before = await replies.count();
  const input = p.locator('[data-sarthi-id="assistant.input"]');
  await input.fill(text);
  await input.press('Enter');
  await p.waitForFunction(
    (exp) => {
      const spans = document.querySelectorAll('[data-testid="assistant-panel"] p .sr-only');
      let cnt = 0;
      spans.forEach((s) => { if ((s.textContent || '').includes('Sarthi:')) cnt += 1; });
      return cnt >= exp;
    },
    before + 1,
    { timeout: 10000 }
  );
};

const panelText = async (p) => {
  return p.locator('[data-testid="assistant-panel"]').innerText();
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

// 1. Open Sarthi & verify negation does NOT open Billing
await openSarthi(page);
await ask(page, 'Do not open billing');
const onHomeAfterNeg = await at(page, 'section.dashboard_kpis').isVisible();
const tNeg = await panelText(page);
check('Negation stays on Home', onHomeAfterNeg, onHomeAfterNeg);
check('Negation replies safely', /did not run|understood/i.test(tNeg), tNeg.slice(-220));
await page.screenshot({ path: `${dir}/n5a_negation_en_light.png`, fullPage: false });

// 2. Tomorrow forecast tool returns rupee prediction directly
await ask(page, "What are tomorrow's expected sales?");
await page.waitForTimeout(900);
const tFc = await panelText(page);
check('Forecast tool answers with rupees & date', /expected sales for tomorrow/i.test(tFc) && tFc.includes('₹'), tFc.slice(-260));
await page.screenshot({ path: `${dir}/n5a_forecast_tool_en_light.png`, fullPage: false });

// 3. Tense-aware `kal` clarification + ordinal resolution
await ask(page, 'Kal ki bikri');
const tAmb = await panelText(page);
check('Ambiguous kal asks yesterday vs tomorrow', /yesterday/i.test(tAmb) && /tomorrow/i.test(tAmb), tAmb.slice(-260));
await page.screenshot({ path: `${dir}/n5a_kal_clarify_en_light.png`, fullPage: false });

await ask(page, 'second');
await page.waitForTimeout(600);
const tOrd = await panelText(page);
check('Ordinal "second" resolves to tomorrow forecast', /expected sales for tomorrow/i.test(tOrd), tOrd.slice(-260));

// 4. FIFO credit ageing tool
await ask(page, 'How much money is pending for more than 30 days?');
const tAge = await panelText(page);
check('Credit ageing tool answers with FIFO context', /fifo|pending for more than 30 days|no credit has been pending/i.test(tAge), tAge.slice(-260));

// 5. Compound safe-nav + negated-write
await ask(page, 'Billing kholo, lekin bill save mat karna');
await page.waitForTimeout(500);
const tComp = await panelText(page);
check('Compound suppresses negated save clause', /did not run/i.test(tComp), tComp.slice(-260));

// 6. Hindi + Dark mode check
await setLang(page, 'hi');
await setDark(page, true);
await openSarthi(page);
await ask(page, 'बिल मत बनाओ');
const tHi = await panelText(page);
check('Hindi negation replies in Hindi', /समझ गया|नहीं किया/.test(tHi), tHi.slice(-200));
await page.screenshot({ path: `${dir}/n5a_assistant_hi_dark.png`, fullPage: false });

check('Zero console/page errors', errors.length === 0, errors);

await browser.close();
console.log(`\nassistant_foundation_e2e: ${passed} passed, ${failed} failed`);
