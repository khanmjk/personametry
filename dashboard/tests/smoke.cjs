// Run against the production build on a GitHub-hosted Linux runner with Chrome.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const base = new URL(process.argv[2] || 'http://127.0.0.1:4173/');
const views = {
  dashboard: 'Wheel of Life',
  sleep: 'Total Sleep Hours',
  individual: 'Total Me Time',
  personas: 'All Personas (',
  work: 'Avg Daily Hours',
  'gains-losses': 'Detailed Variance Analysis',
  alltime: 'Avg. Hours/Year',
  'machine-learning': 'Readiness Score',
  'anomaly-detection': 'Structural Integrity',
  playground: 'Data Explorer',
  about: 'Personametry Articles',
};

async function main() {
  const browser = await chromium.launch({ channel: 'chrome' });
  try {
    const page = await browser.newPage({ timezoneId: 'Africa/Johannesburg' });
    const errors = [];
    page.on('pageerror', e => errors.push(e.name + ': ' + e.message.slice(0, 120)));
    page.on('response', r => {
      const url = new URL(r.url());
      if (url.origin === base.origin && r.status() >= 400) errors.push(r.status() + ' ' + url.pathname);
    });
    const response = page.waitForResponse(r => new URL(r.url()).pathname.endsWith('/data/timeentries_harvest.json'));
    await page.goto(base.href, { waitUntil: 'domcontentloaded' });
    const data = await (await response).json();
    assert.equal(data.entries.length, data.metadata.recordCount);
    assert(data.entries.length > 0);
    assert(!data.entries.some(row => ['notes', 'notesClean', 'socialEntity', 'socialContext', 'external_id', 'task'].some(k => k in row)));
    console.log('Harvest', data.entries.length, data.metadata.dateRange);
    for (const [path, marker] of Object.entries(views)) {
      if (path !== 'dashboard') await page.goto(new URL('#/' + path, base).href);
      const main = page.locator('main');
      try {
        await main.getByText(marker, { exact: path === 'machine-learning' })
          .filter({ visible: true }).first().waitFor({ timeout: 30000 });
      } catch (e) {
        console.error('Route', path, 'page errors', errors, 'alerts', await main.getByRole('alert').count());
        throw e;
      }
      if (path === 'dashboard') {
        await main.locator('canvas').first().waitFor({ state: 'visible' });
        const toggle = main.getByRole('switch').first();
        await toggle.click();
        await main.getByText('(incl. sleep)', { exact: true }).first().waitFor();
        await toggle.click();
      }
      assert(!/\b(?:NaN|Infinity)\b|Unable to Load Data|Data Loading Error/.test(await main.innerText()), path);
      assert.deepEqual(errors, [], path + ': ' + errors.join(', '));
      console.log('Passed', path);
    }
  } finally {
    await browser.close();
  }
}
main().catch(error => { console.error(error.message); process.exitCode = 1; });
