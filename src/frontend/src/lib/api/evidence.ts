// Dedicated, typed client. The module never sends model-generated Cypher.
export interface Span { field: string; start: number; end: number; quote: string }
export interface Block {
  location: string; text: string; heading_path: string[];
  column_headers: string[]; row_label: string; issue: string | null;
}
export interface Claim {
  id: string; key: string; kind: string; campus: string;
  subject: string; cycle: string; deadline: string;
}
export interface Occurrence {
  id: string; source: string; revision: string; location: string;
  block: Block; evidence: Record<string, Span>; claim: Claim; reused: boolean;
}
export interface ClaimGroup {
  key: string; kind: string; campus: string; subject: string; cycle: string;
  dates: Record<string, Occurrence[]>; conflict: boolean;
}
export interface Snapshot {
  backend: string; sources: { source: string; revision: string; version: number }[];
  claims: ClaimGroup[];
}
export interface Fixture {
  id: string; source: string; revision: string; title: string; fail_once: boolean;
}
export interface Stats { extractor_calls: number; cache_hits: number; blocks: number; elapsed_ms: number }
export interface Revision {
  source: string; revision: string; html: string; blocks: Block[];
  occurrences: Occurrence[]; unsupported: { location: string; reason: string }[]; stats: Stats;
}
export interface Update {
  result: Stats & { status: string; revision: string; current_version: number };
  before: Snapshot; after: Snapshot;
  diff: { added: ClaimGroup[]; retired: ClaimGroup[]; changed: { before: ClaimGroup; after: ClaimGroup }[] };
}

const BASE = 'http://localhost:8000/evidence';
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, init);
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `Request failed (${response.status})`);
  return body;
}
export const evidenceAPI = {
  fixtures: () => request<Fixture[]>('/fixtures'),
  state: () => request<Snapshot>('/state'),
  fixture: (id: string) => request<Fixture & { html: string }>(`/fixture?${new URLSearchParams({ id })}`),
  history: (source: string) => request<{ revision: string; stats: Stats }[]>(`/history?${new URLSearchParams({ source })}`),
  revision: (source: string, revision: string) => request<Revision>(`/revision?${new URLSearchParams({ source, revision })}`),
  ingest: (fixture: string, expected_version: number) => request<Update>('/ingest', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ fixture, expected_version })
  })
};
