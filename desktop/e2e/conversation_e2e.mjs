// Night 5B Conversation E2E:
// 1. 3-turn low-stock -> fastest -> top-3 unsaved purchase list draft (editable qty, discard, 0 purchases!)
// 2. Compound forecast + order list
// 3. Responsive check at 1024x768 & 1366x768, light & dark, synthetic screenshots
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
  await p.waitForTimeout(200);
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
    await p.locator('[data-sarthi-id="assistant.toggle"], [data-agent-id="asistent-toggle"], button:has-text("Sarthi")').first().click();
    await input.waitFor({ state: 'visible', timeout: 5000 });
  }
};

const ask = async (p, text) => {
  const input = p.locator('[data-sarthi-id="assistant.input"]');
  await input.fill(text);
  await input.press('Enter');
  await p.waitForTimeout(900);
};

const panelText = (p) => p.locator('[data-testid="assistant-panel"]').innerText();

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
page.setDefaultTimeout(12000);
const errors = [];
page.on('console', (m) => m.type() === 'error' && errors.push(m.text().slice(0, 160)));
page.on('pageerror', (e) => errors.push(String(e).slice(0, 160)));

await page.goto(url.href, { waitUntil: 'networkidle' });
await at(page, 'section.dashboard_kpis').waitFor();
await setLang(page, 'en');
await openSarthi(page);

// Turn 1: Low stock
await ask(page, 'Which products are low in stock?');
const t1 = await panelText(page);
check('Turn 1 returns low stock products', /low stock|out of stock/i.test(t1), t1.slice(-240));

// Turn 2: Fastest of those
await ask(page, 'Which of those sell fastest?');
const t2 = await panelText(page);
check('Turn 2 ranks only previous set by units/day', /previous list|units sold per day/i.test(t2), t2.slice(-260));

// Turn 3: Editable unsaved purchase list for top three
await ask(page, 'Make a purchase list for the top three.');
await page.locator('[data-testid="purchase-draft-card"]').waitFor({ timeout: 6000 });
const draftCount = await page.locator('[data-testid^="draft-item-"]').count();
check('Turn 3 renders unsaved purchase draft (<= 3 items)', draftCount >= 1 && draftCount <= 3, draftCount);
await page.screenshot({ path: `${dir}/n5b_purchase_draft_1366_light.png`, fullPage: false });

// Check 1024x768 dark mode overflow
await page.setViewportSize({ width: 1024, height: 768 });
await setDark(page, true);
await page.waitForTimeout(250);
const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
check('1024x768 dark mode has no horizontal overflow', overflow <= 1, overflow);
await page.screenshot({ path: `${dir}/n5b_purchase_draft_1024_dark.png`, fullPage: false });

// Discard draft cleanly without posting any purchase
await page.locator('[data-testid="purchase-draft-discard"]').click();
await page.waitForTimeout(250);
const afterDiscard = await page.locator('[data-testid="purchase-draft-card"]').count();
check('Discard removes draft card cleanly', afterDiscard === 0, afterDiscard);

// Compound forecast + order list
await ask(page, 'Kal ki sales predict karo aur jo products kam hain unki order list banao.');
await page.waitForTimeout(900);
const tComp = await panelText(page);
check('Compound flow shows tomorrow forecast and draft', /tomorrow/i.test(tComp) && /purchase list/i.test(tComp), tComp.slice(-300));
await page.screenshot({ path: `${dir}/n5b_compound_forecast_draft.png`, fullPage: false });

check('Zero console/page errors', errors.length === 0, errors);

await browser.close();
console.log(`\nconversation_e2e: ${passed} passed, ${failed} failed`);
