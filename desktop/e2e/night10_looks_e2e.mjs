// Night 10: pictures for a person to look at, plus the few layout facts a script can judge. Run with E2E_SEED_DAYS=90.
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const dir = process.env.E2E_SCREENSHOT_DIR;
const api = url.searchParams.get('api_base');
const headers = { 'X-Dukaan-Token': url.searchParams.get('launch_token'), 'Content-Type': 'application/json' };
const post = async (path, body) => {
  const r = await fetch(api + path, { method: 'POST', headers, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(`${path} ${r.status} ${await r.text()}`);
  return r.json();
};
let passed = 0, failed = 0;
const check = (name, ok, got) => {
  if (ok) passed += 1;
  else { failed += 1; process.exitCode = 1; }
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got: ${JSON.stringify(got)}`}`);
};
setTimeout(() => { console.log('FAIL  the run did not finish in 80 s'); process.exit(1); }, 80000).unref();

const LONG = 'आशीर्वाद सुपीरियर एमपी शरबती चक्की ताज़ा आटा पारिवारिक पैक 10 किलो';
await post('/api/products', { product_name: LONG, unit_price: 545, opening_stock: 12 });
for (const [name, mobile] of [['Meena Gupta', '9000000031'], ['Meena Sharma', '9000000032']]) await post('/api/customers', { name, mobile, confirmed: true });
const bill = await post('/api/bills/commit', { customer_name: 'श्रीमती लक्ष्मीबाई रामचंद्र कुलकर्णी', payment_mode: 'cash', amount_paid: 500, confirmed: true, items: [{ product_name: LONG, quantity: 2, unit_price: 545 }] });

const browser = await chromium.launch({ headless: true });
const errors = [];
const run = async (name, width, lang, theme, large) => {
  const page = await (await browser.newContext({ viewport: { width, height: 768 }, reducedMotion: 'reduce' })).newPage();
  page.setDefaultTimeout(8000);
  page.on('pageerror', (e) => errors.push(e.message));
  const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
  const shot = async (what) => {
    await page.waitForTimeout(250);
    await page.screenshot({ path: `${dir}/${name}_${what}.png` });
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check(`${name} ${what}: nothing runs off the side`, wide <= 0, wide);
  };
  await page.goto(url.href, { waitUntil: 'networkidle' });
  await at('nav.more').click();
  await at(`lang.${lang}`).click();
  if ((await page.evaluate(() => document.documentElement.classList.contains('dark'))) !== (theme === 'dark')) await at('theme.dark').click();
  await at(large ? 'text.large' : 'text.normal').click();
  await page.keyboard.press('Escape');
  await shot('home');

  await at('nav.billing').click();
  await at('billing.search').fill(LONG.slice(0, 12));
  await page.getByText(LONG).first().click();
  await at('billing.search').fill('Parle');
  await page.keyboard.press('Enter');
  await shot('billing');
  const save = await at('billing.save').boundingBox();
  check(`${name}: Save is on screen while billing`, save && save.y >= 0 && save.y + save.height <= 768, save);

  // A save whose answer was lost
  await page.route('**/api/bills/commit', async (route) => { await route.fetch(); await route.abort('connectionreset'); });
  await at('billing.save').click();
  await page.getByTestId('pending-save-check-btn').first().waitFor();
  await page.unroute('**/api/bills/commit');
  await page.evaluate(() => window.scrollTo(0, 0));
  await shot('billing_unknown_save');
  await page.getByTestId('pending-save-check-btn').first().click();
  await page.waitForTimeout(500);
  while (await page.getByTestId('pending-save-dismiss-btn').count()) await page.getByTestId('pending-save-dismiss-btn').first().click();

  await at('billing.reprint').and(page.locator(`[aria-label*="${bill.invoice_no}"]`)).first().click();
  const frame = page.frameLocator('iframe[title="A4 Bill Receipt"]');
  await frame.locator('body').waitFor();
  const receipt = await frame.locator('body').innerText();
  check(`${name}: the receipt has the long Hindi name, the total and what is due`, receipt.includes(LONG) && /1,?090/.test(receipt) && /590/.test(receipt), receipt);
  check(`${name}: no thermal choice in submission mode`, !/58 ?mm|80 ?mm/i.test(await page.locator('body').innerText()));
  await shot('receipt');
  await page.keyboard.press('Escape');

  await at('assistant.open').click();
  await at('mode.approve').click();
  const say = async (text) => {
    const done = page.waitForResponse((r) => r.url().endsWith('/api/intent/route') && r.request().postDataJSON().text === text);
    await at('assistant.input').fill(text);
    await at('assistant.input').press('Enter');
    await done;
    await page.waitForTimeout(300);
  };
  await say(lang === 'hi' ? 'मीना के 450 उधार लिखो' : "Put 450 on Meena's credit account");
  await shot('khata_question');
  await say(lang === 'hi' ? 'नहीं, 350' : 'No, 350');
  await say('2');
  const ok = page.getByTestId('sarthi-confirm-btn');
  await ok.and(page.locator(':enabled')).waitFor();
  await page.evaluate(() => document.activeElement?.blur());
  await shot('khata_approval');
  const box = await ok.boundingBox();
  check(`${name}: the approval button is on screen`, box && box.y >= 0 && box.y + box.height <= 768 && box.x + box.width <= width, box);
  await page.getByRole('button', { name: /\[Esc\]/ }).click();
  check(`${name}: the stop button closes the review`, await ok.waitFor({ state: 'hidden' }).then(() => true, () => false));
  if (!(await page.getByTestId('assistant-panel').isVisible())) await at('assistant.open').click().catch(() => {});
  await at('assistant.close').click().catch(() => {});

  await at('nav.insights').click();
  await page.getByTestId('tomorrow-forecast').waitFor();
  await page.waitForLoadState('networkidle');
  await shot('reports');
  const cut = await page.evaluate(() => [...document.querySelectorAll('main p.tabular-nums')].filter((p) => /^₹[\d,.]+$/.test(p.textContent) && p.getClientRects().length && (p.scrollWidth > p.clientWidth + 1 || p.offsetHeight > 1.8 * parseFloat(getComputedStyle(p).fontSize))).map((p) => p.textContent));
  check(`${name}: every rupee figure is whole and on one line`, cut.length === 0, cut);
  await page.getByTestId('tomorrow-forecast').scrollIntoViewIfNeeded();
  await shot('reports_forecast');
  if (lang === 'hi') {  // stale words after a switch
    const deva = await page.locator('main').innerText();
    check(`${name}: reports speak Hindi`, !/\b(Expected|Likely|Forecast|Refund|andaza|bikri|kal ki)\b/.test(deva), deva.match(/\b(Expected|Likely|Forecast|Refund|andaza|bikri|kal ki)\b.*/)?.[0]);
    await at('nav.more').click();
    await at('lang.hinglish').click();
    await page.keyboard.press('Escape');
    await page.waitForTimeout(600);
    const roman = await page.locator('main').innerText();
    const left = roman.split('\n').filter((l) => /[\u0900-\u097f]/.test(l) && !l.includes('लक्ष्मी') && !l.includes('आशीर्वाद'));
    check(`${name}: no Hindi script is left after switching to Hinglish`, left.length === 0, left.slice(0, 6));
    await shot('reports_hinglish');
  }
  await page.close();
};
try {
  await Promise.all([run('hi_large_1024_light', 1024, 'hi', 'light', true), run('en_1366_dark', 1366, 'en', 'dark', false)]);
  await Promise.all([run('hi_large_1024_dark', 1024, 'hi', 'dark', true), run('en_1366_light', 1366, 'en', 'light', false)]);
  check('No page errors', errors.length === 0, errors);
  console.log(`\nNIGHT10_LOOKS_E2E: ${passed} passed, ${failed} failed`);
} finally {
  await browser.close();
}
