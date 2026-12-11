export type Manifest = Record<string, string>;
export interface Scope { institution: string; campus: string; program: string; intake: string; round: string }
export interface Profile { id: string; scope: Scope; score: number; documents: string[]; application_date: string }
export interface Citation {
  id: string; source: string; revision: string; observation: string; observed_at: string; raw_value: string;
  block: { text: string; location: string; heading_path: string[]; column_headers: string[]; row_label: string; table_caption: string };
  claim: { id: string; key: string; kind: string; scope: Scope; value: Record<string, unknown>; effective_from: string | null };
  evidence: Record<string, { field: string; start: number; end: number; quote: string }>;
}
export interface Lookup {
  key: string; kind: string; scope: Scope; status: string; values: Record<string, unknown>[];
  citations: Citation[]; explanation?: string; blockers: { unit: string; reason: string }[];
}
export interface Decision {
  profile_id: string; decision: string; proof_id: string | null; decisive: string[]; skipped: string[];
  rules: Record<string, { truth: boolean | null; reason: string; citations: Citation[]; branches: { document: string; truth: boolean | null; reason: string; skipped?: string }[] }>;
  fees: Lookup;
}
export interface DecisionRecord { id: string; profile: Profile; result: Decision; manifest: Manifest }
export interface Impact {
  id?: string; source?: string; revision?: string; before_manifest: Manifest; after_manifest: Manifest;
  changed_keys?: string[]; profiles_evaluated: number;
  changes?: { key: string; kind: string; scope: Scope; before: Lookup; after: Lookup }[];
  affected: { profile: Profile; before: DecisionRecord | null; after: DecisionRecord; reasons: unknown[] }[];
}
export interface Fixture { id: string; source: string; revision: string; title: string; scope: Scope }
export interface Catalog {
  fixtures: Fixture[]; profiles: Profile[];
  scenarios: { id: string; title: string; baseline: string[]; observed: string[]; cohort_size: number }[];
  public_sources: { id: string; url: string }[];
}
export interface Job { id: string; source: string; status: string; phase?: string; extractor_calls?: number; cache_hits?: number; error_type?: string; unsupported_units?: number; started_at: string }
export interface Publication { id: string; revision: string; source: string; observation: string; after_manifest: Manifest; before_manifest: Manifest; observed_at: string; published_at: string; units: Record<string, { status: string; issues: string[] }> }
export interface RunSummary { id: string; scenario: string; budget: number; spent: number; settled: number; pending: number; stop_reason: string | null }
export interface State {
  backend: string; manifest: Manifest; jobs: Job[]; impacts: Impact[]; runs: RunSummary[];
  sources: { source: string; revision: string; version: number; observation: string }[];
  profiles: { id: string; profile: Profile; decision: DecisionRecord | null }[];
}
export interface Rank { unit: string; text: string; source: string; score: number; impacted_profiles: string[]; one_unit_away: number; reason: string; status?: string; error?: string }
export interface Run extends RunSummary {
  cases: Decision[]; ranking: Rank[]; events: Rank[]; previous: Record<string, Decision>;
  preparation_calls?: number; condition_groups: { keys: string[]; profiles: string[] }[];
  evaluation_stats?: { mode: string; total_profiles_evaluated: number; last_profiles_evaluated: string[]; last_reused: number; changed_lookup_keys: string[] };
  units: Record<string, { status: string; attempts: number; input: { text: string; heading_path: string[] }; error?: string }>;
}
export const kinds = ['MINIMUM_SCORE', 'APPLICATION_DEADLINE', 'APPLICATION_FEE', 'REQUIRED_DOCUMENT', 'WAIVER'];
const BASE = 'http://localhost:8000/policy';
async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(BASE + path, body === undefined ? undefined : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail :
    result.detail?.message ? `${result.detail.message} (${result.detail.job?.error_type ?? response.status})` : JSON.stringify(result.detail));
  return result;
}
export const policyAPI = {
  catalog: () => request<Catalog>('/catalog'), state: () => request<State>('/state'),
  demo: () => request<{ events: Impact[] }>('/demo', {}),
  ingest: (fixture: string, expected_version: number) => request<{ job: Job; impact: Impact }>('/ingest', { fixture, expected_version }),
  refresh: (source_id: string, expected_version: number) => request('/refresh', { source_id, expected_version }),
  fixture: (id: string) => request<{ html: string }>(`/fixture/${encodeURIComponent(id)}`),
  history: (source: string) => request<Publication[]>(`/history?${new URLSearchParams({ source })}`),
  observation: (id: string) => request<{ source: string; revision: string; html: string; observed_at: string; content_hash: string }>(`/observation/${id}`),
  query: (scope: Scope, kind: string, effective_on: string, manifest: Manifest | null = null) => request<Lookup>('/query', { scope, kind, effective_on, manifest }),
  ask: (question: string, scope: Scope, effective_on: string, manifest: Manifest | null = null) => request<Lookup & { explanation: string; needed?: string[] }>('/ask', { question, scope, effective_on, manifest }),
  evaluate: (profile: Profile) => request<DecisionRecord>('/evaluate', { profile }),
  compare: (before: Manifest, after: Manifest) => request<Impact>('/compare', { before, after }),
  relationships: (id: string) => request<Record<string, unknown>[]>(`/relationships/${id}`),
  createRun: (scenario: string, budget: number, strategy: string, cohort: string) => request<Run>('/runs', { scenario, budget, strategy, cohort, request_id: crypto.randomUUID() }),
  run: (id: string) => request<{ run: Run; pin: { manifest: Manifest; profiles: Profile[]; policy_version: string } }>(`/runs/${id}`),
  step: (id: string) => request<Run>(`/runs/${id}/step`, { request_id: crypto.randomUUID() }),
  resume: (id: string) => request<Run>(`/runs/${id}/resume`, {}),
  proof: (id: string) => request<Record<string, unknown>>(`/proofs/${id}`),
  replay: (id: string) => request<{ valid: boolean; decision?: string; reason?: string; guarantee?: string }>(`/proofs/${id}/replay`, {}),
  audit: (id: string) => request<{ download_json: string; verification: { valid: boolean; finalized_decisions: number; proofs_checked: number; pending: number; bundle_id: string } }>(`/runs/${id}/audit`)
};

export function valueText(value: Record<string, unknown>): string {
  if ('percent' in value) return `${value.percent}%`;
  if ('date' in value) return String(value.date);
  if ('currency' in value) return `${value.currency} ${value.amount}`;
  if (Array.isArray(value.documents)) return value.documents.join(', ') || 'No required documents';
  if (Array.isArray(value.alternatives)) return value.alternatives.length ? value.alternatives.map(a => `${a.document} OR ${a.alternative}`).join('; ') : 'No modeled waivers';
  return JSON.stringify(value);
}
