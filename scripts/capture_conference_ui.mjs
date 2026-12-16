import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { chromium } from '../.tools/node_modules/playwright-core/index.mjs';

const paper = path.resolve(process.argv[2] ?? '.runtime/conference/captures');
const figures = path.join(paper, 'figures');
const results = path.join(paper, 'results');
const base = process.env.WEBTOGRAPH_CAPTURE_URL ?? 'http://127.0.0.1:5173';
await mkdir(figures, { recursive: true });
await mkdir(results, { recursive: true });

const browser = await chromium.launch({ channel: 'msedge', headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 950 }, deviceScaleFactor: 2 });
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const navigation = page.getByRole('navigation', { name: 'Main navigation' });
  await page.goto(base);

  await navigation.getByRole('button', { name: 'Research notes' }).click();
  const dashboard = page.getByRole('region', { name: 'Benchmark results' });
  await dashboard.getByRole('row', { name: /Gates \+ repair/ }).getByText('22 / 28').waitFor();
  await dashboard.screenshot({ path: path.join(figures, 'research-results.png') });

  await navigation.getByRole('button', { name: 'Web extraction audit' }).click();
  const audit = page.getByRole('region', { name: 'Web extraction audit' });
  const demo = audit.getByText('Riverbend admissions fees · worked example', { exact: true });
  if (!(await audit.getByRole('button', { name: 'Original fee table' }).isVisible())) await demo.click();
  const auditResponse = response =>
    response.request().method() === 'POST' && new URL(response.url()).pathname.endsWith('/drift/ingest');
  const original = page.waitForResponse(auditResponse);
  await audit.getByRole('button', { name: 'Original fee table' }).click();
  await audit.getByRole('heading', { name: 'Original fee table' }).waitFor();
  const swapped = page.waitForResponse(auditResponse);
  await audit.getByRole('button', { name: 'Swap the fee columns' }).click();
  const verified = audit.getByRole('button', { name: 'Inspect verified B.Tech CSE Application fee' });
  const row = verified.locator('xpath=ancestor::tr');
  await row.getByText(/^Wrong edge prevented$/i).waitFor();
  assert.equal((await verified.textContent()).trim(), 'INR 1,200');
  const [originalRevision, swappedRevision] = await Promise.all(
    [original, swapped].map(async request => (await request).json())
  );
  const field = revision => revision.reports.find(report => report.predicate === 'APPLICATION_FEE');
  const fee = revision => revision.edges.find(edge => edge.predicate === 'APPLICATION_FEE' && edge.entity === 'B.Tech CSE');
  const probe = field(originalRevision).baseline_tests.find(test => test.name === 'Move complete columns');
  assert.equal(probe.passed, false);
  assert.equal(fee(originalRevision).baseline.raw, 'INR 1,200');
  assert.equal(fee(swappedRevision).baseline.raw, 'INR 3,500');
  await writeFile(path.join(results, 'audit-example.json'), JSON.stringify({
    original: { revision: originalRevision.revision, edge: fee(originalRevision), probe },
    swapped: { revision: swappedRevision.revision, edge: fee(swappedRevision) }
  }, null, 2) + '\n');
  await verified.locator('xpath=ancestor::table').screenshot({ path: path.join(figures, 'fee-swap.png') });
  await verified.click();
  const snapshot = audit.getByRole('region', { name: 'Snapshot evidence' });
  const frame = snapshot.frameLocator('iframe');
  assert.equal((await frame.locator('.mark-field').textContent()).trim(), 'Application fee');
  assert.equal((await frame.locator('.mark-value').textContent()).trim(), 'INR 1,200');
  await snapshot.screenshot({ path: path.join(figures, 'snapshot-evidence.png') });

  await navigation.getByRole('button', { name: 'Data & graph' }).click();
  await page.getByRole('button', { name: 'Try comparison example' }).click();
  const comparison = page.getByRole('region', { name: 'Question evidence' });
  await comparison.getByRole('region', { name: 'Later version' }).getByText(/09:00 to 17:00/).waitFor();
  await comparison.screenshot({ path: path.join(figures, 'question-comparison.png') });
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'Download comparison report' }).click()
  ]);
  await download.saveAs(path.join(results, 'comparison-example.txt'));
  assert.deepEqual(errors, []);
  console.log('Captured four app figures, saved the audit example, and downloaded the comparison report.');
} finally {
  await browser.close();
}
