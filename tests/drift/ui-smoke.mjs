import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { chromium } from '../../.tools/node_modules/playwright-core/index.mjs';

const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1080 } });
page.setDefaultTimeout(45_000);
const errors = [];
page.on('pageerror', (error) => errors.push(error.message));

try {
  await page.goto('http://127.0.0.1:5173');
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Web extraction audit' }).click();
  const audit = page.getByRole('region', { name: 'Web extraction audit' });
  const steps = audit.getByRole('region', { name: 'Bundled revisions' });
  await steps.getByRole('button', { name: 'Original fee table' }).click();
  await audit.getByRole('heading', { name: 'Original fee table' }).waitFor();
  await steps.getByRole('button', { name: 'Swap the fee columns' }).click();
  const correct = audit.getByRole('button', { name: 'Inspect verified B.Tech CSE Application fee' });
  await correct.waitFor();
  const row = correct.locator('xpath=ancestor::tr');
  await row.getByText('INR 3,500', { exact: true }).waitFor();
  await row.getByText('Wrong edge prevented', { exact: true }).waitFor();
  assert.equal((await correct.textContent()).trim(), 'INR 1,200');

  await audit.getByText('How the page was checked', { exact: true }).click();
  const checks = audit.locator('details[aria-label="Transformation checks"]');
  await checks.getByRole('button', { name: 'Move complete columns Fail', exact: true }).first().click();
  await checks.getByRole('status').getByText(/Before the test INR/).first().waitFor();

  await correct.click();
  const snapshot = audit.getByRole('region', { name: 'Snapshot evidence' });
  await snapshot.waitFor();
  const frame = snapshot.frameLocator('iframe');
  assert.equal((await frame.locator('.mark-field').textContent()).trim(), 'Application fee');
  assert.equal((await frame.locator('.mark-value').textContent()).trim(), 'INR 1,200');
  await frame.locator('.mark-record').waitFor();
  await frame.locator('.mark-heading').waitFor();
  assert.equal(await snapshot.locator('iframe').getAttribute('sandbox'), '');
  await mkdir('reports/screenshots', { recursive: true });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: 'reports/screenshots/drift-audit.png', fullPage: true });
  await snapshot.getByRole('button', { name: 'Close snapshot' }).click();

  const lookup = audit.getByRole('region', { name: 'Source-grounded lookup' });
  await lookup.getByRole('button', { name: 'Look up verified fee' }).click();
  await lookup.getByRole('status').getByText('INR 1,200', { exact: true }).waitFor();
  await steps.getByRole('button', { name: 'Remove the application fee heading' }).click();
  await audit.getByRole('heading', { name: 'Remove the application fee heading' }).waitFor();
  await lookup.getByRole('button', { name: 'Look up verified fee' }).click();
  await lookup.getByRole('status').getByText('Needs review', { exact: true }).waitFor();
  await steps.getByRole('button', { name: 'Swap the fee columns' }).click();
  await correct.waitFor();

  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(errors, []);
  console.log('PASS: fee swap, blocked edge, failed probe, inert evidence, historical lookup, heading removal and mobile width');
} finally {
  await browser.close();
}
