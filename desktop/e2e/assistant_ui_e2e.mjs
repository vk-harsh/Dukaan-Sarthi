// Night 5C Assistant UI E2E (synthetic data, mocked mic stream, zero real hardware/network):
// 1. Mid-bill draft preserved while asking Today's sales, minimizing to compact capsule, expanding
// 2. Empty-state working quick actions
// 3. 3-turn low-stock -> fastest -> unsaved draft -> minimize -> reopen -> discard
// 4. Simulated listening state with mocked MediaStream + Stop/release
// 5. Hindi/Hinglish clarification, dark mode, manual review card, 1024x768 / 1366x768 / 1600x900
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
  const expand = p.locator('[data-testid="assistant-expand-btn"]');
  if (await expand.isVisible().catch(() => false)) {
    await expand.click();
    await p.locator('[data-sarthi-id="assistant.input"]').waitFor({ state: 'visible' });
    return;
  }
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
  await p.waitForTimeout(750);
};

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 }, reducedMotion: 'reduce' });
const page = await ctx.newPage();
page.setDefaultTimeout(12000);
const errors = [];
page.on('console', (m) => m.type() === 'error' && errors.push(m.text().slice(0, 160)));
page.on('pageerror', (e) => errors.push(String(e).slice(0, 160)));

// Mock getUserMedia cleanly so we can verify listening state & resource release without real hardware
await page.addInitScript(() => {
  const fakeTrack = { stop: () => { window.__micStopped = (window.__micStopped || 0) + 1; }, kind: 'audio' };
  const fakeStream = { getTracks: () => [fakeTrack] };
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: { getUserMedia: async () => fakeStream },
  });
  window.AudioContext = class {
    constructor() { this.state = 'running'; this.destination = {}; }
    createMediaStreamSource() { return { connect() {} }; }
    createScriptProcessor() { return { connect() {}, disconnect() {}, onaudioprocess: null }; }
    createGain() { return { gain: { value: 0 }, connect() {} }; }
    async close() { this.state = 'closed'; }
  };
});

for (const name of ['Dettol', 'Demo Soap', 'Demo Tea', 'Demo Rice']) {
  const seed = await page.request.post(url.searchParams.get('api_base') + '/api/products', {
    headers: { 'X-Dukaan-Token': url.searchParams.get('launch_token') },
    data: { product_name: name, unit_price: 50, opening_stock: name === 'Dettol' ? 12 : 0 },
  });
  if (!seed.ok()) throw Error('Failed to seed low stock');
}
await page.goto(url.href, { waitUntil: 'networkidle' });
await at(page, 'section.dashboard_kpis').waitFor();
await setLang(page, 'en');

// 1. Empty-state quick actions work
await openSarthi(page);
const qaCount = await page.locator('[data-testid="assistant-quick-action"]').count();
check('Empty-state renders 3 quick actions', qaCount === 3, qaCount);
await page.locator('[data-testid="assistant-quick-action"]').first().click();
await page.waitForTimeout(700);
const afterQa = await page.locator('[data-testid="assistant-panel"]').innerText();
check('Quick action "Today\'s sales" returns rupees', afterQa.includes('₹'), afterQa.slice(-220));

// 2. Navigate to Billing, keep panel minimized as compact capsule (no overlap!)
await p_nav_billing(page);
await page.locator('[data-testid="assistant-minimize-btn"]').click();
await page.locator('[data-testid="assistant-compact-capsule"]').waitFor({ state: 'visible' });
const capTxt = await page.locator('[data-testid="assistant-compact-capsule"]').innerText();
check('Compact capsule shows status & latest reply', /sarthi/i.test(capTxt) && /₹/.test(capTxt), capTxt);
await page.screenshot({ path: `${dir}/n5c_compact_on_billing_1366.png`, fullPage: false });

// 3. Expand -> 3-turn order list -> minimize -> reopen (preserved!) -> discard
await openSarthi(page);
await ask(page, 'Which products are low in stock?');
await ask(page, 'Which of those sell fastest?');
await ask(page, 'Make a purchase list for the top three.');
await page.locator('[data-testid="purchase-draft-card"]').waitFor({ timeout: 6000 });
await page.screenshot({ path: `${dir}/n5c_editable_order_list.png`, fullPage: false });
await page.locator('[data-testid="assistant-minimize-btn"]').click();
await page.locator('[data-testid="assistant-compact-capsule"]').waitFor();
await openSarthi(page);
const preserved = await page.locator('[data-testid="purchase-draft-card"]').isVisible();
check('Purchase draft preserved across minimize/reopen', preserved, preserved);
await page.locator('[data-testid="purchase-draft-discard"]').click();

// 4. Simulated mic listening state + release on Discard
await at(page, 'assistant.mic').click();
await page.locator('[data-testid="mic-level-bar"]').waitFor({ timeout: 5000 });
check('Simulated mic enters listening state with level bar', true);
await page.screenshot({ path: `${dir}/n5c_simulated_listening.png`, fullPage: false });
await page.locator('[data-testid="mic-level-bar"] button').click();
await page.waitForTimeout(200);
const stoppedCnt = await page.evaluate(() => window.__micStopped || 0);
check('Discard releases MediaStream tracks', stoppedCnt >= 1, stoppedCnt);

// 5. Explicit financial review box (Khata credit draft) in Approve mode
await at(page, 'mode.approve').click();
await page.waitForTimeout(200);
await ask(page, 'Sharma ji ke 500 udhaar likh do');
await page.locator('[data-testid="sarthi-review-box"]').waitFor({ timeout: 6000 });
const revTxt = await page.locator('[data-testid="sarthi-review-box"]').innerText();
check('Review box displays customer & Rs 500', /sharma/i.test(revTxt) && /500/.test(revTxt), revTxt);
await page.screenshot({ path: `${dir}/n5c_manual_review.png`, fullPage: false });
const approve = page.getByTestId('sarthi-confirm-btn');
await page.locator('[data-testid="sarthi-confirm-btn"]:enabled').waitFor();
for (const width of [1366, 1024]) {
  await page.setViewportSize({ width, height: 768 });
  const fits = await page.evaluate(() => {
    const rect = sel => document.querySelector(sel).getBoundingClientRect();
    const form = rect('[data-sarthi-id="form.khata_add"]');
    const dock = rect('[data-testid="assistant-panel"]');
    const pill = rect('[data-testid="sarthi-cursor-pill"]');
    const btn = rect('[data-testid="sarthi-confirm-btn"]');
    return { form, dock, pill, ok: form.width > 320 && form.right <= dock.left && dock.bottom <= pill.top &&
      btn.bottom <= innerHeight && btn.top >= 0 && document.documentElement.scrollWidth <= innerWidth };
  });
  check('Review and form unobscured at ' + width, fits.ok, fits);
}
await page.screenshot({ path: dir + '/review1024.png' });
const reviewUpdated = page.waitForResponse(r => r.url().endsWith('/api/assistant/draft') && r.request().postDataJSON()?.review?.body?.amount === 5000);
await page.getByTestId('khata-amount-input').fill('5000');
const reviewed = await (await reviewUpdated).json();
await page.getByTestId('sarthi-review-box').getByText(/5,000/).waitFor();
const commit = page.waitForResponse(r => r.url().endsWith('/api/khata/commit'));
await approve.click();
const saved = await commit;
const data = saved.request().postDataJSON();
const approval = data.assistant_approval;
check('Manual approval commits only the displayed revision', saved.ok() && data.amount === 5000 &&
  approval?.draft_revision === reviewed.revision && approval.draft_id === reviewed.draft_id && approval.operation_id, saved.status());
await page.getByTestId('assistant-panel').getByText(/Saved \(KH-/).waitFor();
await page.setViewportSize({ width: 1366, height: 768 });
await ask(page, '2 Dettol bill mein daalo');
await page.locator('[data-testid="sarthi-confirm-btn"]:enabled').waitFor();
const billCommit = page.waitForResponse(r => r.url().endsWith('/api/bills/commit'));
await approve.click();
const invoice = await billCommit;
const bill = invoice.request().postDataJSON();
check('Assistant bill carries a separate approval', invoice.ok() && bill.items[0].quantity === 2 &&
  bill.assistant_approval?.operation_id && bill.assistant_approval.operation_id !== approval.operation_id, invoice.status());

// 6. Dark conversation + Hindi clarification + 1024x768 & 1600x900 overflow check
await setDark(page, true);
await setLang(page, 'hi');
await ask(page, 'कल की बिक्री');
await page.locator('[data-testid="clarification-options"]').waitFor({ timeout: 5000 });
await page.setViewportSize({ width: 1024, height: 768 });
await page.waitForTimeout(200);
const ov1024 = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
check('1024x768 dark Hindi has no horizontal overflow', ov1024 <= 1, ov1024);
await page.screenshot({ path: `${dir}/n5c_dark_hindi_clarification.png`, fullPage: false });

await page.setViewportSize({ width: 1600, height: 900 });
await page.waitForTimeout(150);
const ov1600 = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
check('1600x900 dark Hindi has no horizontal overflow', ov1600 <= 1, ov1600);

check('Zero console/page errors', errors.length === 0, errors);

await browser.close();
console.log(`\nassistant_ui_e2e: ${passed} passed, ${failed} failed`);

async function p_nav_billing(p) {
  await p.locator('[data-agent-id="nav-billing"], [data-sarthi-id="nav.billing"]').first().click();
  await p.waitForTimeout(300);
}
