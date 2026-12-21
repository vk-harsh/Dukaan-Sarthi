/**
 * Night 6 Local Provider & Windows Reliability E2E:
 *  - Settings 3-way AI engine card at 1024x768 & 1366x768 in EN, HI, Hinglish, light, dark, large text
 *  - Zero auto-polling to /api/ollama/status?probe=1 on mount
 *  - Explicit "Check local Ollama" button & graceful stopped-Ollama message
 *  - Switching Local <-> Local Ollama <-> Strict offline ON/OFF
 *  - Repeated simulated mic start/stop/discard/close cycles (no stuck state or page errors)
 */

import fs from 'node:fs';
import { chromium } from '@playwright/test';

const url = new URL(process.env.E2E_UI_URL);
const dir = process.env.E2E_SCREENSHOT_DIR || '../docs/night6/screens';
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
  await p.waitForTimeout(150);
};

const setDark = async (p, want) => {
  const cur = await p.evaluate(() => document.documentElement.classList.contains('dark'));
  if (cur !== want) {
    await at(p, 'nav.more').click();
    await at(p, 'theme.dark').click();
    await p.waitForFunction((d) => document.documentElement.classList.contains('dark') === d, want);
    await p.keyboard.press('Escape');
    await p.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
    await p.waitForTimeout(100);
  }
};

const setLarge = async (p, want) => {
  const cur = await p.evaluate(() => document.documentElement.style.fontSize === '115%');
  if (cur !== want) {
    await at(p, 'nav.more').click();
    await at(p, want ? 'text.large' : 'text.normal').click();
    await p.waitForFunction((lg) => (document.documentElement.style.fontSize === '115%') === lg, want);
    await p.keyboard.press('Escape');
    await p.locator('[data-testid="more-menu"]').waitFor({ state: 'hidden' });
    await p.waitForTimeout(100);
  }
};

const browser = await chromium.launch({ headless: true });

try {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 } });
  const page = await ctx.newPage();
  const pageErrors = [];
  let ollamaProbeHits = 0;
  page.on('pageerror', (e) => pageErrors.push(e.message));
  page.on('request', (req) => {
    if (req.url().includes('/api/ollama/status?probe=1')) ollamaProbeHits += 1;
  });

  // Controllable fake MediaStream for repeated mic start/stop/discard/close cycles
  await page.addInitScript(() => {
    window.MediaRecorder = class FakeRecorder {
      constructor() {
        this.state = 'inactive';
        this.ondataavailable = null;
        this.onstop = null;
      }
      start() { this.state = 'recording'; }
      stop() {
        this.state = 'inactive';
        if (this.onstop) this.onstop();
      }
    };
    window.MediaRecorder.isTypeSupported = () => true;
    navigator.mediaDevices.getUserMedia = async () => {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const dest = ctx.createMediaStreamDestination();
      osc.connect(dest);
      osc.start();
      const origTracks = dest.stream.getTracks.bind(dest.stream);
      const wrapped = origTracks().map((t) => ({
        kind: t.kind,
        readyState: 'live',
        stop: () => {
          try { t.stop(); } catch { /* noop */ }
          try { osc.stop(); } catch { /* noop */ }
          try { void ctx.close(); } catch { /* noop */ }
        },
      }));
      return { getTracks: () => wrapped, getAudioTracks: () => wrapped };
    };
  });

  await page.goto(url.href, { waitUntil: 'networkidle' });
  await at(page, 'section.dashboard_kpis').waitFor();
  await setLang(page, 'en');

  // Open Settings (inside More menu)
  await at(page, 'nav.more').click();
  await at(page, 'nav.settings').click();
  await page.getByTestId('ai-provider-settings-card').waitFor({ timeout: 8000 });
  await page.waitForTimeout(300);

  // 1. Zero auto-polling on Settings load
  check('Zero auto-polling to Ollama discovery on mount', ollamaProbeHits === 0, ollamaProbeHits);

  // 2. Layout across 1366x768 & 1024x768, EN/HI/Hinglish, light/dark, large text
  const matrix = [
    { w: 1366, h: 768, lang: 'en', dark: false, large: false, shot: 'n6_settings_en_light_1366.png' },
    { w: 1024, h: 768, lang: 'en', dark: false, large: false, shot: 'n6_settings_en_light_1024.png' },
    { w: 1024, h: 768, lang: 'hi', dark: true, large: true, shot: 'n6_settings_hi_dark_large_1024.png' },
    { w: 1366, h: 768, lang: 'hinglish', dark: true, large: false, shot: 'n6_settings_hinglish_dark_1366.png' },
  ];
  for (const m of matrix) {
    await page.setViewportSize({ width: m.w, height: m.h });
    await setLang(page, m.lang);
    await setDark(page, m.dark);
    await setLarge(page, m.large);
    await page.getByTestId('ai-provider-settings-card').scrollIntoViewIfNeeded();
    await page.waitForTimeout(150);
    const fit = await page.evaluate(() => {
      const card = document.querySelector('[data-testid="ai-provider-settings-card"]').getBoundingClientRect();
      const btns = Array.from(document.querySelectorAll('[data-testid="ai-provider-settings-card"] button')).map((b) => {
        const r = b.getBoundingClientRect();
        return { text: b.textContent?.trim(), w: r.width, h: r.height, right: r.right };
      });
      return {
        noHorizOverflow: document.documentElement.scrollWidth <= window.innerWidth + 1,
        cardInView: card.left >= 0 && card.right <= window.innerWidth + 1,
        minBtnHeight: Math.min(...btns.map((b) => b.h)),
        btnsInside: btns.every((b) => b.right <= card.right + 4),
      };
    });
    check(
      `Settings AI card layout ${m.lang} ${m.dark ? 'dark' : 'light'} ${m.large ? 'large' : 'norm'} ${m.w}x${m.h}`,
      fit.noHorizOverflow && fit.cardInView && fit.minBtnHeight >= 40 && fit.btnsInside,
      fit,
    );
    // Capture card-only screenshot so no machine ID or LAN IP from sibling Settings panels enters docs
    await page.getByTestId('ai-provider-settings-card').screenshot({ path: `${dir}/${m.shot}` });
  }

  // Restore EN / light / normal for interactive tests
  await page.setViewportSize({ width: 1366, height: 768 });
  await setLang(page, 'en');
  await setDark(page, false);
  await setLarge(page, false);

  // 3. Explicit Check local Ollama button hits probe=1 exactly once and handles stopped daemon
  await page.getByTestId('ollama-check-btn').click();
  await page.getByTestId('ollama-status-text').waitFor({ timeout: 5000 });
  const stTxt = await page.getByTestId('ollama-status-text').innerText();
  check('Explicit Ollama check runs once and handles stopped daemon', ollamaProbeHits === 1 && /not running|nahi mila|नहीं मिला/i.test(stTxt), { ollamaProbeHits, stTxt });

  // 4. Select Local Ollama, verify badge updates, then toggle Strict offline ON -> disables Ollama & Gemini
  await page.getByTestId('ai-choice-ollama').click();
  await page.waitForFunction(() => document.querySelector('[data-testid="ai-provider-active-badge"]')?.textContent?.includes('Ollama'));
  check('Owner can opt into Local Ollama', true);

  await page.getByTestId('strict-offline-toggle').click();
  await page.waitForFunction(() => document.querySelector('[data-testid="ai-choice-ollama"]')?.disabled === true);
  const disGemini = await page.getByTestId('ai-choice-gemini').isDisabled();
  const disCheck = await page.getByTestId('ollama-check-btn').isDisabled();
  check('Strict offline disables Ollama, Gemini, and discovery check', disGemini && disCheck, { disGemini, disCheck });

  // Toggle Strict offline back OFF and confirm default remains Local (no surprise auto-enable)
  await page.getByTestId('strict-offline-toggle').click();
  await page.waitForFunction(() => document.querySelector('[data-testid="ai-choice-ollama"]')?.disabled === false);
  const badgeAfter = await page.getByTestId('ai-provider-active-badge').innerText();
  check('Disabling Strict offline keeps built-in Local selected', /this computer|isi computer|इसी कंप्यूटर/i.test(badgeAfter), badgeAfter);

  // 5. Repeated simulated mic start/stop/discard/close cycles in Sarthi panel
  await at(page, 'assistant.open').click();
  await page.getByTestId('assistant-panel').waitFor({ timeout: 5000 });
  const micBtn = at(page, 'assistant.mic');
  for (let i = 0; i < 3; i++) {
    await micBtn.click();
    await page.waitForTimeout(120);
    const stopBtn = page.getByTestId('assistant-stop-btn');
    if (await stopBtn.count()) await stopBtn.click();
    await page.waitForTimeout(80);
  }
  await at(page, 'assistant.close').click();
  check('Repeated mic start/stop/discard/close produces 0 page errors', pageErrors.length === 0, pageErrors);

  console.log(`\nLocal Provider E2E: ${passed}/${passed + failed} passed`);
} finally {
  await browser.close();
}
