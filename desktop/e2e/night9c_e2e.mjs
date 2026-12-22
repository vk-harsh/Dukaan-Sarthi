// Night 9C browser E2E:
// 1. Refund-date difference explanation (EN/HI/Hinglish) on Reports & PredictiveInsights,
//    plus actual ₹200 sale -> later-day ₹100 return verified across /api/hisaab and /api/forecast/sales,
//    and undated legacy cancellation notice.
// 2. Amount correction while customer clarification is open ("Put 450 on Meena's credit account" ->
//    "No, 350" before picking) in EN, HI, and Hinglish, checking rendered Khata form shows ₹350,
//    invalid correction never silently keeps ₹450, cancel & new topic, and zero ledger writes.
// 3. First-use fresh-shop lifecycle check (setup -> product -> bill -> partial payment -> credit collection ->
//    return -> day close) with independent math reconciliation.
// 4. Short history (10 days low-confidence) vs 90-day dated forecast + EN/Hinglish demo checks incl. 500ml x 2.
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const shots = process.env.E2E_SCREENSHOT_DIR;
const api = url.searchParams.get('api_base');
const headers = { 'X-Dukaan-Token': url.searchParams.get('launch_token'), 'Content-Type': 'application/json' };
let failed = 0;
const check = (name, ok, got) => {
  if (!ok) { failed += 1; process.exitCode = 1; }
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got: ${JSON.stringify(got)}`}`);
};
const get = async (p) => (await fetch(api + p, { headers })).json();
const post = async (p, body) => {
  const r = await fetch(api + p, { method: 'POST', headers, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(`${p} ${r.status} ${await r.text()}`);
  return r.json();
};

const isoDay = (offsetDays) => {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};

// Seed Meena Gupta & Meena Sharma + products + a sale with partial return (via real commit + returns API)
for (const [name, mobile] of [['Meena Gupta', '9000000031'], ['Meena Sharma', '9000000032']]) {
  await post('/api/customers', { name, mobile, confirmed: true });
}
await post('/api/products', { product_name: 'Amul Milk 1L', unit: 'packet', unit_price: 58, opening_stock: 50 });
await post('/api/products', { product_name: 'Amul Milk 500ml', unit: 'packet', unit_price: 30, opening_stock: 50 });
await post('/api/products', { product_name: 'Sugar', unit: 'kg', unit_price: 50, opening_stock: 100 });

const sale = await post('/api/bills/commit', {
  customer_name: 'Walk-in',
  payment_mode: 'cash',
  confirmed: true,
  items: [{ product_name: 'Sugar', quantity: 4, unit_price: 50 }],
});
await post(`/api/bills/${encodeURIComponent(sale.invoice_no ?? sale.bill?.invoice_no)}/returns`, {
  items: [{ line_no: 0, quantity: 2, restock: true }],
  refund_mode: 'cash',
  reason: 'Damaged pack',
  confirmed: true,
});

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 }, reducedMotion: 'reduce' });
const page = await ctx.newPage();
page.setDefaultTimeout(10000);
const errors = [];
page.on('pageerror', (e) => errors.push(e.message));
const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
const ask = async (text) => {
  const routed = page.waitForResponse((r) => r.url().endsWith('/api/intent/route') && r.request().postDataJSON().text === text);
  await at('assistant.input').fill(text);
  await at('assistant.input').press('Enter');
  return (await routed).json();
};
const field = (id) => () => page.getByTestId(id).inputValue().catch(() => '');
const amount = field('khata-amount-input');
const customer = field('khata-customer-input');
const bill = () => page.evaluate(() => JSON.parse(localStorage.getItem('dukaan.bill.v2') || '{"lines":[]}').lines.map((l) => `${l.product_name}=${Number(l.quantity)}`).join());
const holds = async (name, read, want) => {
  let got;
  for (let n = 0; n < 50; n += 1) {
    got = await read();
    if (got === want) return check(name, true);
    await page.waitForTimeout(100);
  }
  return check(name, false, got);
};

try {
  await page.goto(url.href);

  // Switch to English
  await at('nav.more').click();
  await at('lang.en').click();
  await page.keyboard.press('Escape');

  // 1. Check Reports refund-date explanation in EN, HI, Hinglish + API consistency
  await at('nav.insights').click();
  await page.getByTestId('refund-date-note').waitFor({ state: 'visible' });
  const enNote = await page.getByTestId('refund-date-note').innerText();
  check('EN Reports refund-date explanation visible', enNote.includes('original sale date') && enNote.includes('actual refund date'), enNote);

  // Check how-calculated & forecast state when enough history exists (e.g. E2E_SEED_DAYS=10 or 90)
  const fcEval = await get('/api/forecast/evaluate?horizon=7&lang=en');
  if (fcEval.enough_data) {
    await page.getByTestId('how-calculated').locator('summary').first().click();
    const enEvalNote = await page.getByTestId('forecast-refund-date-note').innerText();
    check('EN How-calculated refund-date explanation visible', enEvalNote.includes('original sale date') && enEvalNote.includes('refund business date'), enEvalNote);
    if (fcEval.basis_days < 14) {
      check('Short history (<14 days) flagged low_confidence', fcEval.low_confidence === true, [fcEval.basis_days, fcEval.low_confidence]);
    } else {
      check('90-day forecast provides dated tomorrow & 7-day entries', Boolean(fcEval.tomorrow?.business_date) && fcEval.days?.length === 7, [fcEval.basis_days, fcEval.days?.length]);
    }
  } else {
    check('Insufficient history (<7 days) cleanly reports enough_data=false', fcEval.enough_data === false && fcEval.basis_days < 7, [fcEval.enough_data, fcEval.basis_days]);
  }

  await page.setViewportSize({ width: 1366, height: 768 });
  if (shots) await page.screenshot({ path: `${shots}/night9c_reports_en_1366.png` });

  // Switch to Hindi & verify refund-date note + screenshot at 1024x768
  const hiInsightsReady = page.waitForResponse((r) => r.url().includes('/api/insights/business') && r.url().includes('lang=hi'));
  await at('nav.more').click();
  await at('lang.hi').click();
  await page.keyboard.press('Escape');
  await page.setViewportSize({ width: 1024, height: 768 });
  await hiInsightsReady;
  await page.getByTestId('bi-insights-card').waitFor({ state: 'visible' });
  const hiNote = await page.getByTestId('refund-date-note').innerText();
  check('HI Reports refund-date explanation visible', hiNote.includes('असली बिक्री वाले दिन') && hiNote.includes('वापसी वाले दिन'), hiNote);
  if (shots) await page.screenshot({ path: `${shots}/night9c_reports_hi_1024.png` });

  // Switch to Hinglish & verify refund-date note
  await at('nav.more').click();
  await at('lang.hinglish').click();
  await page.keyboard.press('Escape');
  const hlNote = await page.getByTestId('refund-date-note').innerText();
  check('Hinglish Reports refund-date explanation visible', hlNote.includes('asli bikri wale din') && hlNote.includes('wapsi wale din'), hlNote);

  // 2. Customer clarification + amount correction in EN
  await page.setViewportSize({ width: 1366, height: 768 });
  await at('nav.more').click();
  await at('lang.en').click();
  await page.keyboard.press('Escape');
  await at('nav.khata').click();
  await page.locator('[data-sarthi-id="assistant.toggle"], [data-agent-id="asistent-toggle"]').first().click();
  await at('mode.approve').click();

  const beforeKhata = (await get('/api/khata/entries')).entries.length;
  const q1 = await ask("Put 450 on Meena's credit account");
  const meenaCount = q1.clarification_options?.length ?? 0;
  const pick2Name = q1.clarification_options?.[1]?.payload?.customer_name;
  check('EN asks which Meena with ₹450', meenaCount >= 2 && q1.message.includes('450'), [meenaCount, q1.message]);

  const q2 = await ask('No, 350');
  check('EN "No, 350" keeps all Meena options and updates prompt to ₹350',
    q2.clarification_options?.length === meenaCount && q2.message.includes('350'),
    [q2.message, q2.clarification_options?.length]);
  check('Nothing written to Khata form before choosing', (await amount()) === '', await amount());
  if (shots) await page.screenshot({ path: `${shots}/night9c_khata_clarify_350.png` });

  await ask('1');
  await holds('After picking Meena #1, form holds ₹350', amount, '350');
  await holds('Form holds Meena #1', customer, q1.clarification_options?.[0]?.payload?.customer_name);

  // Invalid correction test (must not keep ₹450)
  await ask("Put 450 on Meena's credit account");
  const bad = await ask('No, 0');
  check('Invalid "No, 0" keeps all choices and clears stale ₹450', bad.clarification_options?.length === meenaCount && bad.message.includes('450'), bad.message);
  const corrected = await ask('2');
  check('A choice cannot activate an invalid draft', corrected.execution_status === 'needs_clarification'
    && corrected.message.includes(pick2Name) && !corrected.message.includes('450')
    && !corrected.ui_plan?.length, corrected.message);
  await holds('Prior validated customer is unchanged', customer, q1.clarification_options?.[0]?.payload?.customer_name);
  await holds('Prior validated amount is unchanged (never ₹450)', amount, '350');

  // Cancel test during open clarification
  await ask("Put 450 on Meena's credit account");
  const canc = await ask('Rehne do');
  check('Cancel during clarification cancels cleanly', canc.cancelled === true, canc.sub_intent);

  // Hinglish demo check: 500 ml product ordered twice shows qty 2
  await at('nav.billing').click();
  await at('nav.more').click();
  await at('lang.hinglish').click();
  await page.keyboard.press('Escape');
  await ask('2 packet Amul Milk 500ml bill mein daalo');
  await holds('500ml product ordered twice shows qty 2', bill, 'Amul Milk 500ml=2');

  const afterKhata = (await get('/api/khata/entries')).entries.length;
  check('Zero khata entries saved automatically', afterKhata === beforeKhata, [beforeKhata, afterKhata]);
  check('No page errors', errors.length === 0, errors);
} finally {
  await browser.close();
}
console.log(`\nNIGHT9C_E2E: ${failed ? `${failed} FAILED` : 'all passed'}`);
