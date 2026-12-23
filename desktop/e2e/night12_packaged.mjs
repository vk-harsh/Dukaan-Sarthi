// Night 12: the built app on a throwaway copy of the 90-day demo shop. Nothing is installed; no microphone is used.
//   node e2e/night12_packaged.mjs "<...>/win-unpacked/Dukaan Sarthi.exe" <seeded shop folder> <folder for pictures> <version>
// The order below is the one the 1.0.4 build answered with "Nothing added". Each saved figure is read back from the shop's own books.
import { _electron as electron } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const [exe, seeded, shots, version] = process.argv.slice(2);
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'sarthi-n12-'));
const shop = path.join(temp, 'shop'), empty = path.join(temp, 'empty');
fs.cpSync(seeded, shop, { recursive: true });
fs.mkdirSync(empty);
fs.mkdirSync(shots, { recursive: true });
const seen = [];
let failed = 0;
const check = (name, ok, got) => { if (!ok) failed += 1; seen.push({ check: name, ok: !!ok, ...(ok ? {} : { got }) }); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got: ${JSON.stringify(got)?.slice(0, 700)}`}`); };
const info = (o) => { seen.push(o); console.log('INFO ', JSON.stringify(o)); };
setTimeout(() => { console.log('FAIL  the run did not finish in 150 s'); process.exit(1); }, 150000).unref();
const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(DUKAAN_|GEMINI|GOOGLE|OLLAMA|OPENAI|ANTHROPIC|SUBMISSION|E2E_)/i.test(k)));
const ps = (script) => execFileSync('powershell', ['-NoProfile', '-Command', script], { windowsHide: true }).toString().trim();
const outside = [], errors = [];

const open = async () => {
  const began = Date.now();
  const app = await electron.launch({ executablePath: exe, cwd: empty, args: [`--user-data-dir=${path.join(temp, 'profile')}`, '--force-device-scale-factor=1.5'], env: { ...env, DUKAAN_DATA_DIR: shop, DUKAAN_DISABLE_OS_HOOKS: '1' } });
  const page = await app.firstWindow();
  page.setDefaultTimeout(12000);
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('request', (r) => { const u = new URL(r.url()); if (/^(http|ws)/.test(u.protocol) && !['127.0.0.1', 'localhost'].includes(u.hostname)) outside.push(u.hostname); });
  await page.locator('[data-sarthi-id="section.dashboard_kpis"]').waitFor({ timeout: 60000 });
  info({ shop_on_screen_ms: Date.now() - began });
  await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].setContentSize(1280, 720));
  const at = (id) => page.locator(`[data-sarthi-id="${id}"]`), tid = (id) => page.getByTestId(id);
  const call = (p) => page.evaluate(async (url) => {
    const r = await fetch(new URLSearchParams(location.search).get('api_base') + url, { headers: { 'X-Dukaan-Token': window.dukaanAPI.getLaunchToken() } });
    return r.ok ? r.json() : { status: r.status };
  }, p);
  const quiet = async () => { await page.waitForLoadState('networkidle'); await page.waitForTimeout(300); };
  const say = async (text) => {
    const done = page.waitForResponse((r) => r.url().endsWith('/api/intent/route') && r.request().postDataJSON().text === text);
    await at('assistant.input').fill(text);
    await at('assistant.input').press('Enter');
    const j = await (await done).json();
    await quiet();
    info({ said: text, answer: j.message, status: j.execution_status, choices: (j.clarification_options ?? []).map((o) => o.label) });
    return j;
  };
  const set = async (id) => { if (!(await tid('more-menu').isVisible())) await at('nav.more').click(); await at(id).click(); await page.keyboard.press('Escape'); };
  const nav = async (name) => { await page.locator(`[data-agent-id="nav-${name}"]`).click(); await quiet(); };
  const shot = async (n) => { await page.waitForTimeout(400); await page.screenshot({ path: path.join(shots, `${n}.png`), caret: 'hide' }); };
  const books = async () => {
    const [bills, day, goods] = [await call('/api/bills'), await call('/api/daybook/summary'), await call('/api/products')];
    return { bill: bills.bills[0], cash: day.expected_cash, stock: Object.fromEntries(goods.products.map((p) => [p.product_name, Number(p.stock)])) };
  };
  const lines = () => at('billing.line').count();
  return { app, page, at, tid, call, say, set, nav, shot, books, lines, quiet, own: await app.evaluate(() => process.pid) };
};
const backends = (own) => ps(`Get-CimInstance Win32_Process -Filter "ParentProcessId=${own} AND Name='dukaan-backend.exe'" | ForEach-Object { $_.ProcessId }`).split(/\s+/).filter(Boolean).map(Number);
const alive = (pid) => { try { process.kill(pid, 0); return true; } catch { return false; } };
const close = async (one) => {
  const pids = backends(one.own);
  await one.app.close();
  for (let i = 0; i < 40 && pids.some(alive); i++) await new Promise((r) => setTimeout(r, 250));
  check('closing the app ends its backend', !pids.some(alive), pids);
};

const ORDER = {
  en: 'Make a bill: 2 kg sugar, 1 packet of atta, 2 packets of Parle-G and 3 packets of incense sticks please',
  hi: 'भैया 2 किलो चीनी, 1 पैकेट आटा, 2 पैकेट पारले जी और 3 पैकेट अगरबत्ती भेज दो',
  hinglish: '2 kilo cheeni, 1 packet atta, 2 packet Parle-G aur 3 packet agarbatti bhej do',
};
let one = await open();
try {
  let { app, page, at, tid, call, say, set, nav, shot, books, lines, quiet } = one;
  const about = await app.evaluate(({ app: a }) => ({ version: a.getVersion(), packaged: a.isPackaged }));
  const health = await call('/health');
  info({ ...about, backend: health.version, status: health.status });
  check('the window and the backend say the same new version, from a package', about.version === version && health.version === version && about.packaged, [about, health]);
  const kids = ps(`$b = Get-CimInstance Win32_Process -Filter "ParentProcessId=${one.own} AND Name='dukaan-backend.exe'"; $all = @($b) + @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($b.ProcessId)"); $all | ForEach-Object { $_.Name + ' ' + (Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue).MainWindowHandle }`).split(/\r?\n/).filter(Boolean);
  // The backend asks Windows about the disk and printers through a hidden PowerShell; the zero is "no window".
  info({ helpers: kids });
  check('one backend, and nothing it starts shows a window', backends(one.own).length === 1 && kids.every((k) => / 0$/.test(k)), kids);
  await set('lang.en');
  check('it opened the throwaway shop', /Sarthi Demo Store/.test(await tid('shop-name').innerText()));
  await shot('P01_home');

  // The whole order, in English, to one saved bill
  await nav('billing');
  await at('assistant.open').click();
  await at('mode.approve').click();
  const before = await books();
  await say(ORDER.en);
  check('three kinds of atta: it asks, and no bill opens yet', (await tid('clarification-options').getByRole('button').allInnerTexts()).filter((t) => /Atta/.test(t)).length === 3 && (await lines()) === 0);
  await shot('P02a_which_atta');
  await tid('clarify-opt-2').click();
  await quiet();
  const named = (await tid('assistant-panel').innerText());
  check('the known items are kept and the unknown one is named', /2 x Madhur Sugar 1kg/.test(named) && /1 x Aashirvaad Atta 5kg/.test(named) && /2 x Parle-G/.test(named) && /Incense/i.test(named) && (await lines()) === 0, named.slice(-500));
  await shot('P02b_not_in_stock');
  await tid('clarify-opt-1').click();
  await at('billing.line').nth(2).waitFor();
  await tid('sarthi-confirm-btn').and(page.locator(':enabled')).waitFor();
  const waiting = await books();
  check('the review shows ₹374 and nothing is saved', /₹374/.test(await tid('sarthi-review-box').innerText()) && waiting.bill.id === before.bill.id && waiting.cash === before.cash);
  await shot('P02_order_review');
  await tid('sarthi-confirm-btn').click();
  await page.waitForFunction(() => !document.querySelector('[data-sarthi-id="billing.line"]'));
  await quiet();
  const saved = await books();
  const fell = Object.fromEntries(Object.keys(before.stock).filter((n) => before.stock[n] !== saved.stock[n]).map((n) => [n, before.stock[n] - saved.stock[n]]));
  info({ bill: saved.bill.invoice_no, total: saved.bill.total, drawer: [before.cash, saved.cash], stock_fell_by: fell });
  check('one bill of ₹374, the drawer up by ₹374', saved.bill.id === before.bill.id + 1 && saved.bill.total === 374 && Math.round((saved.cash - before.cash) * 100) === 37400, saved.bill);
  check('stock fell by exactly the three goods', JSON.stringify(Object.entries(fell).sort()) === JSON.stringify([['Aashirvaad Atta 5kg', 1], ['Madhur Sugar 1kg', 2], ['Parle-G Gold 250g', 2]]), fell);
  await shot('P02c_saved');

  // The same goods in Hindi and Hinglish, with no command word: turned down, once by words and once at the review
  for (const [lang, stop] of [['hi', 'रहने दो'], ['hinglish', null]]) {
    await set(`lang.${lang}`);
    if (!(await tid('assistant-panel').isVisible())) await at('assistant.open').click();
    await say(ORDER[lang]);
    check(`${lang}: it asks which atta`, (await tid('clarification-options').getByRole('button').allInnerTexts()).filter((t) => /Atta/.test(t)).length === 3);
    if (stop) await say(stop);
    else {
      await tid('clarify-opt-2').click();
      await quiet();
      await tid('clarify-opt-1').click();
      await at('billing.line').nth(2).waitFor();
      await tid('sarthi-cancel-btn').click();
      await quiet();
    }
    check(`${lang}: stopped, and nothing was saved`, JSON.stringify(await books()) === JSON.stringify(saved));
    if (await at('billing.clear').isVisible()) await at('billing.clear').click();
  }
  // An amount taken back, and a plain statement
  await say('2 kilo cheeni, nahi, 3 kilo cheeni');
  await at('billing.line').first().waitFor();
  check('an amount taken back: one line of 3', (await lines()) === 1 && (await at('billing.line_quantity').first().inputValue()) === '3', await lines());
  await tid('sarthi-cancel-btn').click();
  await at('billing.clear').click();
  await say('Meena ne paise nahi diye');
  check('"she did not pay" writes nothing', JSON.stringify(await books()) === JSON.stringify(saved));
  const money = await say('Ramesh ko 500 rupaye UPI kar do');
  check('it says it cannot send money', !(money.ui_plan ?? []).length && JSON.stringify(await books()) === JSON.stringify(saved), money.message);

  // One forecast and one order quantity on every screen
  await set('lang.en');
  const one_ = await call('/api/forecast/sales?days=7&lang=en');
  const digits = (t) => Number(t.replace(/[^\d.]/g, ''));
  await at('assistant.clear').click();
  const said = await say("What are tomorrow's expected sales?");
  await say('Which items are low on stock?');
  await say('Which of those sell fastest?');
  await say('Prepare a purchase list for the top three');
  await shot('P03_purchase_list');
  await at('assistant.close').click();
  await nav('insights');
  await tid('week-forecast').waitFor();
  const shown = { tomorrow: digits(await tid('tomorrow-forecast').innerText()), week: digits(await tid('week-forecast').innerText()) };
  check('Reports, Sarthi and the service give one forecast', shown.tomorrow === one_.tomorrow.expected && shown.week === one_.week.expected && digits(said.message.match(/₹([\d,.]*\d)/)?.[1] ?? '') === shown.tomorrow, [shown, one_.tomorrow, one_.week, said.message]);
  await page.locator('canvas').first().waitFor();
  await shot('P04_reports');

  // Staff see no profit. Without an owner PIN the app does not let anyone become staff, so a random one is set first.
  await at('nav.more').click();
  await at('role.staff').click();
  const pin = String(Math.floor(1000 + Math.random() * 9000));
  await at('pin.value').fill(pin);
  check('no staff mode before there is an owner PIN: it asks for one', (await call('/api/auth/role')).role === 'owner');
  await at('pin.again').fill(pin);
  await at('pin.save').click();
  await at('pin.noted').click();
  await quiet();
  if (/Owner/.test(await tid('role-badge').innerText())) await set('role.staff');
  await page.waitForFunction(() => /Staff/.test(document.querySelector('[data-testid="role-badge"]')?.textContent ?? ''));
  await nav('dashboard');
  check('staff see no profit or cost', !/profit|cost price/i.test(await page.locator('main').innerText()));
  await at('assistant.open').click();
  if (await at('assistant.clear').isVisible()) await at('assistant.clear').click();
  const refused = await say('What is our net profit today?');
  const reply = await tid('assistant-panel').innerText();
  info({ staff_profit_answer: refused.detail ?? refused.message, on_screen: reply.split('\n').filter(Boolean).slice(-6) });
  check('Sarthi refuses staff the profit, and says so', !/profit[^\n]*₹\s?\d/i.test(reply) && !/₹\s?\d/.test(JSON.stringify(refused)) && /owner/i.test(reply), reply.slice(-500));
  const direct = await page.evaluate(async () => (await fetch(`${new URLSearchParams(location.search).get('api_base')}/api/purchases`, { headers: { 'X-Dukaan-Token': window.dukaanAPI.getLaunchToken(), 'X-Dukaan-Session': sessionStorage.getItem('dukaan_session_id') ?? '' } })).status);
  check('and the service refuses staff as well', direct === 403, direct);
  await shot('P05_staff');
  await at('assistant.close').click();
  await at('nav.more').click();
  await at('role.owner').click();
  await at('pin.value').fill(pin);
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => /Owner/.test(document.querySelector('[data-testid="role-badge"]')?.textContent ?? ''));
  info({ memory_mb: ps(`$k = Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -eq ${one.own} -or $_.ParentProcessId -eq ${one.own} }; [math]::Round(($k | Measure-Object WorkingSetSize -Sum).Sum/1MB)`) });
  await set('lang.hi');
  await close(one);

  one = await open();
  ({ page, tid, books, shot } = one);
  check('opened again: Hindi is still chosen', (await page.evaluate(() => document.documentElement.lang)) === 'hi');
  const later = await books();
  check('opened again: the bill, stock and drawer are the same', JSON.stringify(later) === JSON.stringify(saved), later.bill);
  await shot('P06_reopened_hindi');
  await close(one);
} catch (e) {
  check('the run finished', false, e.message.slice(0, 700));
  await one.shot('failed').catch(() => {});
  await one.app.close().catch(() => {});
}
check('the working folder was left empty', fs.readdirSync(empty).length === 0, fs.readdirSync(empty));
check('no page errors', errors.length === 0, errors);
check('the window asked for nothing outside this computer', outside.length === 0, outside);
for (let i = 0; i < 40; i++) {
  try { fs.rmSync(temp, { recursive: true, force: true }); break; } catch { await new Promise((r) => setTimeout(r, 250)); }
}
check('nothing holds the throwaway shop open', !fs.existsSync(temp), temp);
fs.writeFileSync(path.join(shots, 'run.json'), JSON.stringify(seen, null, 1));
console.log(`\nNIGHT12_PACKAGED: ${failed ? `${failed} failed` : 'all passed'}`);
process.exit(failed ? 1 : 0);
