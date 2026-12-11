// Optional real-browser walkthrough using an existing local Edge installation.
// Install playwright-core under .tools; run the API with a fresh memory backend
// and the frontend dev server first. See the research guide.
import assert from 'node:assert/strict';
import { chromium } from '../../.tools/node_modules/playwright-core/index.mjs';

const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1280, height: 950 } });
const errors = [];
page.on('pageerror', err => errors.push(err.message));
try {
  await page.goto('http://127.0.0.1:5173');
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Overview', exact: true }).click();
  await page.getByRole('button', { name: 'Open evidence research module', exact: true }).click();
  const panel = page.getByRole('region', { name: 'Follow a deadline through a page edit', exact: true });
  await panel.getByText('No supporting evidence. No claims are currently published.', { exact: true }).waitFor();
  async function ingest(id) {
    await panel.locator('select').selectOption(id);
    await panel.getByRole('button', { name: 'Load page version', exact: true }).click();
    await page.waitForFunction(() => document.querySelector('.lab')?.getAttribute('aria-busy') === 'false');
  }
  await ingest('01-initial');
  await panel.getByText('North · BSc AI', { exact: true }).waitFor();
  await ingest('02-heading');
  await panel.getByText('South · BSc AI', { exact: true }).waitFor();
  await panel.getByRole('button', { name: 'admissions · r1 · block:0', exact: true }).click();
  await panel.getByRole('heading', { name: 'Evidence from the stored revision' }).waitFor();
  assert.match(await panel.locator('aside').innerText(), /Campus: North/);
  assert.match(await panel.locator('aside').innerText(), /2027-06-01/);
  await panel.getByRole('button', { name: 'Close evidence', exact: true }).click();
  await ingest('03-unrelated');
  await ingest('04-move');
  await panel.getByText('Import details', { exact: true }).click();
  assert.match(await panel.locator('.metrics').innerText(), /0\s+Extractor calls/);
  for (const id of ['05-duplicate', '06-table', '07-column', '08-second-source', '09-remove-one', '10-remove-last', '11-conflict']) await ingest(id);
  await panel.getByText('Conflicting dates — review both sources', { exact: true }).waitFor();
  await ingest('12-failure-retry');
  await panel.getByRole('alert').waitFor();
  await ingest('12-failure-retry');
  assert.match(await panel.locator('.comparison').innerText(), /2027-06-20/);
  await ingest('12-failure-retry');
  assert.match(await panel.locator('.metrics').innerText(), /idempotent/);
  for (const id of ['13-remove-conflict', '14-unsupported-table', '15-total-removal', '16-empty-graph']) await ingest(id);
  await panel.getByRole('button', { name: 'Refresh graph', exact: true }).click();
  await panel.getByText('No supporting evidence. No claims are currently published.', { exact: true }).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'Mobile layout overflows');
  assert.deepEqual(errors, [], 'Browser runtime errors');
  console.log('PASS: 16-fixture UI walkthrough, evidence, conflict, failure/retry, empty state, mobile width; no runtime errors');
} finally {
  await browser.close();
}
