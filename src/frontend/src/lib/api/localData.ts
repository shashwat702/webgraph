export interface ConfiguredSource {
  id: string;
  label: string;
  kind: 'html' | 'csv';
  selected: boolean;
}

export interface IndexedSource {
  id: string;
  label: string;
  title: string;
  url: string | null;
  count: number;
  version: number;
  saved_at: string | null;
}

export interface ImportResult {
  label: string;
  count: number;
  error: string | null;
  version?: number;
  unchanged?: boolean;
}

export interface Excerpt {
  origin?: 'website' | 'report';
  saved_at?: string;
  source_id: string;
  title: string;
  url: string | null;
  label: string;
  position: number;
  heading: string;
  text: string;
}

interface ImportResponse { results: ImportResult[]; indexed: IndexedSource[] }
export interface SourceVersion { version: number; title: string; count: number; saved_at: string | null }
export type DiffParts = {text: string; changed: boolean}[];
interface MarkedPassage extends Pick<Excerpt, 'heading' | 'text'> {heading_diff?: DiffParts; text_diff?: DiffParts}
interface ChangeSummary { count: number; excerpts: MarkedPassage[] }
export interface SavedQuestion { key: string; question: string }
export interface EvidenceMatch extends MarkedPassage { position: number; changed: boolean }
export interface SearchResult {
  file_changes?: SourceComparison[];
  answer: {text: string; citation: Excerpt; check?: string} | null;
  checks?: string[];
  searched_url?: string | null;
  matches: Excerpt[];
  links: {label: string; url: string}[];
  note?: string;
}
export interface QuestionEvidence {
  question: string;
  outcome: 'text_changed' | 'same_matches' | 'ranking_changed' | 'no_matches';
  before: EvidenceMatch[];
  after: EvidenceMatch[];
}
export interface SourceComparison {
  added: ChangeSummary;
  removed: ChangeSummary;
  before_title: string;
  after_title: string;
  reordered_only: boolean;
  title_diff?: [DiffParts, DiffParts];
  source: { id: string; label: string; url: string | null };
  before: Omit<SourceVersion, 'count'>;
  after: Omit<SourceVersion, 'count'>;
  match_limit: number;
  questions: QuestionEvidence[];
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/local-data${path}`, init);
  const body = await response.json();
  if (!response.ok) {
    throw new Error(body.message || (typeof body.detail === 'string' ? body.detail : `Request failed (${response.status})`));
  }
  return body;
}

export const localDataAPI = {
  sources: () => request<{ configured: ConfiguredSource[]; indexed: IndexedSource[] }>('/sources'),
  ingest: (ids: string[]) => request<ImportResponse>('/ingest', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids })
  }),
  website: (url: string) => request<ImportResponse>('/website', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url })
  }),
  refresh: (source: string) => request<ImportResponse>(`/refresh?${new URLSearchParams({ source_id: source })}`, { method: 'POST' }),
  upload: (file: File, copyId?: string) => request<ImportResponse>(`/upload?${new URLSearchParams({
    filename: file.name, ...(copyId ? { copy_id: copyId } : {})
  })}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/octet-stream' },
    body: file
  }),
  search: (question: string, source: string) => {
    const params = new URLSearchParams({ question });
    if (source) params.set('source_id', source);
    return request<SearchResult>(`/search?${params}`);
  },
  browse: (source: string, offset: number, limit: number) => request<{ matches: Excerpt[]; total: number }>(
    `/excerpts?${new URLSearchParams({ source_id: source, offset: String(offset), limit: String(limit) })}`
  ),
  history: (source: string) => request<{ versions: SourceVersion[] }>(`/versions?${new URLSearchParams({ source_id: source })}`),
  compare: (source: string, before: number, after: number) => request<SourceComparison>(
    `/compare?${new URLSearchParams({ source_id: source, before: String(before), after: String(after) })}`
  ),
  questions: (source: string) => request<{ questions: SavedQuestion[] }>(`/questions?${new URLSearchParams({ source_id: source })}`),
  saveQuestion: (source: string, question: string) => request<SavedQuestion>('/questions', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ source_id: source, question })
  }),
  removeQuestion: (source: string, key: string) => request<{ removed: boolean }>(
    `/questions?${new URLSearchParams({ source_id: source, key })}`, { method: 'DELETE' }
  ),
  example: () => request<SourceComparison>('/comparison-example')
};
