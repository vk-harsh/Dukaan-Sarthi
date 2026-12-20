// Run through scripts/run_playwright_e2e.py on an isolated shop.
import { chromium } from 'playwright-core';
import assert from 'node:assert/strict';
const browser = await chromium.launch();
const page = await browser.newPage();
const at = id => page.locator('[data-sarthi-id="'+id+'"]');
const nav = id => page.locator('[data-agent-id="nav-'+id+'"]').click();
const menu = async () => {
  if (await at('nav.more').getAttribute('aria-expanded') !== 'true') await at('nav.more').click();
};
const fits = async () => assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
page.setDefaultTimeout(9000);
try {
  await page.goto(process.env.E2E_UI_URL, {waitUntil:'networkidle'});
  for (const staff of [false,true]) {
    if (staff) {
      await menu();
      await at('role.staff').click();
      await at('pin.value').fill('4071');
      await at('pin.again').fill('4071');
      await at('pin.save').click();
      await at('pin.noted').click();
    }
    for (const [width,height] of [[1024,768],[1280,720]]) for (const lang of ['hinglish','hi']) {
      await page.setViewportSize({width,height});
      await menu();
      await at('lang.'+lang).click();
      await menu();
      if (staff) {
        assert.equal(await at('nav.settings').count(),0);
        await page.keyboard.press('Escape');
      } else {
        await nav('settings');
        for (const pack of ['kirana','clothing','mobile']) {
          await at('packs.choose.'+pack).click();
          await page.locator('[data-sarthi-id="packs.choose.'+pack+'"][aria-pressed=true]').waitFor();
          await fits();
        }
      }
      await nav('shop');
      await at('form.khata_add').waitFor();
      const amount=page.getByTestId('khata-amount-input');
      await amount.fill('-2');
      assert.equal(await amount.evaluate(el=>el.checkValidity()),false);
      // Simulate the recognized speech events. No microphone or remote service.
      const customer = 'Test'+width+lang+staff;
      await page.evaluate(customer=>window.dispatchEvent(new CustomEvent('sarthi:khata-prefill',
        {detail:{customer,amount:25,entry_type:'debit'}})),customer);
      await page.waitForFunction(()=>document.querySelector('[data-testid=khata-amount-input]')?.value==='25');
      await page.evaluate(()=>window.dispatchEvent(new CustomEvent('sarthi:khata-submit')));
      await page.getByText('+₹25',{exact:true}).first().waitFor();
      await fits();
      console.log('PASS',width,lang,staff?'staff':'owner');
    }
  }
} finally {await browser.close()}
