import { writable } from 'svelte/store';
import type { ImportResult, SearchResult, SourceComparison } from '$lib/api/localData';

interface Evidence {
  label: string;
  text?: string;
  url?: string | null;
}

interface Findings {
  fileChanges?: ReturnType<typeof filePreview>[];
  outcome: string;
  checks: string[];
  evidence: Evidence[];
}

interface Activity extends Findings {
  operation: string;
  source: string;
  question: string;
  time: string;
}

const key = 'webtograph.latest-source-audit.v1';

function restore(): Activity | null {
  try {
    const entry = JSON.parse(localStorage.getItem(key) || 'null');
    if (entry && typeof entry.operation === 'string' && typeof entry.time === 'string'
        && typeof entry.outcome === 'string' && Array.isArray(entry.checks) && Array.isArray(entry.evidence)) return entry;
  } catch { /* Storage can be unavailable in a private browsing session. */ }
  return null;
}

export const latestAudit = writable<Activity | null>(restore());
export const pendingAudit = writable<Pick<Activity, 'operation' | 'source' | 'question'> | null>(null);
if (typeof window !== 'undefined') {
  window.addEventListener('storage', event => {
    if (event.key === key || event.key === null) latestAudit.set(restore());
  });
}

export async function auditRequest<T>(operation: string, source: string, request: () => Promise<T>,
                                      summarize: (response: T) => Findings, question = ''): Promise<T> {
  const pending = { operation, source, question };
  pendingAudit.set(pending);
  function record(findings: Findings) {
    const activity = { operation, source, question, time: new Date().toISOString(), ...findings };
    latestAudit.set(activity);
    try { localStorage.setItem(key, JSON.stringify(activity)); } catch { /* Keep this session's result. */ }
  }
  let response: T;
  try {
    response = await request();
  } catch (error) {
    record({ outcome: 'Request failed', checks: [error instanceof Error ? error.message : 'The service did not return a result.'], evidence: [] });
    throw error;
  } finally {
    pendingAudit.update(current => current === pending ? null : current);
  }
  record(summarize(response));
  return response;
}

export function searchFindings(result: SearchResult): Findings {
  const { answer, matches, links } = result;
  const checks = [...(result.checks || [])];
  if (answer?.check) checks.push(answer.check);
  if (!answer && result.note) checks.push(result.note);
  const row = answer?.citation || matches[0];
  const evidence: Evidence[] = [];
  if (row) {
    const origin = row.origin === 'report' ? 'Source report' : row.origin === 'website' ? 'Fetched page' : 'Saved excerpt';
    evidence.push({ label: [answer ? origin : 'Closest excerpt', row.title, row.heading].filter(Boolean).join(' · '),
      text: row.text, url: row.url });
  }
  if (!answer && links.length) evidence.push({ label: links[0].label, url: links[0].url });
  if (result.searched_url) checks.unshift(`Website selected · ${result.searched_url}`);
  return { outcome: answer?.text || (matches.length || links.length ? 'Most relevant search' : 'No matches'),
    checks, evidence, fileChanges: result.file_changes?.map(filePreview) };
}

function filePreview(report: SourceComparison) {
  const preview = (change: SourceComparison['added']) => ({...change, excerpts: change.excerpts.slice(0, 3)});
  const {source, before, after, title_diff, reordered_only} = report;
  return {source, before, after, title_diff, reordered_only, added: preview(report.added), removed: preview(report.removed)};
}

export function importFindings({ results }: { results: ImportResult[] }): Findings {
  const evidence = results.map(row => ({
    label: row.label, text: row.error || `Version ${row.version} · ${row.count} excerpts · ${row.unchanged ? 'Already saved' : 'New version saved'}`
  }));
  const saved = results.filter(row => !row.error);
  const outcome = results.length === 1 ? evidence[0].text : `${saved.length} of ${results.length} sources processed`;
  const checks = saved.length ? ['Used the extracted title and ordered excerpts to identify this version. An identical saved version is reused.'] : [];
  return { outcome, checks, evidence: results.length === 1 ? [] : evidence };
}

export function comparisonFindings(report: SourceComparison): Findings {
  const checks = [`Compared headings and excerpt text in versions ${report.before.version} and ${report.after.version}.`];
  if (report.questions.length) {
    const changed = report.questions.filter(q => q.outcome === 'text_changed').length;
    checks.push(`Matching text changed for ${changed} of ${report.questions.length} saved questions. Checked up to ${report.match_limit} passages per question in each version.`);
  }
  if (report.before_title !== report.after_title) checks.push('The saved page title changed.');
  const evidence: Evidence[] = [];
  for (const [label, change] of [['Removed', report.removed], ['Added', report.added]] as const) {
    const row = change.excerpts[0];
    if (row) evidence.push({ label: [label, row.heading].filter(Boolean).join(' · '), text: row.text });
  }
  return { outcome: report.reordered_only ? 'The same excerpts appeared in a different order.'
    : `${report.added.count} excerpts added · ${report.removed.count} removed`, checks, evidence,
    fileChanges: report.source.url ? [] : [filePreview(report)] };
}
