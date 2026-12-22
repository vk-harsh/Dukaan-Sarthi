// Night 11: replies to an open question, up to the record that is saved by hand.
//   1. "लक्ष्मी ने 260 दिए" → "UPI से दिए" → the account is chosen → "नहीं, बैंक से" → saved by hand: ₹260, bank, once.
//   2. A whole new entry said during a question is about its own person and amount.
//   3. Stop: nothing can be confirmed any more, and nothing was saved.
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
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got: ${JSON.stringify(got)}`}`);
};
setTimeout(() => { console.log('FAIL  the run did not finish in 75 s'); process.exit(1); }, 75000).unref();

for (const [name, mobile] of [['Meena Gupta', '9000000031'], ['Meena Sharma', '9000000032'], ['Lakshmi', '9000000033']]) {
  await call('POST', '/api/customers', { name, mobile, confirmed: true });
}

const browser = await chromium.launch({ headless: true });
try {
  const page = await (await browser.newContext({ viewport: { width: 1366, height: 768 }, reducedMotion: 'reduce' })).newPage();
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
  const panel = page.getByTestId('assistant-panel');
  const openPanel = async () => { if (!(await panel.isVisible())) await at('assistant.open').click(); await panel.waitFor(); };
  const ask = async (text) => {
    await openPanel();
    const routed = page.waitForResponse((r) => r.url().endsWith('/api/intent/route') && r.request().postDataJSON().text === text);
    await at('assistant.input').fill(text);
    await at('assistant.input').press('Enter');
    return (await routed).json();
  };
  const language = async (code) => {
    await at('nav.more').click();
    await at(`lang.${code}`).click();
    await page.keyboard.press('Escape');
  };
  const entries = async () => (await call('GET', '/api/khata/entries')).entries;

  await page.goto(url.href, { waitUntil: 'networkidle' });
  await language('hi');

  const form = () => page.evaluate(() => {
    const value = (id) => document.querySelector(`[data-testid="${id}"]`)?.value;
    return { customer: value('khata-customer-input'), amount: value('khata-amount-input'), mode: [...document.querySelectorAll('main select')].map((s) => s.value).find((v) => ['cash', 'upi', 'bank'].includes(v)) };
  });
  const settle = () => page.waitForTimeout(500);

  // 1
  await openPanel();
  await at('mode.approve').click();
  await ask('लक्ष्मी ने 260 दिए');
  const way = await ask('UPI से दिए');
  check('How it was paid is kept and the account is still asked', /260/.test(way.message) && /UPI/.test(way.message) && way.clarification_options.length === 2, way.message);
  await page.getByTestId('clarify-opt-1').click();
  await page.getByTestId('khata-amount-input').waitFor();
  await settle();
  const first = await form();
  check('The form shows Lakshmi, ₹260 and UPI', first.customer === 'Lakshmi' && first.amount === '260' && first.mode === 'upi', first);
  const patch = await ask('नहीं, बैंक से');
  await settle();
  const second = await form();
  check('A later "from the bank" changes the form', patch.patch?.payment_mode === 'bank' && second.mode === 'bank' && second.amount === '260', second);
  check('and the answer says so', /बैंक/.test(await panel.innerText()));
  check('Nothing is saved so far', (await entries()).length === 0);
  await page.getByTestId('khata-submit-btn').click();
  await page.waitForFunction(() => !document.querySelector('[data-testid="khata-amount-input"]').value);
  const book = await call('GET', '/api/daybook/summary');
  check('Saved by hand: one bank payment of ₹260', book.entries.length === 1 && book.entries[0].mode === 'bank' && book.entries[0].amount === 260, book.entries);
  check('and Lakshmi has ₹260 in hand', (await call('GET', '/api/khata/account?customer=Lakshmi')).balance === -260);

  // 2
  await ask('मीना को 85 उधार लिखो');
  const other = await ask('लक्ष्मी को 90 उधार लिखो');
  check('A whole new entry asks about its own person', /90/.test(other.message) && /लक्ष्मी/.test(other.message) && !/मीना/.test(other.message), other.message);
  await page.getByTestId('clarify-opt-1').click();
  await page.waitForFunction(() => document.querySelector('[data-testid="khata-amount-input"]')?.value === '90');
  await settle();
  check('The form shows Lakshmi and ₹90', (await form()).customer === 'Lakshmi', await form());

  // 3
  await ask('रुको');
  await settle();
  check('Stop takes the save button of the review away', !(await page.getByTestId('sarthi-confirm-btn').isVisible().catch(() => false)));
  for (const yes of ['हाँ', 'save karo', 'पुराना खाता']) await ask(yes);
  await settle();
  check('No later yes saves it', (await call('GET', '/api/khata/entries')).entries.filter((e) => e.action === 'udhaar_debit').length === 0 && (await call('GET', '/api/daybook/summary')).entries.length === 1);

  check('No page errors', errors.length === 0, errors);
  console.log(`\nNIGHT11_ASSISTANT_E2E: ${passed} passed, ${failed} failed`);
} finally {
  await browser.close();
}
