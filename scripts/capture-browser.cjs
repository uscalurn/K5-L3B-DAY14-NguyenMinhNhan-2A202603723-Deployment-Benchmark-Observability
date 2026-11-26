// Capture real local pages with the installed Microsoft Edge browser.
const { chromium } = require('../.tools/node_modules/playwright-core');
const fs = require('node:fs');
const path = require('node:path');

(async () => {
  const [name, url] = process.argv.slice(2);
  const target = new URL(url);
  const allowed = target.hostname === 'localhost' ||
    (name === 'running' && target.protocol === 'https:' && target.hostname === 'agent-production-7fa72dfb.up.railway.app');
  if (!/^[a-z-]+$/.test(name) || !allowed) {
    throw new Error('Expected a screenshot name and local lab URL');
  }
  fs.mkdirSync('screenshots', { recursive: true });
  const browser = await chromium.launch({
    executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    headless: true,
  });
  try {
    const page = await browser.newPage({ viewport: { width: 1680, height: 1100 }, deviceScaleFactor: 1 });
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForTimeout(10000);
    if (name.startsWith('jaeger-')) {
      await page.getByText('chat mock-llm-small', { exact: true }).first().click();
      await page.waitForTimeout(1000);
      await page.getByText('Details', { exact: true }).first().click();
      await page.waitForTimeout(500);
      if (name === 'jaeger-error-trace') {
        const events = page.getByText(/Events\s*\(/).first();
        if (await events.count()) await events.click();
        await page.waitForTimeout(1000);
        const exception = page.getByText('exception', { exact: true }).first();
        if (await exception.count()) {
          await exception.click();
          await page.waitForTimeout(500);
        }
      }
    }
    await page.screenshot({ path: path.join('screenshots', name + '.png'), fullPage: true });
    fs.writeFileSync(path.join('evidence', name + '-page.txt'), await page.locator('body').innerText());
    console.log(name + ': ' + await page.title());
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
