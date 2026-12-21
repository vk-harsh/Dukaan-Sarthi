// Night 8: the owner's Restore screen against a real server with a synthetic shop.
// List, preview, cancel, wrong PIN, damaged and incomplete sets, unsaved work, unanswered saves, keyboard, three languages,
// two screen sizes, staff, a second window, and a new bill after the restore.
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const url = new URL(process.env.E2E_UI_URL);
const apiBase = url.searchParams.get('api_base');
const headers = { 'X-Dukaan-Token': url.searchParams.get('launch_token'), 'Content-Type': 'application/json' };
const shots = process.env.E2E_SCREENSHOT_DIR;
const PIN = '4071';

let failed = 0;
const check = (name, ok, got) => {
  if (!ok) { failed += 1; process.exitCode = 1; }
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got: ${JSON.stringify(got)}`}`);
};
const get = async (p) => (await fetch(apiBase + p, { headers })).json();
const post = async (p, body) => (await fetch(apiBase + p, { method: 'POST', headers, body: JSON.stringify(body) })).json();

const tea = (await post('/api/products', { product_name: 'Test Chai', unit_price: 100, opening_stock: 20 })).product;
const sell = (customer) => post('/api/bills/commit', {
  customer_name: customer, confirmed: true, payment_mode: 'cash',
  items: [{ product_id: tea.id, product_name: tea.product_name, quantity: 1, unit_price: 100 }],
});
await post('/api/shop/profile', { shop_name: 'Synthetic Kirana' });
await sell('Asha');
const good = (await post('/api/backup')).backup_file;
const { folder } = await get('/api/backups');
if (!/dukaan_e2e_/.test(folder)) throw new Error(`Not a disposable shop: ${folder}`);
const copySet = (stem, change) => {
  for (const end of ['.duckdb', '.sqlite', '.manifest.json']) {
    let data = fs.readFileSync(path.join(folder, good.replace('.duckdb', end)));
    if (end === '.manifest.json') data = Buffer.from(data.toString('utf8').replaceAll(good.replace('.duckdb', ''), stem));
    data = change(end, data);
    if (data) fs.writeFileSync(path.join(folder, stem + end), data);
  }
};
copySet('dukaan_backup_incomplete', (end, data) => (end === '.sqlite' ? null : data));
copySet('dukaan_backup_damaged', (end, data) => {
  if (end === '.manifest.json') return Buffer.from(data.toString('utf8').replace(/"created_at": [\d.]+/, '"created_at": 1700000000'));
  if (end === '.sqlite') data[data.length - 40] ^= 0xff;
  return data;
});
await sell('Ravi');
await sell('Meena');

const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1024, height: 768 } });
const page = await context.newPage();
const errors = [];
page.on('pageerror', (e) => errors.push(e.message));
const id = (p, name) => p.locator(`[data-sarthi-id="${name}"]`);
const tid = (name) => page.getByTestId(name);
const openShop = async (p) => {
  await p.goto(url.href);
  await id(p, 'section.dashboard_kpis').waitFor();
};
const language = async (lang) => {
  await id(page, 'nav.more').click();
  await id(page, `lang.${lang}`).click();
  await page.keyboard.press('Escape');
};
const openSettings = async () => {
  await id(page, 'nav.more').click();
  await id(page, 'nav.settings').click();
  await tid('restore-open').waitFor();
};
const billCount = async () => (await get('/api/bills')).bills.length;
const scopeNow = async () => (await get('/health')).shop_scope;

try {
  await openShop(page);
  await language('en');
  await openSettings();

  // ── The list ──
  await tid('restore-open').click();
  await tid('restore-choose').first().waitFor();
  check('Only whole sets are offered', (await tid('restore-choose').count()) === 2, await tid('restore-list').innerText());
  check('The list names the shop and what is inside', /Synthetic Kirana/.test(await tid('restore-list').innerText()) && /1 bill, 1 product/.test(await tid('restore-list').innerText()), await tid('restore-list').innerText());
  check('A set with a missing file is explained, not offered', /dukaan_backup_incomplete/.test(await tid('restore-skipped').innerText()));
  await page.screenshot({ path: `${shots}/night8_restore_list_en_1024.png` });

  // ── A set damaged in the middle passes the quick list, and is refused by the preview ──
  await tid('restore-choose').last().click();
  await page.getByRole('alert').filter({ hasText: /damaged/ }).waitFor();
  check('A damaged set is refused before any confirmation', (await tid('restore-preview').count()) === 0);

  // ── Preview, then the owner PIN has to be made first ──
  const scope = await scopeNow();
  await tid('restore-choose').first().click();
  await tid('restore-preview').waitFor();
  const seen = await tid('restore-preview').innerText();
  check('Preview shows both sides', /3 bills/.test(seen) && /1 bill,/.test(seen) && /will be removed/.test(seen), seen);
  check('Without an owner PIN it cannot be confirmed', await tid('restore-commit').isDisabled());
  await tid('restore-make-pin').click();
  await id(page, 'pin.value').fill(PIN);
  await id(page, 'pin.again').fill(PIN);
  await id(page, 'pin.save').click();
  await id(page, 'pin.noted').click();
  await tid('restore-commit').waitFor();
  check('Making a PIN keeps the owner signed in', (await get('/api/auth/role')).role === 'owner');

  // ── Deliberate confirmation ──
  await tid('restore-pin').fill(PIN);
  await tid('restore-commit').click();
  await page.getByRole('alert').filter({ hasText: /Tick the box/ }).waitFor();
  await tid('restore-agree').check();
  await tid('restore-pin').fill('9999');
  await tid('restore-commit').click();
  await page.getByRole('alert').filter({ hasText: /Incorrect PIN/ }).waitFor();
  check('A wrong PIN is cleared from the box', (await tid('restore-pin').inputValue()) === '');
  await tid('restore-cancel').click();
  await tid('restore-dialog').waitFor({ state: 'detached' });
  check('Preview, wrong PIN and cancel changed nothing', (await billCount()) === 3 && (await scopeNow()) === scope);

  // ── Readable in three languages at both sizes ──
  for (const [lang, width] of [['hi', 1024], ['hinglish', 1366], ['en', 1366], ['hi', 1366]]) {
    await page.setViewportSize({ width, height: 768 });
    await language(lang);
    await tid('restore-open').click();
    await tid('restore-choose').first().click();
    await tid('restore-preview').waitFor();
    const fits = await page.evaluate(() => {
      const dialog = document.querySelector('dialog[open]');
      const box = dialog.getBoundingClientRect();
      const button = document.querySelector('[data-testid="restore-commit"]').getBoundingClientRect();
      return dialog.scrollWidth <= dialog.clientWidth && box.left >= 0 && box.right <= innerWidth && button.bottom <= innerHeight;
    });
    check(`Preview fits the screen: ${lang} ${width}`, fits);
    const text = await tid('restore-preview').innerText();
    check(`Preview is in the chosen language: ${lang} ${width}`, lang === 'en' ? /Replace data/.test(text) : lang === 'hi' ? /डेटा बदल दें/.test(text) && !/will be/.test(text) : /Data badal dein/.test(text), text);
    await page.screenshot({ path: `${shots}/night8_restore_preview_${lang}_${width}.png` });
    await page.keyboard.press('Escape');
    await tid('restore-dialog').waitFor({ state: 'detached' });
  }
  await language('en');

  // ── A save nobody has checked blocks the restore ──
  await id(page, 'nav.billing').click();
  await id(page, 'billing.search').fill('Test Chai');
  await page.getByText('Test Chai').first().click();
  await page.route('**/api/bills/commit', (r) => r.abort('connectionreset'));
  await id(page, 'billing.save').click();
  await tid('pending-save-check-btn').waitFor();
  await page.unroute('**/api/bills/commit');
  await openSettings();
  await tid('restore-open').click();
  await page.getByText(/may not have been saved/).waitFor();
  check('An unanswered save blocks the restore', (await tid('restore-choose').count()) === 0);
  await tid('restore-cancel').click();
  await tid('pending-save-check-btn').click();
  await page.getByText(/Not found in records/).waitFor();
  await tid('pending-save-dismiss-btn').click();

  // ── A second window stays open on the old records ──
  const other = await context.newPage();
  await openShop(other);

  // ── Restore by keyboard only. The unfinished bill is named first ──
  await tid('restore-open').focus();
  await page.keyboard.press('Enter');
  await tid('restore-choose').first().focus();
  await page.keyboard.press('Enter');
  await tid('restore-preview').waitFor();
  check('Unfinished work is named before it is discarded', /unfinished bill/.test(await tid('restore-preview').innerText()));
  await tid('restore-agree').focus();
  await page.keyboard.press('Space');
  await page.keyboard.press('Tab');
  await page.keyboard.type(PIN);
  let posts = 0;
  page.on('request', (r) => { if (r.url().endsWith('/api/restore')) posts += 1; });
  await page.keyboard.press('Enter');
  await page.keyboard.press('Enter');
  await tid('restored-notice').waitFor({ timeout: 20000 });
  check('Pressing Enter twice restores once', posts === 1, posts);
  check('The app opens again on the restored shop', /Synthetic Kirana/.test(await tid('restored-notice').innerText()), await tid('restored-notice').innerText());
  await page.screenshot({ path: `${shots}/night8_restore_done_en_1366.png` });
  const bills = (await get('/api/bills')).bills;
  check('Bills are those of the backup', bills.length === 1 && bills[0].customer_name === 'Asha', bills);
  check('Stock is that of the backup', (await get('/api/products')).products[0].stock === 19);
  await id(page, 'nav.billing').click();
  await id(page, 'billing.search').waitFor();
  check('The unfinished bill of the old records is gone', await id(page, 'billing.save').isDisabled());
  const kept = (await get('/api/backups')).backups.find((b) => b.kind === 'before_restore');
  check('The shop from before the restore is kept', kept?.counts.bills === 3, kept);

  // ── The second window cannot write old work into the restored shop ──
  await id(other, 'nav.billing').click();
  await id(other, 'billing.search').fill('Test Chai');
  await other.getByText('Test Chai').first().click();
  await id(other, 'billing.save').click();
  await other.getByTestId('shop-changed').waitFor();
  check('A window from before the restore cannot save', (await billCount()) === 1);
  await other.close();

  // ── And billing goes on ──
  await page.reload();
  await id(page, 'section.dashboard_kpis').waitFor();
  await id(page, 'nav.billing').click();
  await id(page, 'billing.search').fill('Test Chai');
  await page.getByText('Test Chai').first().click();
  const next = page.waitForResponse('**/api/bills/commit');
  await id(page, 'billing.save').click();
  const made = await (await next).json();
  check('A new bill continues the numbers', made.success && made.invoice_no.endsWith('00002'), made);

  // ── Staff ──
  await id(page, 'nav.more').click();
  // The switch is a request; reloading before it returns would come back as owner.
  const switched = page.waitForResponse((r) => r.url().endsWith('/api/auth/role') && r.request().method() === 'POST');
  await id(page, 'role.staff').click();
  await switched;
  await page.keyboard.press('Escape');
  await page.reload();
  await id(page, 'section.dashboard_kpis').waitFor();
  await id(page, 'nav.more').click();
  check('Staff do not see Settings or Restore', (await id(page, 'nav.settings').count()) === 0 && (await tid('restore-open').count()) === 0);
  check('No page errors', errors.length === 0, errors);
} finally {
  await browser.close();
}
console.log(`\nNIGHT8_RESTORE_E2E: ${failed ? `${failed} FAILED` : 'all passed'}`);
