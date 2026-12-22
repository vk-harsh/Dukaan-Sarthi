// Night 10: docs/night10/DEMO_AND_RELEASE.md, step by step, in the built app on a throwaway copy of the 90-day shop.
//   node e2e/night10_demo_packaged.mjs "<...>/win-unpacked/Dukaan Sarthi.exe" <seeded shop folder> <folder for pictures>
// The app gets its own data folder AND its own profile; the owner's shop and window settings are never opened.
import { _electron as electron } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const [exe, seeded, shots] = process.argv.slice(2);
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'sarthi-n10-demo-'));
const shop = path.join(temp, 'shop');
fs.cpSync(seeded, shop, { recursive: true });
fs.mkdirSync(shots, { recursive: true });
let failed = 0;
const check = (name, ok, got) => { if (!ok) failed += 1; console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got: ${JSON.stringify(got)}`}`); };
setTimeout(() => { console.log('FAIL  the run did not finish in 120 s'); process.exit(1); }, 120000).unref();
const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(DUKAAN_|GEMINI|GOOGLE|SUBMISSION|E2E_)/.test(k)));

const open = async () => {
  const began = Date.now();
  const app = await electron.launch({ executablePath: exe, cwd: temp, args: [`--user-data-dir=${path.join(temp, 'profile')}`], env: { ...env, DUKAAN_DATA_DIR: shop, DUKAAN_DISABLE_OS_HOOKS: '1' } });
  const page = await app.firstWindow();
  page.setDefaultTimeout(10000);
  await page.locator('[data-sarthi-id="section.dashboard_kpis"]').waitFor({ timeout: 60000 });
  console.log(`INFO  shop on screen ${Date.now() - began} ms after launch`);
  return { app, page, at: (id) => page.locator(`[data-sarthi-id="${id}"]`), shot: (n) => page.screenshot({ path: path.join(shots, `${n}.png`) }) };
};
// Only children of the app this script started
const mainPid = (app) => app.evaluate(() => process.pid);
const backends = async (app) => execFileSync('powershell', ['-NoProfile', '-Command', `Get-CimInstance Win32_Process -Filter "ParentProcessId=${await mainPid(app)} AND Name='dukaan-backend.exe'" | ForEach-Object { $_.ProcessId }`]).toString().trim().split(/\s+/).filter(Boolean).map(Number);
const alive = (pid) => { try { process.kill(pid, 0); return true; } catch { return false; } };
const memory = async (app, pids) => {
  const own = await mainPid(app);
  const out = execFileSync('powershell', ['-NoProfile', '-Command', `$p = Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -eq ${own} -or $_.ParentProcessId -eq ${own} -or $_.ParentProcessId -eq ${pids[0]} }; $p | ForEach-Object { $_.Name + '=' + [math]::Round($_.WorkingSetSize/1MB) }`]).toString().trim().split(/\r?\n/);
  return `${out.length} processes, ${out.reduce((a, x) => a + Number(x.split('=').pop()), 0)} MB working set together (${out.join(', ')})`;
};
const close = async ({ app }, pids) => {
  await app.close();
  for (let i = 0; i < 40 && pids.some(alive); i++) await new Promise((r) => setTimeout(r, 250));
  check('closing the app ends its backend', !pids.some(alive), pids);
};

let one = await open();
try {
  let { page, at, shot } = one;
  let pids = await backends(one.app);
  check('one backend was started by this app', pids.length === 1, pids);
  // Setup: English, light, two more Meenas
  await at('nav.more').click();
  await at('lang.en').click();
  await page.keyboard.press('Escape');
  await at('nav.khata').click();
  await page.getByRole('button', { name: 'Customers', exact: true }).or(page.getByRole('tab', { name: 'Customers', exact: true })).first().click();
  for (const [name, mobile] of [['Meena Gupta', '9000000031'], ['Meena Sharma', '9000000032']]) {
    await page.getByLabel('Name', { exact: true }).fill(name);
    await page.getByLabel('Mobile', { exact: true }).fill(mobile);
    await page.getByLabel('Mobile', { exact: true }).press('Enter');
    await page.getByLabel('Name', { exact: true }).and(page.locator('[value=""]')).waitFor({ timeout: 5000 }).catch(() => {});
    await page.getByText(name).first().waitFor();
  }
  check('Offline is shown in the side bar', await page.getByText('Offline', { exact: true }).first().isVisible());

  // Minute 1: a bill
  await at('nav.billing').click();
  await at('billing.search').fill('2 parle');
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => /Added 2 × Parle-G Gold 250g/.test(document.body.innerText));
  await page.keyboard.press('F9');
  await page.waitForFunction(() => /₹50 · Walk-in/.test(document.body.innerText));
  await at('billing.reprint').first().click();
  const paper = page.frameLocator('iframe[title="A4 Bill Receipt"]').locator('body');
  const receipt = await paper.innerText();
  const number = receipt.match(/DS-\d{4}-\d{5}/)?.[0];
  check('two Parle-G make a Rs 50.00 bill with a number', /50\.00/.test(receipt) && !!number, receipt);
  check('only the A4 receipt is offered', !/58 ?mm|80 ?mm/i.test(await page.locator('body').innerText()));
  await shot('1_receipt');
  await page.keyboard.press('Escape');

  // Minute 2: Sarthi asks, takes a correction, and waits for the person
  const say = async (text) => {
    const done = page.waitForResponse((r) => r.url().endsWith('/api/intent/route') && r.request().postDataJSON().text === text);
    await at('assistant.input').fill(text);
    await at('assistant.input').press('Enter');
    const res = await (await done).json();
    await page.waitForTimeout(400);
    return res;
  };
  await at('assistant.open').click();
  await at('mode.approve').click();
  await say("Put 450 on Meena's credit account");
  const panel = page.locator('[data-sarthi-id="assistant.input"]').locator('xpath=ancestor::*[self::aside or @role="dialog" or @role="complementary"][1]');
  const asked = (await panel.count()) ? await panel.innerText() : await page.locator('body').innerText();
  check('Sarthi asks which Meena, and shows all three', ['Meena Gupta', 'Meena Joshi', 'Meena Sharma'].every((n) => asked.includes(n)), asked.slice(-600));
  await shot('2_which_meena');
  await say('No, 350');
  await say('Meena Gupta');
  const ok = page.getByTestId('sarthi-confirm-btn');
  await ok.and(page.locator(':enabled')).waitFor();
  check('the form holds Meena Gupta and 350, not saved yet', (await page.getByTestId('khata-customer-input').inputValue()) === 'Meena Gupta' && (await page.getByTestId('khata-amount-input').inputValue()) === '350');
  await shot('3_review');
  await ok.click();
  await page.waitForFunction(() => /Due ₹350/.test(document.body.innerText));
  check('after Approve & Save the due is ₹350', true);
  await shot('4_saved');

  // Minute 3: the forecast, then the same page in Hindi
  if (await at('assistant.close').isVisible().catch(() => false)) await at('assistant.close').click();
  await at('nav.insights').click();
  await page.getByTestId('tomorrow-forecast').scrollIntoViewIfNeeded();
  check('the forecast gives an amount and a likely range', /Likely range: ₹[\d,.]+ – ₹[\d,.]+/.test(await page.locator('main').innerText()));
  await shot('5_forecast');
  await at('nav.more').click();
  await at('lang.hi').click();
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => /कल की संभावित बिक्री/.test(document.querySelector('main').innerText));
  check('the same page is there in Hindi', true);
  await shot('5b_forecast_hindi');
  await at('nav.more').click();
  await at('lang.en').click();
  await page.keyboard.press('Escape');
  console.log('INFO  memory', await memory(one.app, pids));

  // The backend dies while the shop is open
  process.kill(pids[0]);
  await page.waitForTimeout(500);
  await page.getByRole('button', { name: 'Home', exact: true }).click();
  await at('section.dashboard_kpis').waitFor({ timeout: 30000 });
  let now = [];
  for (let i = 0; i < 20 && !(now.length === 1 && now[0] !== pids[0]); i++) { await page.waitForTimeout(500); now = await backends(one.app); }
  check('a backend that stops is started again', now.length === 1 && now[0] !== pids[0], now);
  await page.waitForTimeout(2500);
  await at('nav.khata').click();
  await page.waitForFunction(() => /Meena Gupta/.test(document.body.innerText), null, { timeout: 20000 });
  check('the window works again without being reopened', true);
  await close(one, now);

  // Open again
  one = await open();
  ({ page, at, shot } = one);
  pids = await backends(one.app);
  check('the language is remembered', /Today's Shop/.test(await page.locator('main').innerText()));
  await at('nav.billing').click();
  await page.waitForFunction((n) => document.body.innerText.includes(n), number);
  check('the bill is still there after closing and opening', true);
  await at('nav.khata').click();
  await page.waitForFunction(() => /Meena Gupta\s*[\s\S]{0,40}₹350/.test(document.body.innerText));
  check('so is the ₹350', true);
  await shot('6_after_reopening');
  await close(one, pids);
} catch (e) {
  failed += 1;
  console.log('FAIL  the run finished', e.message.slice(0, 700));
  await one.shot('failed').catch(() => {});
  await one.app.close().catch(() => {});
}
for (let i = 0; i < 20; i++) {
  try { fs.rmSync(temp, { recursive: true, force: true }); break; } catch { await new Promise((r) => setTimeout(r, 250)); }
}
check('nothing holds the throwaway shop open', !fs.existsSync(temp), temp);
console.log(`\nNIGHT10_DEMO_PACKAGED: ${failed ? `${failed} failed` : 'all passed'}`);
process.exit(failed ? 1 : 0);
