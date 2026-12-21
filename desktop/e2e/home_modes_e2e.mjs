// Night 1 E2E: Home Simple/Professional modes, calculations, failure paths, roles, and 16-case display matrix.
// Run via: python scripts/run_playwright_e2e.py home_modes_e2e.mjs  (optional NIGHT1_GROUP=flows|layout)
import fs from 'node:fs';
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const api = url.searchParams.get('api_base');
const token = url.searchParams.get('launch_token');
const dir = process.env.E2E_SCREENSHOT_DIR;
const group = process.env.NIGHT1_GROUP || 'all';
fs.mkdirSync(dir, { recursive: true });

let passed = 0;
let failed = 0;

const call = async (method, path, body, sessionId) => {
  const headers = { 'Content-Type': 'application/json', 'X-Dukaan-Token': token };
  if (sessionId) headers['X-Dukaan-Session'] = sessionId;
  const r = await fetch(api + path, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const j = await r.json();
  if (!r.ok) throw new Error(`${method} ${path} failed (${r.status}): ${JSON.stringify(j).slice(0, 200)}`);
  return j;
};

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

const bill = (name, quantity, unit_price, rest = {}) =>
  call('POST', '/api/bills/commit', {
    customer_name: 'Walk-in',
    payment_mode: 'cash',
    confirmed: true,
    items: [{ product_name: name, quantity, unit_price }],
    ...rest,
  });

const seedShop = async () => {
  await call('POST', '/api/products', {
    product_name: 'Aata 10kg',
    unit_price: 400,
    cost_price: 350,
    opening_stock: 20,
    category: 'Grocery',
  });
  await call('POST', '/api/products', {
    product_name: 'Sabun',
    unit_price: 40,
    opening_stock: 3,
    reorder_level: 5,
  });
  await bill('Aata 10kg', 3, 400);
  await bill('Sabun', 1, 40, { payment_mode: 'upi' });
  await bill('Aata 10kg', 1, 400, { payment_mode: 'udhaar', customer_name: 'Ramesh' });
};

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
page.setDefaultTimeout(8000);

const consoleErrors = [];
const pageErrors = [];
const failedRequests = [];
const scripts = [];
let allowErrors = false;

page.on('console', (m) => {
  if (m.type() === 'error' && !allowErrors) {
    consoleErrors.push(m.text().slice(0, 140));
  }
});
page.on('pageerror', (e) => {
  if (!allowErrors) pageErrors.push(String(e).slice(0, 140));
});
page.on('requestfailed', (r) => {
  if (!allowErrors) {
    try {
      failedRequests.push(`${r.method()} ${new URL(r.url()).pathname}`);
    } catch {
      failedRequests.push(r.method());
    }
  }
});
page.on('request', (r) => {
  if (r.url().endsWith('.js')) scripts.push(r.url().split('/').pop());
});

const at = (id) => page.locator(`[data-sarthi-id="${id}"]`);
// waitForLoadState can be satisfied by the previous page's idle event.
// Drain reads started by mode switches before navigating away, keeping requestfailed strict.
const reads = new Set();
page.on('request', r => {
  if (r.method() === 'GET' && r.url().includes('/api/')) reads.add(r);
});
page.on('requestfinished', r => reads.delete(r));
page.on('requestfailed', r => reads.delete(r));
async function drainReads() {
  const deadline = Date.now() + 10000;
  do {
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
    if (!reads.size) return;
    if (Date.now() > deadline) throw new Error('Unfinished reads: ' + [...reads].map(r => new URL(r.url()).pathname).join(', '));
    await page.waitForTimeout(25);
  } while (true);
}
const openHome = async () => {
  await drainReads();
  await page.goto(url.href, { waitUntil: 'networkidle' });
  await at('section.dashboard_kpis').waitFor();
};

const measureLayout = async (expectedAmount) => {
  return page.evaluate((expected) => {
    const root = document.querySelector('[data-sarthi-id="section.dashboard_kpis"]');
    const primary = document.querySelector('[data-sarthi-id="home.new_bill"]');
    const pRect = primary ? primary.getBoundingClientRect() : null;
    let covered = true;
    let coverTag = 'missing';
    if (pRect && primary) {
      const cx = pRect.left + pRect.width / 2;
      const cy = pRect.top + pRect.height / 2;
      const hit = document.elementFromPoint(cx, cy);
      covered = !(hit && (primary === hit || primary.contains(hit)));
      coverTag = hit ? hit.tagName : 'null';
    }
    const visibleButtons = root ? [...root.querySelectorAll('button')].filter((b) => b.getClientRects().length > 0) : [];
    const smallButtons = visibleButtons
      .map((b) => ({
        id: b.getAttribute('data-sarthi-id') || b.innerText.trim().slice(0, 24),
        h: Math.round(b.getBoundingClientRect().height),
        w: Math.round(b.getBoundingClientRect().width),
      }))
      .filter((b) => b.h < 44);
    const positiveTabIndex = root ? root.querySelectorAll('[tabindex]:not([tabindex="-1"]):not([tabindex="0"])').length : 0;
    const clippedLabels = [];
    if (root) {
      for (const el of root.querySelectorAll('h1, h2, p, span, dt, dd, li > span, button')) {
        const r = el.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) continue;
        const style = getComputedStyle(el);
        if (style.overflowX === 'auto' || style.overflowX === 'scroll') continue;
        if (el.scrollWidth > el.clientWidth + 2 && el.clientWidth > 0) {
          clippedLabels.push(el.textContent?.trim().slice(0, 28) || el.tagName);
        }
      }
    }
    const salesText = document.querySelector('[data-testid="home-sales"]')?.textContent?.trim() || '';
    return {
      innerWidth: window.innerWidth,
      innerHeight: window.innerHeight,
      scrollWidth: document.documentElement.scrollWidth,
      overflow: document.documentElement.scrollWidth - window.innerWidth,
      lang: document.documentElement.lang,
      dark: document.documentElement.classList.contains('dark'),
      simplePressed: document.querySelector('[data-sarthi-id="home.mode.simple"]')?.getAttribute('aria-pressed'),
      proPressed: document.querySelector('[data-sarthi-id="home.mode.pro"]')?.getAttribute('aria-pressed'),
      primaryVisible: Boolean(pRect && pRect.top >= 0 && pRect.bottom <= window.innerHeight && pRect.left >= 0 && pRect.right <= window.innerWidth),
      primaryRect: pRect ? { x: Math.round(pRect.left), y: Math.round(pRect.top), w: Math.round(pRect.width), h: Math.round(pRect.height) } : null,
      primaryCovered: covered,
      coverTag,
      smallButtons,
      clippedLabels,
      positiveTabIndex,
      salesText,
      salesMatches: expected ? salesText === expected : true,
      hasBadText: /\b(NaN|Infinity|undefined)\b/.test(root?.textContent || ''),
    };
  }, expectedAmount);
};

const runFlows = async () => {
  // 1. New shop (no products, no bills)
  await openHome();
  await page.locator('[data-testid="first-steps"]').waitFor();
  check('first open defaults to Simple mode', (await at('home.mode.simple').getAttribute('aria-pressed')) === 'true');
  check('first open Pro is inactive', (await at('home.mode.pro').getAttribute('aria-pressed')) === 'false');
  check('new shop shows first steps and no sales total', (await page.locator('[data-testid="home-sales"]').count()) === 0);
  check('new shop shows owner add-products step', (await at('home.first.maal').count()) === 1);
  check('HisaabScreen bundle not loaded on Home', !scripts.some((s) => s.startsWith('HisaabScreen')), scripts);

  await at('home.mode.pro').click();
  check('Pro mode on empty shop keeps first steps', (await page.locator('[data-testid="first-steps"]').count()) === 1 && (await page.locator('[data-testid="home-sales"]').count()) === 0);
  await at('home.mode.simple').click();

  // Check home.speak is keyboard reachable without starting mic
  await at('home.speak').focus();
  check('home.speak is keyboard focusable', (await page.evaluate(() => document.activeElement?.getAttribute('data-sarthi-id'))) === 'home.speak');

  // 2. Products exist, no bills yet
  await call('POST', '/api/products', {
    product_name: 'Aata 10kg',
    unit_price: 400,
    cost_price: 350,
    opening_stock: 20,
    category: 'Grocery',
  });
  await call('POST', '/api/products', {
    product_name: 'Sabun',
    unit_price: 40,
    opening_stock: 3,
    reorder_level: 5,
  });
  await openHome();
  await page.locator('[data-testid="first-steps"]').waitFor();
  check('products-no-bills hides add-products step', (await at('home.first.maal').count()) === 0);
  check('products-no-bills shows first bill step', (await at('home.first.bill').count()) === 1);

  // 3. Seed established shop bills
  await bill('Aata 10kg', 3, 400);
  await bill('Sabun', 1, 40, { payment_mode: 'upi' });
  await bill('Aata 10kg', 1, 400, { payment_mode: 'udhaar', customer_name: 'Ramesh' });
  const baseSummary = await call('GET', '/api/home');
  check('seeded API summary totals ₹1,640 across 3 bills', baseSummary.sales === 1640 && baseSummary.bills === 3, baseSummary);

  await openHome();
  await page.locator('[data-testid="home-sales"]').waitFor();
  check('Simple sales matches API ₹1,640', (await page.locator('[data-testid="home-sales"]').innerText()).trim() === '₹1,640');
  check('Simple has no average-bill strip', (await page.locator('[data-testid="home-avg-bill"]').count()) === 0);

  // Keyboard toggle to Pro + reload persistence
  await at('home.mode.pro').focus();
  await page.keyboard.press('Enter');
  check('Pro toggle via Enter sets aria-pressed', (await at('home.mode.pro').getAttribute('aria-pressed')) === 'true');
  const stored = await page.evaluate(() => localStorage.getItem('dukaan_home_view_v1'));
  check('localStorage stores only mode string "pro"', stored === 'pro', stored);
  await page.waitForLoadState('networkidle');

  await openHome();
  check('Pro mode persists after reload', (await at('home.mode.pro').getAttribute('aria-pressed')) === 'true');
  check('Pro avg bill is ₹546.67', (await page.locator('[data-testid="home-avg-bill"]').innerText()).trim() === '₹546.67', await page.locator('[data-testid="home-avg-bill"]').innerText());
  check('Pro week list has 7 rows', (await page.locator('[data-testid="home-week-list"] li').count()) === 7);
  check('Pro week list labels today incomplete', (await page.locator('[data-testid="home-week-list"]').innerText()).includes('abhi tak'));

  // Toggle repeatedly: verify zero extra /api/home fetches or write requests
  let homeGetDuringToggle = 0;
  let writeDuringToggle = 0;
  const countListener = (req) => {
    try {
      const p = new URL(req.url()).pathname;
      if (p === '/api/home' && req.method() === 'GET') homeGetDuringToggle += 1;
      if (p.startsWith('/api/') && req.method() !== 'GET') writeDuringToggle += 1;
    } catch {
      // ignore non-http
    }
  };
  page.on('request', countListener);
  for (const target of ['home.mode.simple', 'home.mode.pro', 'home.mode.simple', 'home.mode.pro', 'home.mode.simple']) {
    await at(target).click();
  }
  await page.waitForTimeout(150);
  page.off('request', countListener);
  check('mode toggling makes 0 /api/home requests and 0 writes', homeGetDuringToggle === 0 && writeDuringToggle === 0, { homeGetDuringToggle, writeDuringToggle });

  // 4. Exact fixture calculation tests (override /api/home only, derive from valid baseSummary)
  await at('home.mode.pro').click();
  await page.waitForLoadState('networkidle');
  const fixtureCases = [
    {
      name: '1250.50 / 2 vs 1000 -> ₹625.25, up ₹250.50',
      patch: { sales: 1250.5, bills: 2, last_week_sales: 1000 },
      avg: '₹625.25',
      checkComp: (t) => t.includes('▲') && t.includes('₹250.50') && !t.includes('%'),
    },
    {
      name: '100 / 3 vs 125 -> ₹33.33, down ₹25',
      patch: { sales: 100, bills: 3, last_week_sales: 125 },
      avg: '₹33.33',
      checkComp: (t) => t.includes('▼') && t.includes('₹25') && !t.includes('%'),
    },
    {
      name: '0 / 0 vs 0 -> —, no change, no % (keeps established view)',
      patch: { sales: 0, bills: 0, last_week_sales: 0 },
      avg: '—',
      checkComp: (t) => t.includes('itni hi bikri') && !t.includes('%') && !t.includes('▲') && !t.includes('▼'),
    },
    {
      name: '50 / 1 vs 0 -> ₹50, up ₹50, no %',
      patch: { sales: 50, bills: 1, last_week_sales: 0 },
      avg: '₹50',
      checkComp: (t) => t.includes('▲') && t.includes('₹50') && !t.includes('%'),
    },
    {
      name: '50 / 1 vs null -> ₹50, no comparison available',
      patch: { sales: 50, bills: 1, last_week_sales: null },
      avg: '₹50',
      checkComp: (t) => t.includes('milan uplabdh nahi'),
    },
    {
      name: '0.01 / 2 vs 0.01 -> ₹0.01, no change (round half paise up)',
      patch: { sales: 0.01, bills: 2, last_week_sales: 0.01 },
      avg: '₹0.01',
      checkComp: (t) => t.includes('itni hi bikri') && !t.includes('%'),
    },
  ];

  for (const fc of fixtureCases) {
    const payload = { success: true, ...baseSummary, ...fc.patch };
    await page.route('**/api/home', (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(payload) }));
    await openHome();
    const gotAvg = (await page.locator('[data-testid="home-avg-bill"]').innerText()).trim();
    const gotComp = (await page.locator('[data-testid="home-comparison"]').innerText()).trim();
    const firstStepsCount = await page.locator('[data-testid="first-steps"]').count();
    check(`fixture ${fc.name}`, gotAvg === fc.avg && fc.checkComp(gotComp) && firstStepsCount === 0, { gotAvg, gotComp, firstStepsCount });
    await page.unroute('**/api/home');
  }

  // Zero-day 7-day series + negative day + long amount ₹12,34,567.89
  const zeroSeries = baseSummary.last_7_days.map((d) => ({ ...d, total: 0 }));
  await page.route('**/api/home', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ success: true, ...baseSummary, sales: 0, bills: 0, last_week_sales: 0, last_7_days: zeroSeries }),
    })
  );
  await openHome();
  const zeroCheck = await page.evaluate(() => {
    const bars = [...document.querySelectorAll('[data-testid="home-week"] ol > li > div > div')];
    return {
      barCount: bars.length,
      allZero: bars.every((b) => b.style.height === '0%'),
      bad: /\b(NaN|Infinity|undefined)\b/.test(document.body.innerText),
      firstSteps: document.querySelectorAll('[data-testid="first-steps"]').length,
    };
  });
  check('7-day zero series keeps established view and 0% bars', zeroCheck.barCount === 7 && zeroCheck.allZero && !zeroCheck.bad && zeroCheck.firstSteps === 0, zeroCheck);
  await page.unroute('**/api/home');

  const stressSeries = baseSummary.last_7_days.map((d, i) => ({
    ...d,
    total: i === 6 ? 1234567.89 : i === 5 ? -250.5 : 150000,
  }));
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.route('**/api/home', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        success: true,
        ...baseSummary,
        sales: 1234567.89,
        bills: 10,
        last_week_sales: 100000,
        last_7_days: stressSeries,
      }),
    })
  );
  await openHome();
  const stress = await measureLayout('₹12,34,567.89');
  const stressExtras = await page.evaluate(() => {
    const bars = [...document.querySelectorAll('[data-testid="home-week"] ol > li > div > div')];
    const heights = bars.map((b) => parseFloat(b.style.height || '0'));
    const listText = document.querySelector('[data-testid="home-week-list"]')?.textContent || '';
    return {
      noNegHeight: heights.every((h) => Number.isFinite(h) && h >= 0 && h <= 100),
      hasSignedNeg: listText.includes('-₹250.50'),
      hasLargeExact: listText.includes('₹12,34,567.89'),
    };
  });
  check('long amount ₹12,34,567.89 + negative day fits 1024x768', stress.overflow <= 0 && stress.salesMatches && stressExtras.noNegHeight && stressExtras.hasSignedNeg && stressExtras.hasLargeExact && stress.clippedLabels.length === 0, { stress, stressExtras });
  await page.unroute('**/api/home');
  await page.setViewportSize({ width: 1280, height: 720 });

  // 5. Failure paths
  // 5a. Delayed Home response shows no fabricated total
  let releaseHome;
  const delayGate = new Promise((resolve) => {
    releaseHome = resolve;
  });
  await page.route('**/api/home', async (route) => {
    const resp = await route.fetch();
    await delayGate;
    await route.fulfill({ response: resp });
  });
  await drainReads();
  const navPromise = page.goto(url.href, { waitUntil: 'domcontentloaded' });
  await page.locator('[data-testid="home-sales"]').waitFor();
  const duringDelay = (await page.locator('[data-testid="home-sales"]').innerText()).trim();
  const hasAvgWhileLoading = (await page.locator('[data-testid="home-avg-bill"]').count()) > 0;
  releaseHome();
  await navPromise;
  await page.waitForFunction(() => document.querySelector('[data-testid="home-sales"]')?.textContent?.trim() === '₹1,640');
  await page.waitForLoadState('networkidle');
  check('delayed Home shows dash (no fabricated total) then real value', duringDelay === '—' && !hasAvgWhileLoading, { duringDelay, hasAvgWhileLoading });
  await page.unroute('**/api/home');

  // 5b. Failed jobs only
  allowErrors = true;
  await page.route(/\/api\/home\/jobs/, (route) => route.abort());
  await openHome();
  await page.locator('[data-testid="jobs-missing"]').waitFor();
  check('failed jobs keeps sales, shortcuts and Hisaab link working', (await page.locator('[data-testid="home-sales"]').innerText()).trim() === '₹1,640' && (await at('home.new_bill').isVisible()) && (await at('home.open_hisaab').isVisible()));
  await page.unroute(/\/api\/home\/jobs/);

  // 5c. Summary fails once, retry succeeds
  let failOnce = true;
  await page.route('**/api/home', async (route) => {
    if (failOnce) {
      failOnce = false;
      await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'Temporary error' }) });
    } else {
      await route.continue();
    }
  });
  await openHome();
  const retryBtn = page.getByRole('button', { name: 'Dobara koshish' });
  await retryBtn.waitFor();
  await retryBtn.click();
  await page.waitForFunction(() => document.querySelector('[data-testid="home-sales"]')?.textContent?.trim() === '₹1,640' && !document.querySelector('[role="alert"]'));
  await page.waitForTimeout(150);
  await page.waitForLoadState('networkidle');
  check('summary failure retry succeeds and clears error', true);
  await page.unroute('**/api/home');
  allowErrors = false;

  // 5d. Corrupt saved mode -> defaults to Simple
  await page.evaluate(() => localStorage.setItem('dukaan_home_view_v1', 'owner_override_hack'));
  await openHome();
  check('corrupt saved mode defaults to Simple', (await at('home.mode.simple').getAttribute('aria-pressed')) === 'true');

  // 5e. Blocked storage for mode key only
  await page.addInitScript(() => {
    const origGet = Storage.prototype.getItem;
    const origSet = Storage.prototype.setItem;
    window.__night1OrigStorage = { origGet, origSet };
    Storage.prototype.getItem = function (k) {
      if (k === 'dukaan_home_view_v1') throw new Error('blocked');
      return origGet.call(this, k);
    };
    Storage.prototype.setItem = function (k, v) {
      if (k === 'dukaan_home_view_v1') throw new Error('blocked');
      return origSet.call(this, k, v);
    };
  });
  await openHome();
  await at('home.mode.pro').click();
  const blockedPro = (await at('home.mode.pro').getAttribute('aria-pressed')) === 'true';
  await at('home.mode.simple').click();
  const blockedSimple = (await at('home.mode.simple').getAttribute('aria-pressed')) === 'true';
  await page.evaluate(() => {
    if (window.__night1OrigStorage) {
      Storage.prototype.getItem = window.__night1OrigStorage.origGet;
      Storage.prototype.setItem = window.__night1OrigStorage.origSet;
      delete window.__night1OrigStorage;
    }
  });
  check('blocked storage for mode key remains usable', blockedPro && blockedSimple, { blockedPro, blockedSimple });

  // 6. Role transition while Pro is selected: owner -> staff via real UI
  const freshContext = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  const rolePage = await freshContext.newPage();
  rolePage.setDefaultTimeout(8000);
  await rolePage.goto(url.href, { waitUntil: 'networkidle' });
  await rolePage.locator('[data-sarthi-id="home.mode.pro"]').click();
  await rolePage.locator('[data-sarthi-id="nav.more"]').click();
  await rolePage.locator('[data-sarthi-id="role.staff"]').click();
  await rolePage.locator('[data-sarthi-id="pin.value"]').fill('4071');
  await rolePage.locator('[data-sarthi-id="pin.again"]').fill('4071');
  await rolePage.locator('[data-sarthi-id="pin.save"]').click();
  await rolePage.locator('[data-sarthi-id="pin.noted"]').click();
  await rolePage.locator('[data-testid="role-badge"]:has-text("Staff")').waitFor();
  const staffState = await rolePage.evaluate(() => ({
    proPressed: document.querySelector('[data-sarthi-id="home.mode.pro"]')?.getAttribute('aria-pressed'),
    hasStockIn: document.querySelectorAll('[data-sarthi-id="home.stock_in"]').length,
    hasStock: document.querySelectorAll('[data-sarthi-id="home.stock"]').length,
    mainText: document.querySelector('main')?.innerText || '',
  }));
  check(
    'staff in Pro mode sees only staff actions and no owner data',
    staffState.proPressed === 'true' &&
      staffState.hasStockIn === 0 &&
      staffState.hasStock === 1 &&
      !/munafa|profit|kharid|cost_price|4071/i.test(staffState.mainText),
    { proPressed: staffState.proPressed, hasStockIn: staffState.hasStockIn, hasStock: staffState.hasStock }
  );
  await freshContext.close();
};

const runLayoutMatrix = async () => {
  await seedShop();
  await openHome();
  await page.locator('[data-testid="home-sales"]').waitFor();

  const modes = ['simple', 'pro'];
  const langs = ['hinglish', 'hi'];
  const themes = ['light', 'dark'];
  const viewports = [
    [1024, 768],
    [1280, 720],
  ];

  const ensureLangAndTheme = async (lang, theme) => {
    const curLang = await page.evaluate(() => document.documentElement.lang);
    const curDark = await page.evaluate(() => document.documentElement.classList.contains('dark'));
    const needLang = (lang === 'hi' ? 'hi' : 'hi-Latn') !== curLang;
    const needDark = (theme === 'dark') !== curDark;
    if (!needLang && !needDark) return;
    await at('nav.more').click();
    if (needLang) {
      await at(lang === 'hi' ? 'lang.hi' : 'lang.hinglish').click();
      await page.waitForFunction((exp) => document.documentElement.lang === exp, lang === 'hi' ? 'hi' : 'hi-Latn');
    }
    if (needDark) {
      await at('theme.dark').click();
      await page.waitForFunction((exp) => document.documentElement.classList.contains('dark') === exp, theme === 'dark');
    }
    await page.keyboard.press('Escape');
    await page.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
  };

  let visited = 0;
  const seenKeys = new Set();

  for (const mode of modes) {
    await at(mode === 'pro' ? 'home.mode.pro' : 'home.mode.simple').click();
    await page.waitForFunction(
      ([id, val]) => document.querySelector(`[data-sarthi-id="${id}"]`)?.getAttribute('aria-pressed') === val,
      [mode === 'pro' ? 'home.mode.pro' : 'home.mode.simple', 'true']
    );
    for (const lang of langs) {
      for (const theme of themes) {
        await ensureLangAndTheme(lang, theme);
        for (const [w, h] of viewports) {
          await page.setViewportSize({ width: w, height: h });
          await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
          const key = `${mode}|${lang}|${theme}|${w}x${h}`;
          seenKeys.add(key);
          visited += 1;
          const m = await measureLayout('₹1,640');
          const ok =
            m.overflow <= 0 &&
            m.primaryVisible &&
            !m.primaryCovered &&
            m.smallButtons.length === 0 &&
            m.clippedLabels.length === 0 &&
            m.positiveTabIndex === 0 &&
            m.salesMatches &&
            !m.hasBadText;
          console.log(
            `MATRIX ${key} overflow=${m.overflow} primary=${m.primaryRect?.x},${m.primaryRect?.y},${m.primaryRect?.w}x${m.primaryRect?.h} vis=${m.primaryVisible} cov=${m.primaryCovered} small=${m.smallButtons.length} clip=${m.clippedLabels.length} ok=${ok}`
          );
          if (!ok) {
            check(`matrix ${key}`, false, m);
          } else {
            passed += 1;
          }

          // Save the 4 approved screenshots
          if (mode === 'simple' && lang === 'hinglish' && theme === 'light' && w === 1024) {
            await page.screenshot({ path: `${dir}/home_simple_1024_hinglish_light.png`, fullPage: true });
          } else if (mode === 'pro' && lang === 'hi' && theme === 'dark' && w === 1024) {
            await page.screenshot({ path: `${dir}/home_pro_1024_hi_dark.png`, fullPage: true });
          } else if (mode === 'simple' && lang === 'hinglish' && theme === 'light' && w === 1280) {
            await page.screenshot({ path: `${dir}/home_simple_1280_hinglish_light.png`, fullPage: true });
          } else if (mode === 'pro' && lang === 'hi' && theme === 'dark' && w === 1280) {
            await page.screenshot({ path: `${dir}/home_pro_1280_hi_dark.png`, fullPage: true });
          }
        }
      }
    }
  }
  check('matrix visited all 16 unique combinations', visited === 16 && seenKeys.size === 16, { visited, unique: seenKeys.size });

  // Keyboard focus visibility check (no positive tabindex, focus reaches mode buttons and primary CTA)
  await at('home.mode.simple').focus();
  await page.keyboard.press('Tab');
  const nextFocused = await page.evaluate(() => document.activeElement?.getAttribute('data-sarthi-id'));
  check('Tab moves from Simple to Pro mode button', nextFocused === 'home.mode.pro', nextFocused);

  // One populated Hindi case at Large Text (1024x768, pro, hi, light)
  await at('home.mode.pro').click();
  await ensureLangAndTheme('hi', 'light');
  await page.setViewportSize({ width: 1024, height: 768 });
  await at('nav.more').click();
  await at('text.large').click();
  await page.waitForFunction(() => document.documentElement.style.fontSize === '115%');
  await page.keyboard.press('Escape');
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  const largeM = await measureLayout('₹1,640');
  console.log(
    `MATRIX large_text|pro|hi|light|1024x768 overflow=${largeM.overflow} primary=${largeM.primaryRect?.x},${largeM.primaryRect?.y},${largeM.primaryRect?.w}x${largeM.primaryRect?.h} vis=${largeM.primaryVisible} cov=${largeM.primaryCovered} small=${largeM.smallButtons.length} clip=${largeM.clippedLabels.length}`
  );
  check(
    'large text Hindi Pro 1024x768 fits cleanly',
    largeM.overflow <= 0 && largeM.primaryVisible && !largeM.primaryCovered && largeM.smallButtons.length === 0 && largeM.clippedLabels.length === 0 && largeM.salesMatches,
    largeM
  );
};

try {
  if (group === 'flows') {
    await runFlows();
  } else if (group === 'layout') {
    await runLayoutMatrix();
  } else {
    await runFlows();
    // Note: if run together, layout expects clean DB, so prefer NIGHT1_GROUP=flows and NIGHT1_GROUP=layout
  }
  check('no unexpected console errors', consoleErrors.length === 0, consoleErrors);
  check('no unexpected page errors', pageErrors.length === 0, pageErrors);
  check('no unexpected failed requests', failedRequests.length === 0, failedRequests);
  console.log(`SUMMARY group=${group} passed=${passed} failed=${failed}`);
} catch (e) {
  check('run finished without exception', false, String(e).slice(0, 300));
} finally {
  await browser.close();
}
