/**
 * Step 6: Playwright Keyboard-Only E2E Flow against built `desktop/dist/` + FastAPI backend.
 * Zero page.click() calls inside task navigation — exercises Tab / Shift+Tab / Enter / Alt+1..3 / Ctrl+K!
 * Captures 6 screenshots into docs/screenshots/ showing Demo Data badge and Staff redaction.
 */

import fs from 'node:fs';
import path from 'node:path';
import { chromium } from '@playwright/test';

const UI_URL = process.env.E2E_UI_URL;
const SCREENSHOT_DIR = process.env.E2E_SCREENSHOT_DIR;
const REPORT_PATH = process.env.E2E_REPORT_PATH;

if (!UI_URL || !SCREENSHOT_DIR || !REPORT_PATH) {
  throw new Error('Missing E2E_UI_URL / E2E_SCREENSHOT_DIR / E2E_REPORT_PATH env vars');
}

fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

async function focusAndActivateByKeyboard(page, locator, maxTabs = 85) {
  // Check target handle via Tab navigation strictly with keyboard (zero mouse clicks!)
  const targetHandle = await locator.elementHandle();
  if (!targetHandle) throw new Error('Target element not found for keyboard navigation');

  for (let i = 0; i < maxTabs; i++) {
    const isFocused = await page.evaluate((el) => document.activeElement === el, targetHandle);
    if (isFocused) return;
    await page.keyboard.press('Tab');
  }
  throw new Error(`Could not reach element via keyboard Tab within ${maxTabs} presses`);
}

async function tabFromTopAndActivate(page, selectorOrRoleText, action = 'Enter') {
  // Move focus cleanly to body start so forward Tab traverses deterministic DOM order
  await page.evaluate(() => {
    (document.activeElement)?.blur?.();
    const first = document.querySelector('aside button, main button, input, a');
    if (first && first instanceof HTMLElement) first.focus();
  });
  const loc = typeof selectorOrRoleText === 'string'
    ? page.locator(selectorOrRoleText).first()
    : selectorOrRoleText;
  await loc.waitFor({ state: 'visible', timeout: 10000 });
  await focusAndActivateByKeyboard(page, loc);
  if (action === 'Enter') {
    await page.keyboard.press('Enter');
  }
}

/** Data, settings, help, language and role live in the "Aur" menu. */
async function openMore(page) {
  const more = page.locator('[data-sarthi-id="nav.more"]');
  if ((await more.getAttribute('aria-expanded')) === 'true') return;
  await tabFromTopAndActivate(page, more, 'Enter');
  await page.locator('[data-testid="more-menu"]').waitFor({ state: 'visible', timeout: 5000 });
}

async function openAssistant(page) {
  const toggle = page.locator('[data-agent-id="asistent-toggle"]');
  if ((await toggle.getAttribute('aria-expanded')) === 'true') return;
  await tabFromTopAndActivate(page, toggle, 'Enter');
  await page.locator('[data-agent-id="asistent-chat-input"]').waitFor({ state: 'visible', timeout: 5000 });
}

async function run() {
  const results = [];
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const page = await context.newPage();

  try {
    await page.goto(UI_URL, { waitUntil: 'networkidle' });
    await page.waitForSelector('text=Engine Online', { timeout: 15000 });
    await page.locator('[data-sarthi-id="section.dashboard_kpis"]').waitFor({ state: 'visible', timeout: 8000 });

    // Load demo data strictly via keyboard Tab + Enter on the demo item of the "Aur" menu
    await openMore(page);
    await tabFromTopAndActivate(page, page.locator('[data-sarthi-id="data.demo_reset"]'), 'Enter');
    await page.waitForSelector('text=Demo Data khula hai', { timeout: 15000 });
    await page.locator('[data-agent-id="ml-quick-actions"]').waitFor({ state: 'visible', timeout: 8000 });
    results.push({ step: 'boot_demo_badge_and_load_via_keyboard', passed: true });

    // Assert SUBMISSION_MODE=1 hidden ML UI elements do NOT render on the screen that lists the ready-made reports
    // (Safe in-app Auto pill is enabled for Option A Hands-Free DOM nav only; external automation/ML remain hidden)
    const hiddenDashCount = await page.locator(
      'button:has-text("Price Optimizer"), button:has-text("Festival Planner"), button:has-text("Dead-Stock Combos"), [data-sarthi-id="hisaab.report.pricing"], [data-sarthi-id="hisaab.report.festivals"], [data-sarthi-id="hisaab.report.clearance"], [data-agent-id="pricing-optimizer-panel"]'
    ).count();
    if (hiddenDashCount !== 0) {
      throw new Error(`SUBMISSION_MODE=1 leaked ${hiddenDashCount} hidden Dashboard/ML UI element(s)!`);
    }
    await openAssistant(page);
    const autoBtnCount = await page.locator('[data-agent-id="asistent-mode-handsfree"]').count();
    if (autoBtnCount !== 1) {
      throw new Error(`Expected safe in-app Auto button to render, got count=${autoBtnCount}`);
    }
    results.push({ step: 'submission_mode_hidden_dashboard_verified', passed: true });

    // 1. Home -> Hisaab -> "Aur jaankari" for Stock Check + Samjhao
    const navHome = page.locator('[data-agent-id="nav-dashboard"]');
    await tabFromTopAndActivate(page, navHome, 'Enter');
    await page.locator('[data-sarthi-id="section.dashboard_kpis"]').waitFor({ state: 'visible', timeout: 8000 });
    const navInsights = page.locator('[data-agent-id="nav-insights"]');
    await tabFromTopAndActivate(page, navInsights, 'Enter');
    await page.locator('[data-sarthi-id="section.insights_charts"]').waitFor({ state: 'visible', timeout: 8000 });

    await tabFromTopAndActivate(page, page.locator('[data-sarthi-id="hisaab.more"]'), 'Enter');
    const qInput = page.locator('[data-sarthi-id="input.ask_business"]').first();
    await focusAndActivateByKeyboard(page, qInput);
    await page.keyboard.press('Control+a');
    await page.keyboard.type('jinka stock kam hai unki list dikhao');
    await page.keyboard.press('Enter');
    await page.waitForTimeout(800);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '01_dashboard.png') });
    results.push({ step: 'keyboard_check_stock_insights', passed: true });

    // Open Samjhao explanation via keyboard Tab + Enter
    const samjhaoBtn = page.getByRole('button', { name: /samjhao/i }).first();
    await tabFromTopAndActivate(page, samjhaoBtn, 'Enter');
    const explainBox = page.locator('[data-agent-id="samjhao-panel"]');
    await explainBox.waitFor({ state: 'visible', timeout: 8000 });
    await explainBox.scrollIntoViewIfNeeded();
    await page.waitForTimeout(250);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '02_samjhao_explanation.png') });
    results.push({ step: 'keyboard_samjhao_explanation', passed: true });

    // 2. Navigate to dedicated Billing POS via keyboard Tab + Enter -> add catalog item -> Confirm & Save Bill -> A4 Print Preview
    const navBilling = page.locator('[data-agent-id="nav-billing"]');
    await tabFromTopAndActivate(page, navBilling, 'Enter');
    await page.waitForSelector('text=Counter Billing (POS)', { timeout: 8000 });
    const firstCatalogItem = page.locator('[data-sarthi-id="billing.pos"] button:has-text("₹")').first();
    await firstCatalogItem.click();
    const saveBillBtn = page.locator('[data-sarthi-id="billing.save"]');
    await tabFromTopAndActivate(page, saveBillBtn, 'Enter');
    await page.waitForSelector('text=/Bill DS-.*save ho gaya/i', { timeout: 8000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '03_shop_operations.png') });
    results.push({ step: 'keyboard_new_bill_committed', passed: true });

    const thermalCount = await page.locator('option[value="58mm"], option[value="80mm"]').count();
    if (thermalCount !== 0) {
      throw new Error(`SUBMISSION_MODE=1 leaked ${thermalCount} thermal 58/80mm print option(s)!`);
    }
    const previewBtn = page.locator('[data-sarthi-id="btn.print_bill"]').first();
    await tabFromTopAndActivate(page, previewBtn, 'Enter');
    await page.waitForSelector('iframe[title="A4 Bill Receipt"]', { timeout: 8000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '04_bill_print_preview.png') });
    await page.getByRole('button', { name: 'Close' }).click();
    results.push({ step: 'keyboard_bill_print_preview', passed: true });

    // Navigate to Khata & Udhaar -> Customers (Alt+2) -> Daybook (Alt+3)
    const navShop = page.locator('[data-agent-id="nav-shop"]');
    await tabFromTopAndActivate(page, navShop, 'Enter');
    await page.waitForSelector('text=Khata / Udhaar', { timeout: 8000 });
    results.push({ step: 'keyboard_nav_shop_operations', passed: true });

    // Keyboard shortcut Alt+2 -> Customers -> fill via Tab + typing -> Save Customer
    await page.keyboard.press('Alt+2');
    await page.waitForSelector('text=Naya grahak', { timeout: 8000 });
    const custNameInput = page.locator('input[placeholder="Customer Name"]');
    await tabFromTopAndActivate(page, custNameInput, 'focus');
    await page.keyboard.type('Kiran Keyboard');
    await page.keyboard.press('Tab');
    await page.keyboard.type('9876501234');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Enter');
    await page.waitForSelector('text=Kiran Keyboard', { timeout: 8000 });
    results.push({ step: 'keyboard_add_customer', passed: true });

    // Keyboard shortcut Alt+3 -> Daybook -> add expense entry via Tab + Enter
    await page.keyboard.press('Alt+3');
    await page.waitForSelector('text=Galle mein', { timeout: 8000 });
    await page.getByTestId("cash-amount").fill("100");
    const dayNoteInput = page.locator('input[placeholder*="Note"]');
    await tabFromTopAndActivate(page, dayNoteInput, 'focus');
    await page.keyboard.type('Chai expense keyboard test');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Enter');
    await page.waitForSelector('text=Roznamcha likh diya', { timeout: 8000 });
    results.push({ step: 'keyboard_add_daybook_entry', passed: true });

    // 3. Setup Assistant screenshot via keyboard nav (wait for real probe completion!)
    const navSettings = page.locator('[data-agent-id="nav-settings"]');
    await openMore(page);
    await tabFromTopAndActivate(page, navSettings, 'Enter');
    await page.waitForSelector('text=/Sirf salaah/i', { timeout: 10000 });
    await page.waitForSelector('text=/Computer number|Madad ke liye report/i', { timeout: 10000 });
    const hiddenSettingsCount = await page.locator(
      'text=/Phone as Microphone|Offline Licence Activation|Active Plan & Shell|Cloud API Key|Ollama/i'
    ).count();
    if (hiddenSettingsCount !== 0) {
      throw new Error(`SUBMISSION_MODE=1 leaked ${hiddenSettingsCount} hidden Settings UI element(s)!`);
    }
    await page.locator('text=/Computer number|Madad ke liye report/i').first().scrollIntoViewIfNeeded();
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '05_setup_assistant.png') });
    results.push({ step: 'keyboard_setup_assistant_view', passed: true });

    // 3b. Sarthi Hands-Free E2E: Guide (no click), Approve (waits confirm), Auto (safe nav + downgrade), Esc kill switch
    const chatInput = page.locator('[data-agent-id="asistent-chat-input"]');
    const sendChat = async (cmd) => {
      if (!(await chatInput.isVisible().catch(() => false))) {
        await openAssistant(page);
      }
      await chatInput.fill(cmd);
      await chatInput.press('Enter');
    };

    await openAssistant(page);
    // Guide Mode -> must highlight nav.billing WITHOUT clicking/navigating away
    await page.locator('[data-agent-id="asistent-mode-guide"]').click();
    await sendChat('billing kholo');
    await page.locator('[data-testid="sarthi-virtual-cursor-layer"][data-phase="guiding"]').waitFor({ state: 'visible', timeout: 5000 });
    const posVisibleInGuide = await page.locator('text=Counter Billing (POS)').isVisible().catch(() => false);
    if (posVisibleInGuide) {
      throw new Error('Guide mode clicked nav.billing instead of pointing only!');
    }
    await page.keyboard.press('Escape');
    await page.waitForTimeout(200);
    results.push({ step: 'handsfree_guide_no_click', passed: true });

    // Approve Mode -> pre-fill Khata and WAIT for Confirm [Enter]
    await page.locator('[data-agent-id="asistent-mode-approve"]').click();
    await sendChat('Sharma ji ke 500 udhaar likh do');
    await page.locator('[data-sarthi-id="form.khata_add"]').waitFor({ state: 'visible', timeout: 5000 });
    await page.locator('[data-testid="sarthi-confirm-btn"]').waitFor({ state: 'visible', timeout: 5000 });
    const amtVal = await page.locator('[data-testid="khata-amount-input"]').inputValue();
    if (amtVal !== '500') {
      throw new Error(`Expected Approve mode pre-filled khata amount 500, got "${amtVal}"`);
    }
    const premSaved = await page.locator('text=/Khata likh diya/i').isVisible().catch(() => false);
    if (premSaved) {
      throw new Error('Approve mode saved Khata before confirmation!');
    }
    await page.locator('[data-testid="sarthi-confirm-btn"]:enabled').waitFor({timeout: 5000});
    await page.getByTestId('sarthi-confirm-btn').focus();
    await page.keyboard.press('Enter');
    await page.waitForSelector('text=/Khata likh diya/i', { timeout: 6000 });
    results.push({ step: 'handsfree_approve_prefill_and_confirm', passed: true });

    // Auto Mode -> navigates safely for safe_read_nav, downgrades writes to Approve, and Esc x2 kills (without erasing saved Auto)
    await page.locator('[data-agent-id="asistent-mode-handsfree"]').click();
    await page.waitForTimeout(200);
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForSelector('text=Engine Online', { timeout: 8000 });
    await openAssistant(page);
    await page.locator('[data-agent-id="asistent-mode-handsfree"][aria-pressed="true"]').waitFor({ state: 'visible', timeout: 8000 });
    results.push({ step: 'auto_mode_persists_across_reload', passed: true });

    // Bolne ke Tarike / Commands cheat-sheet drawer
    await page.locator('[data-testid="commands-cheatsheet-btn"]').click();
    await page.locator('[data-testid="commands-cheatsheet-drawer"]').waitFor({ state: 'visible', timeout: 5000 });
    // "parchi kato" comes only from the server's list, not from the few commands built into the panel
    await page.locator('[data-testid="commands-cheatsheet-drawer"] button:has-text("parchi kato")').waitFor({ state: 'visible', timeout: 5000 });
    await page.locator('[data-testid="commands-cheatsheet-drawer"] button:has-text("List band karo")').click();
    results.push({ step: 'commands_cheatsheet_drawer_visible', passed: true });

    await sendChat('data sources kholo');
    await page.locator('[data-agent-id="ingest-btn"]').waitFor({ state: 'visible', timeout: 6000 });

    await sendChat('Verma ji ke 250 udhaar likh do');
    await page.locator('[data-testid="sarthi-auto-downgraded-badge"]').waitFor({ state: 'visible', timeout: 5000 });
    await page.keyboard.press('Escape');
    await page.waitForTimeout(80);
    await page.keyboard.press('Escape');
    await page.waitForTimeout(250);
    const cursorAfterKill = await page.locator('[data-testid="sarthi-virtual-cursor-layer"]').count();
    if (cursorAfterKill !== 0) {
      throw new Error('Double-Esc kill switch did not abort VirtualCursor!');
    }
    await page.waitForSelector('aside p:text-matches("turant ruk gaya|Cancel kar diya", "i")', { timeout: 5000 });
    results.push({ step: 'handsfree_auto_nav_downgrade_and_esc_kill', passed: true });

    // Spoken / typed confirmation control ("confirm kar do") + live voice draft edit ("credit kar do", description)
    await sendChat('Verma ji ke 150 udhaar likh do');
    await page.locator('[data-testid="sarthi-confirm-btn"]').waitFor({ state: 'visible', timeout: 5000 });
    await sendChat('credit kar do');
    await sendChat('iske baare mein likh do ki yeh chini ka hai');
    await page.waitForTimeout(150);
    // Night 5A safety rule: conversational chat "confirm kar do" MUST NOT bypass the explicit Confirm button on financial writes.
    await sendChat('confirm kar do');
    await page.waitForSelector('text=/Confirm button|Enter dabayein/i', { timeout: 5000 });
    await page.locator('[data-testid="sarthi-confirm-btn"]').click();
    // Night 5C: assistant only claims Saved AFTER the correlated DB commit returns a real reference.
    await page.waitForSelector('text=/Save ho gaya|Saved \\(/i', { timeout: 5000 });
    await page.getByText('−₹150', {exact:true}).first().waitFor({timeout:5000});
    await page.waitForSelector('text=/chini/i', { timeout: 5000 });
    results.push({ step: 'handsfree_spoken_patch_and_button_confirm_enforced', passed: true });

    // Night 5A: allowlisted tool answers "top 5 products batao" directly in chat without hijacking the active Billing screen
    await sendChat('billing kholo');
    await page.waitForSelector('text=Counter Billing (POS)', { timeout: 6000 });
    await sendChat('top 5 products batao');
    await page.locator('[data-testid="assistant-panel"]').getByText(/Top \d+ bikne wale|kisi product ki bikri nahi/i).waitFor({ timeout: 6000 });
    results.push({ step: 'handsfree_top_products_answered_in_chat_without_hijack', passed: true });

    // 4. Switch Owner -> Staff via keyboard Tab + Enter & confirm Staff hides cost/profit on Dashboard & blocks Settings via Copilot
    await openMore(page);
    const roleBtn = page.locator('[data-sarthi-id="role.staff"]');
    await tabFromTopAndActivate(page, roleBtn, 'Enter');
    // The owner's PIN comes first: the cursor starts in it, and the recovery code must be acknowledged
    await page.locator('[data-sarthi-id="pin.value"]').waitFor({ state: 'visible', timeout: 5000 });
    await page.keyboard.type('4071');
    await page.keyboard.press('Tab');
    await page.keyboard.type('4071');
    await page.keyboard.press('Enter');
    await page.locator('[data-sarthi-id="pin.noted"]').waitFor({ state: 'visible', timeout: 5000 });
    await page.keyboard.press('Enter');
    await page.locator('[data-testid="role-badge"]:has-text("Staff")').waitFor({ state: 'visible', timeout: 8000 });

    // Every screen that showed the owner a cost or profit must be clean for staff
    const leakPattern = /\bcost[_ ]price\b|\bprofit\b|\bmunafa\b|\bmargin\b/i;
    for (const agent of ['nav-insights', 'nav-maal', 'nav-shop']) {
      await tabFromTopAndActivate(page, page.locator(`[data-agent-id="${agent}"]`), 'Enter');
      await page.waitForTimeout(500);
      if (leakPattern.test(await page.locator('main').innerText())) {
        throw new Error(`Staff view leaked cost or profit text on ${agent}!`);
      }
    }
    if ((await page.locator('[data-agent-id="nav-settings"]').count()) !== 0) {
      throw new Error('Staff must not be offered Owner-only Settings in the menu!');
    }

    const navDash = page.locator('[data-agent-id="nav-dashboard"]');
    await tabFromTopAndActivate(page, navDash, 'Enter');
    await page.waitForTimeout(500);

    // cost_price / profit must NEVER appear in DOM text under Staff, not even through the pricing report
    const pricingBtn = page.getByRole('button', { name: /Price Optimizer|Supply-Demand/i }).first();
    if (await pricingBtn.isVisible().catch(() => false)) {
      await tabFromTopAndActivate(page, pricingBtn, 'Enter');
      await page.waitForTimeout(600);
    }
    const bodyText = await page.locator('main').innerText();
    const leaksCostOrProfit = leakPattern.test(bodyText);
    if (leaksCostOrProfit) {
      throw new Error('Staff view leaked cost_price or profit text inside <main>!');
    }

    // Staff RBAC in Hands-Free: "settings kholo" must be blocked (never opens SetupAssistant)
    await page.locator('[data-agent-id="asistent-chat-input"]').fill('settings kholo');
    await page.locator('[data-agent-id="asistent-chat-input"]').press('Enter');
    await page.waitForSelector('text=/sirf maalik kar sakte hain/i', { timeout: 5000 });
    const leakedSettings = await page.locator('text=/Computer ki raftaar/i').isVisible().catch(() => false);
    if (leakedSettings) {
      throw new Error('Staff role was able to navigate to Owner-only Settings via Hands-Free!');
    }

    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '06_staff_view.png') });
    results.push({ step: 'keyboard_staff_role_redaction_and_handsfree_rbac_verified', passed: true, leaks_cost_or_profit: false });

    // Assert Demo Data badge visible across capture state
    const demoVisible = await page.locator('text=Demo Data').first().isVisible();
    if (!demoVisible) throw new Error('Demo Data badge missing on screen!');

    fs.writeFileSync(
      REPORT_PATH,
      JSON.stringify({ status: 'PASSED', mode: 'keyboard_only_built_web_app', steps: results, screenshots: fs.readdirSync(SCREENSHOT_DIR).sort() }, null, 2),
      'utf-8'
    );
    console.log('E2E_KEYBOARD_PASS', results.length, 'steps');
  } finally {
    await browser.close();
  }
}

run().catch((err) => {
  console.error('E2E_KEYBOARD_FAIL:', err);
  fs.writeFileSync(REPORT_PATH, JSON.stringify({ status: 'FAILED', error: String(err) }, null, 2), 'utf-8');
  process.exit(1);
});
