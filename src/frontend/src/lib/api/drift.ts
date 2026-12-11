export interface Snapshot {
  id: string; source: string; revision: string; domain: string; family: string; title: string;
}
export interface Ref { path: string; line: number; column: number; start: number; end: number; quote: string }
export interface Amount { unit: string; minor: number }
export interface Claim {
  scope: string; entity: string; predicate: string; raw: string; value: Amount;
  evidence: Record<string, Ref>; rule_version: string;
}
export interface Edge {
  scope: string; entity: string; predicate: string; status: string; change: string;
  baseline: Claim | null; claim: Claim | null; reason?: string;
}
export interface Probe {
  name: string; passed: boolean; issues: string[]; requires_review: boolean;
  mismatches: { scope: string; entity: string; predicate: string; expected: [string, number] | null; actual: [string, number] | null }[];
}
export interface Candidate {
  passed: boolean; version?: string; reasons: string[]; tests: Probe[];
  development?: { snapshot: string; passed: boolean; reasons: string[] }[];
}
export interface Report {
  predicate: string; status: string; reasons: string[]; baseline_tests: Probe[];
  installed_tests: Probe[]; candidates: Candidate[]; rule_version: string | null;
}
export interface History { id: string; version: number; revision: string; title: string }
export interface Revision extends History {
  source: string; domain: string; family: string; edges: Edge[]; verified: Claim[];
  reports: Report[]; rules: Record<string, { version: string; rule: Record<string, unknown> }>;
}
export interface Lookup { status: string; revision?: string; claim?: Claim | null; reason?: string }
export interface EvidencePreview { preview: string; html: string; source: string; revision: string; evidence: Record<string, Ref> }

const BASE = 'http://localhost:8000/drift';

async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(BASE + path, body === undefined ? undefined : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Audit request failed');
  return result;
}

export const driftAPI = {
  catalog: () => request<{ backend: string; snapshots: Snapshot[] }>('/catalog'),
  history: (source: string) => request<History[]>(`/history?${new URLSearchParams({ source })}`),
  revision: (id: string) => request<Revision>(`/revision/${encodeURIComponent(id)}`),
  ingest: (fixture: string, expected_version: number) => request<Revision>('/ingest', { fixture, expected_version }),
  lookup: (source: string, revision: string, entity: string, predicate: string) =>
    request<Lookup>(`/lookup?${new URLSearchParams({ source, revision, entity, predicate })}`),
  snapshot: (id: string, edge: Edge | null, baseline: boolean) => request<EvidencePreview>(
    `/snapshot/${encodeURIComponent(id)}?${new URLSearchParams({
      scope: edge?.scope ?? '', entity: edge?.entity ?? '', predicate: edge?.predicate ?? '', baseline: String(baseline)
    })}`)
};

export function fieldName(predicate: string) {
  return predicate.toLowerCase().replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
}

export function amountText(unit: string, minor: number) {
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: unit, currencyDisplay: 'code',
    minimumFractionDigits: minor % 100 === 0 ? 0 : 2 }).format(minor / 100);
}
