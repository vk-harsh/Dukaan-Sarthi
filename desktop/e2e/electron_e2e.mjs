// Starts the real desktop app on an empty temporary shop. Run: node e2e/electron_e2e.mjs [path to a built .exe]
// Needs `npm run build:web` and `npm run build:electron` first. The browser tests cannot see these problems.
import { _electron as electron } from '@playwright/test';
import fs from 'fs';
import os from 'os';
import path from 'path';

const builtExe = process.argv[2];
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'sarthi-desktop-'));
let failed = 0;
const check = (name, ok, got) => {
  if (!ok) failed++;
  console.log(ok ? 'PASS ' : 'FAIL ', name, ok ? '' : JSON.stringify(got));
};

const began = Date.now();
const app = await electron.launch({
  executablePath: builtExe,
  args: [...(builtExe ? [] : ['.']), `--user-data-dir=${path.join(temp, 'profile')}`],
  env: { ...process.env, DUKAAN_DATA_DIR: path.join(temp, 'shop'), DUKAAN_USE_DIST: '1', DUKAAN_DISABLE_OS_HOOKS: '1' },
});
try {
  const page = await app.firstWindow();
  await page.waitForLoadState('domcontentloaded');
  const windowMs = Date.now() - began;
  const opening = await page.locator('main').innerText();
  check('no error is shown while the shop opens', !/nahi khul raha/.test(opening), opening);
  await page.locator('[data-sarthi-id="section.dashboard_kpis"], [data-testid="home-new"]').first().or(page.locator('text=Engine Online')).first().waitFor({ state: 'attached', timeout: 60000 });
  console.log(`INFO  window after ${windowMs} ms, shop open after ${Date.now() - began} ms`);

  const shell = await app.evaluate(({ BrowserWindow, globalShortcut, screen }) => {
    const [win] = BrowserWindow.getAllWindows();
    return {
      windows: BrowserWindow.getAllWindows().length,
      escapeTaken: globalShortcut.isRegistered('Escape'),
      minimum: win.getMinimumSize(),
      screen: screen.getPrimaryDisplay().workAreaSize,
    };
  });
  check('only one window is open', shell.windows === 1, shell);
  check('Escape is left to other programs', shell.escapeTaken === false, shell);
  check('the window can be small enough for a 1024x768 screen', shell.minimum[0] <= 1024 && shell.minimum[1] <= 728, shell);

  // Automation of other programs takes Escape and opens the drawing window, and gives both back.
  const state = () =>
    app.evaluate(({ BrowserWindow, globalShortcut }) => [BrowserWindow.getAllWindows().length, globalShortcut.isRegistered('Escape')]);
  await page.evaluate(() => window.dukaanAPI.setAutomating(true));
  await page.waitForTimeout(300);
  const armed = await state();
  check('automation opens the drawing window', armed[0] === 2, armed);
  await page.evaluate(() => window.dukaanAPI.setAutomating(false));
  await page.waitForTimeout(500);
  const idle = await state();
  check('both are given back afterwards', idle[0] === 1 && idle[1] === false, idle);

  // The first bill, then the app is closed and opened again by the caller if needed.
  await page.locator('[data-agent-id="nav-billing"]').click();
  await page.locator('[data-sarthi-id="billing.search"]').waitFor({ timeout: 15000 });
  await page.locator('[data-agent-id="nav-insights"]').click();
  await page.locator('[data-sarthi-id="section.insights_charts"]').waitFor({ timeout: 15000 });
  check('screens loaded on demand open from disk', true);

  const memory = await app.evaluate(({ app: a }) =>
    a.getAppMetrics().map((m) => [m.type, Math.round(m.memory.workingSetSize / 1024)])
  );
  console.log('INFO  memory MB', JSON.stringify(memory), 'total', memory.reduce((sum, [, mb]) => sum + mb, 0));
  if (process.env.E2E_OUT) await page.screenshot({ path: path.join(process.env.E2E_OUT, 'electron.png') });
} catch (e) {
  failed++;
  console.log('FAIL ', e.message);
} finally {
  await app.close();
}
// The server stops a moment after the app and holds its files until then.
for (let i = 0; i < 20; i++) {
  try {
    fs.rmSync(temp, { recursive: true, force: true });
    break;
  } catch {
    await new Promise((r) => setTimeout(r, 250));
  }
}
check('the server stopped with the app', !fs.existsSync(temp), temp);
process.exit(failed ? 1 : 0);
