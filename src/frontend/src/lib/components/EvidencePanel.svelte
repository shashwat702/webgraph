<script lang="ts">
  import { onMount } from 'svelte';
  import { evidenceAPI, type Fixture, type Snapshot, type Update, type Occurrence, type Revision, type ClaimGroup } from '../api/evidence';
  import EvidenceClaims from './EvidenceClaims.svelte';

  let fixtures: Fixture[] = [];
  let selected = '';
  let state: Snapshot = { backend: '', sources: [], claims: [] };
  let update: Update | null = null;
  let busy = false;
  let error = '';
  let preview = '';
  let evidence: Occurrence | null = null;
  let stored: Revision | null = null;
  let history: { revision: string }[] = [];
  $: fixture = fixtures.find(item => item.id === selected);
  $: version = state.sources.find(item => item.source === fixture?.source)?.version ?? 0;
  $: historicalClaims = groupOccurrences(stored?.occurrences ?? []);

  function groupOccurrences(occurrences: Occurrence[]): ClaimGroup[] {
    const groups: Record<string, ClaimGroup> = {};
    for (const item of occurrences) {
      const group = groups[item.claim.key] ??= { ...item.claim, conflict: false, dates: {} };
      (group.dates[item.claim.deadline] ??= []).push(item);
      group.conflict = Object.keys(group.dates).length > 1;
    }
    return Object.values(groups);
  }

  async function guarded(action: () => Promise<void>) {
    busy = true; error = '';
    try { await action(); }
    catch (err) { error = err instanceof Error ? err.message : 'Evidence request failed'; }
    finally { busy = false; }
  }
  async function refresh() {
    await guarded(async () => {
      [fixtures, state] = await Promise.all([evidenceAPI.fixtures(), evidenceAPI.state()]);
      update = null;
      if (!selected) selected = fixtures[0]?.id ?? '';
      await loadPreview();
    });
  }
  async function loadPreview() {
    preview = ''; history = [];
    if (!selected) return;
    const item = await evidenceAPI.fixture(selected);
    preview = item.html;
    history = await evidenceAPI.history(item.source);
  }
  async function ingest() {
    await guarded(async () => {
      update = await evidenceAPI.ingest(selected, version);
      state = update.after;
      await loadPreview();
    });
  }
  async function openEvidence(occurrence: Occurrence) {
    await guarded(async () => {
      stored = await evidenceAPI.revision(occurrence.source, occurrence.revision);
      evidence = stored.occurrences.find(item => item.id === occurrence.id) ?? null;
    });
  }
  async function openRevision(revision: string) {
    if (!fixture) return;
    await guarded(async () => {
      stored = await evidenceAPI.revision(fixture.source, revision);
      evidence = null;
    });
  }
  function exportComparison() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(update, null, 2)], { type: 'application/json' }));
    const link = document.createElement('a'); link.href = url; link.download = 'evidence-update.json'; link.click();
    URL.revokeObjectURL(url);
  }
  onMount(refresh);
</script>

<section class="lab" aria-labelledby="evidence-title" aria-busy={busy}>
  <div class="intro">
    <div>
      <h2 id="evidence-title">Follow a deadline through a page edit</h2>
      <p>Load an original page, then a changed copy. A heading or column label can change who a deadline applies to, or which year it covers.</p>
    </div>
    <button class="secondary" disabled={busy} on:click={refresh}>Refresh graph</button>
  </div>
  {#if error}
    <div class="error" role="alert">{error}
      <p>Retry the same version after a failed check, or refresh the list if someone else updated the page.</p>
    </div>
  {/if}
  <div class="controls">
    <label for="fixture">Sample page version
      <select id="fixture" bind:value={selected} disabled={busy} on:change={() => guarded(loadPreview)}>
        {#each fixtures as item}<option value={item.id}>{item.id} · {item.title}</option>{/each}
      </select>
    </label>
    <button class="primary" on:click={ingest} disabled={busy || !fixture}>{busy ? 'Working…' : 'Load page version'}</button>
  </div>
  {#if fixture}
    <p class="meta">{fixture.source} · revision {fixture.revision} · current source version {version}</p>
    {#if fixture.fail_once}<p class="notice">This example fails the first time. Try it again to see that the earlier saved version is still available.</p>{/if}
    <details><summary>View sample page code</summary><pre>{preview}</pre></details>
  {/if}
  {#if state.backend}<p class="meta">Storage: {state.backend} · {state.sources.length} tracked sources</p>{/if}
  {#if update}
    <details><summary>Import details</summary><p class="meta">See what the app read again, what it reused, and how many deadlines were added, removed, or updated.</p><div class="metrics">
      <div><strong>{update.result.status}</strong><span>Revision {update.result.revision}</span></div>
      <div><strong>{update.result.extractor_calls}</strong><span>Extractor calls</span></div>
      <div><strong>{update.result.cache_hits ?? 0}</strong><span>Reused blocks</span></div>
      <div><strong>{update.diff.added.length} / {update.diff.retired.length} / {update.diff.changed.length}</strong><span>Added / retired / changed</span></div>
    </div></details>
    <div class="comparison-header"><h3>Before and after</h3><button class="secondary" on:click={exportComparison}>Save comparison JSON</button></div>
    <p class="meta">Before shows the saved deadlines before the update. After shows what the sources support now. Select a source link to read the original sentence and heading.</p>
    <div class="comparison">
      <div><h4>Before</h4><EvidenceClaims claims={update.before.claims} inspect={openEvidence} /></div>
      <div><h4>After</h4><EvidenceClaims claims={update.after.claims} inspect={openEvidence} /></div>
    </div>
  {:else if state.backend}
    <h3>Currently supported claims</h3>
    <EvidenceClaims claims={state.claims} inspect={openEvidence} />
  {:else}
    <p class="meta">Graph state has not loaded. Start the enabled local backend and refresh.</p>
  {/if}
  {#if history.length}
    <div class="history"><h3>Older copies of this page</h3><p class="meta">Choose a version to see which deadlines that copy supported.</p>
      {#each history as item}<button class="secondary" disabled={busy} on:click={() => openRevision(item.revision)}>{item.revision}</button>{/each}
    </div>
  {/if}
  {#if stored}
    <aside aria-label="Stored source evidence" class="evidence">
      <div class="comparison-header"><h3>{evidence ? 'Evidence from the stored revision' : 'Historical revision'}</h3><button class="secondary" on:click={() => { stored = null; evidence = null; }}>Close evidence</button></div>
      <p class="meta">{stored.source} · {stored.revision}</p>
      {#if evidence}
        <blockquote>“{evidence.evidence.deadline.quote}”</blockquote>
        <p>Text from the page: {evidence.block.text}</p>
        <p>Page headings: {evidence.block.heading_path.join(' / ') || '(none)'}</p>
        {#if evidence.block.column_headers.length}<p>Column headers: {evidence.block.column_headers.join(' / ')}</p>{/if}
        {#if evidence.block.row_label}<p>Row label: {evidence.block.row_label}</p>{/if}
        <p class="meta">{evidence.location} · {evidence.reused ? 'Reused extraction, reattached evidence' : 'Fresh extraction'}</p>
        <details><summary>Exact text locations</summary><p class="table-help" id="evidence-locations-help">Each row shows the words behind part of the deadline, such as its campus or date. The numbers locate those words in the saved text.</p><div class="table-scroll"><table aria-describedby="evidence-locations-help"><thead><tr><th>Deadline detail</th><th>Page location</th><th>Quote</th><th>Character positions</th></tr></thead><tbody>
          {#each Object.entries(evidence.evidence) as [name, span]}<tr><td>{name}</td><td>{span.field}</td><td>{span.quote}</td><td>{span.start}, {span.end}</td></tr>{/each}
        </tbody></table></div></details>
      {:else}
        <EvidenceClaims claims={historicalClaims} inspect={openEvidence} />
      {/if}
      {#if stored.unsupported.length}<details><summary>{stored.unsupported.length} unsupported blocks or outputs</summary><pre>{JSON.stringify(stored.unsupported, null, 2)}</pre></details>{/if}
      <details><summary>Stored source HTML</summary><pre>{stored.html}</pre></details>
    </aside>
  {/if}
</section>

<style>
  .lab { background: var(--surface); border: 1px solid var(--line); border-radius: .9rem; padding: 1.5rem; color: var(--ink); margin-bottom: 3rem; }
  .intro, .comparison-header { display: flex; align-items: start; justify-content: space-between; gap: 1rem; }
  .intro p { max-width: 48rem; color: var(--ink-muted); margin: .6rem 0 1.2rem; }
  h2 { font-size: 1.6rem; font-weight: 650; line-height: 1.25; }
  h3 { font-size: 1.2rem; font-weight: 650; margin: 1rem 0; }
  h4 { font-size: 1rem; margin: .8rem 0; font-weight: 600; }
  button, select { font-size: 1rem; border-radius: .4rem; padding: .65rem .85rem; min-height: 2.75rem; }
  button { cursor: pointer; }
  button:disabled { opacity: .5; cursor: wait; }
  button:focus-visible, select:focus-visible, summary:focus-visible { outline: 2px solid var(--blue); outline-offset: 3px; }
  .primary { background: var(--blue); color: white; font-weight: 650; }
  .secondary { background-color: var(--surface-soft); border: 1px solid #c9d5e6; white-space: nowrap; }
  .controls { display: flex; align-items: end; gap: 1rem; flex-wrap: wrap; margin: 1rem 0; }
  label { flex: 1; min-width: 16rem; }
  select { width: 100%; display: block; background-color: var(--surface-soft); border: 1px solid #c9d5e6; margin-top: .5rem; }
  .meta { font-size: .875rem; color: var(--ink-muted); margin: .65rem 0; overflow-wrap: anywhere; }
  details { margin: .8rem 0; border: 1px solid var(--line); padding: .8rem; border-radius: .4rem; }
  summary { cursor: pointer; color: var(--blue); }
  pre { margin-top: .8rem; white-space: pre-wrap; overflow-wrap: anywhere; max-height: 23rem; overflow: auto; font-size: .875rem; }
  .metrics { display: grid; grid-template-columns: repeat(4, 1fr); gap: .75rem; margin-top: 1.5rem; }
  .metrics div { background-color: var(--surface-soft); padding: 1rem; border-radius: .4rem; }
  .metrics strong { font-size: 1.2rem; display: block; color: var(--blue); overflow-wrap: anywhere; }
  .metrics span { font-size: .875rem; display: block; margin-top: .35rem; }
  .comparison { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }
  .comparison > div { min-width: 0; }
  .error, .notice { border-left: 3px solid var(--amber); padding: 1rem; background: var(--amber-soft); margin: 1rem 0; }
  .error p { font-size: .875rem; margin-top: .5rem; }
  .history button { margin: 0 .5rem .5rem 0; }
  .evidence { border: 1px solid var(--blue); padding: 1.2rem; border-radius: .5rem; margin-top: 1.5rem; }
  .evidence p { margin-bottom: .6rem; }
  blockquote { font-size: 1.5rem; color: var(--blue); margin: 1rem 0; }
  .table-scroll { overflow-x: auto; }
  table { border-collapse: collapse; width: 100%; font-size: .875rem; margin-top: 1rem; }
  th, td { text-align: left; padding: .7rem; border: 1px solid var(--line); }
  @media (max-width: 760px) { .comparison { grid-template-columns: 1fr; } .intro, .comparison-header { flex-direction: column; } .metrics { grid-template-columns: 1fr 1fr; } .lab { padding: 1rem; } }
</style>
