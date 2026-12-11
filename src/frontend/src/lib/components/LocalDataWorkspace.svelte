<script lang="ts">
  import { onMount } from 'svelte';
  import { localDataAPI, type ConfiguredSource, type Excerpt, type ImportResult, type IndexedSource,
    type SavedQuestion, type SourceComparison as Comparison, type SourceVersion } from '$lib/api/localData';
  import SourceComparison from './SourceComparison.svelte';

  let configured: ConfiguredSource[] = [];
  let indexed: IndexedSource[] = [];
  let selectedHTML: string[] = [];
  let files: FileList;
  let website = '';
  let filter = '';
  let question = '';
  let searchedQuestion = '';
  let source = '';
  let matches: Excerpt[] | null = null;
  let results: ImportResult[] = [];
  let error = '';
  let notice = '';
  let busy = '';
  let viewedSource: IndexedSource | null = null;
  let view: 'search' | 'source' | 'history' | 'example' = 'search';
  let offset = 0;
  let total = 0;
  let versions: SourceVersion[] = [];
  let before = 1;
  let after = 2;
  let comparison: Comparison | null = null;
  let savedQuestions: SavedQuestion[] = [];
  const pageSize = 12;

  $: html = configured.filter(item => item.kind === 'html');
  $: csv = configured.filter(item => item.kind === 'csv');
  $: visibleSources = indexed.filter(item => (item.title + ' ' + item.label).toLowerCase().includes(filter.trim().toLowerCase()));

  async function perform(action: string, run: () => Promise<void>) {
    busy = action;
    error = '';
    notice = '';
    try {
      await run();
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'The request failed.';
    } finally {
      busy = '';
    }
  }

  function loadSources() {
    return perform('sources', async () => {
      ({ configured, indexed } = await localDataAPI.sources());
      selectedHTML = configured.filter(item => item.kind === 'html' && item.selected).map(item => item.id);
    });
  }

  function ingest(kind: 'html' | 'csv') {
    return perform(kind, async () => {
      results = [];
      ({ results, indexed } = await localDataAPI.ingest(kind === 'html' ? selectedHTML : csv.map(item => item.id)));
      await rereadSelected();
    });
  }

  function addWebsite() {
    return perform('website', async () => {
      results = [];
      ({ results, indexed } = await localDataAPI.website(website.trim()));
      const item = indexed.find(entry => entry.url && entry.label === results[0]?.label);
      if (item && !results[0]?.error) {
        website = '';
        await readSource(item);
      }
    });
  }

  function upload() {
    const file = files?.[0];
    if (!file) return;
    return perform('upload', async () => {
      results = [];
      ({ results, indexed } = await localDataAPI.upload(file));
      const item = indexed.find(entry => entry.id === `upload:${file.name.trim()}`);
      if (item) await readSource(item);
    });
  }

  async function rereadSelected() {
    const item = indexed.find(entry => entry.id === viewedSource?.id);
    if (item) await readSource(item);
  }

  function search() {
    return perform('search', async () => {
      const query = question.trim();
      const response = await localDataAPI.search(query, source);
      searchedQuestion = query;
      viewedSource = null;
      matches = response.matches;
      view = 'search';
    });
  }

  async function readSource(item: IndexedSource, start = 0) {
    const [reading, saved] = await Promise.all([localDataAPI.browse(item.id, start, pageSize), localDataAPI.questions(item.id)]);
    ({ matches, total } = reading);
    savedQuestions = saved.questions;
    viewedSource = item;
    source = item.id;
    view = 'source';
    offset = start;
  }

  async function readHistory(item: IndexedSource) {
    ({ versions } = await localDataAPI.history(item.id));
    viewedSource = item;
    before = versions[1]?.version ?? 1;
    after = versions[0]?.version ?? 1;
    comparison = null;
    view = 'history';
  }

  function refreshWebsite(item: IndexedSource) {
    return perform('refresh', async () => {
      results = [];
      ({ results, indexed } = await localDataAPI.refresh(item.id));
      if (results[0]?.error) return;
      const fresh = indexed.find(entry => entry.id === item.id);
      if (fresh) await readHistory(fresh);
    });
  }

  function compare(item: IndexedSource) {
    return perform('compare', async () => {
      comparison = await localDataAPI.compare(item.id, before, after);
    });
  }

  function showExample() {
    return perform('example', async () => {
      comparison = await localDataAPI.example();
      viewedSource = null;
      view = 'example';
    });
  }

  function saveQuestion() {
    const item = indexed.find(entry => entry.id === source);
    if (!item) return;
    return perform('save-question', async () => {
      const saved = await localDataAPI.saveQuestion(item.id, question.trim());
      if (viewedSource?.id !== item.id) {
        await readSource(item);
      } else {
        ({ questions: savedQuestions } = await localDataAPI.questions(item.id));
        comparison = null;
      }
      notice = `Question saved for ${item.title}: ${saved.question}`;
    });
  }

  function removeQuestion(item: IndexedSource, key: string) {
    return perform('remove-question', async () => {
      await localDataAPI.removeQuestion(item.id, key);
      savedQuestions = savedQuestions.filter(saved => saved.key !== key);
      comparison = null;
      notice = 'Saved question removed.';
    });
  }

  function versionDate(value: string | null) {
    if (!value) return '';
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? '' : date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
  }

  function downloadText(text: string, filename: string) {
    const objectURL = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = objectURL;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(objectURL), 1000);
  }

  function saveExcerpts() {
    if (!matches?.length) return;
    const title = view === 'source' ? `Saved excerpts from ${viewedSource?.title}` : `Search: ${searchedQuestion}`;
    const text = [title, ...matches.map(item => [item.title, item.heading, item.text, item.url || `${item.label}, excerpt ${item.position}`].filter(Boolean).join('\n'))].join('\n\n');
    downloadText(text, 'webtograph-excerpts.txt');
  }

  onMount(() => { void loadSources(); });
</script>

{#if error}<p class="notice error" role="alert">{error}</p>{/if}
{#if notice}<p class="notice" role="status">{notice}</p>{/if}
{#if results.length}
  <ul class="notice" aria-label="Import results" aria-live="polite">
    {#each results as result}
      <li class:error={!!result.error}><strong>{result.label}</strong> · {result.error || (result.unchanged ? `No changes. Still on version ${result.version}.` : `Version ${result.version} saved · ${result.count} excerpts`)}</li>
    {/each}
  </ul>
{/if}

<div class="workspace" aria-busy={!!busy}>
  <div class="library">
    <section class="panel" aria-labelledby="library-title">
      <div class="bar"><h2 id="library-title">Saved sources</h2><small>{indexed.length}</small></div>
      {#if indexed.length}
        <input type="search" aria-label="Filter saved sources" bind:value={filter} placeholder="Filter by title or address" />
      {/if}
      <ul class="indexed">
        {#each visibleSources as item (item.id)}
          <li>
            <button type="button" class="source-link" aria-pressed={viewedSource?.id === item.id} disabled={!!busy}
              on:click={() => perform('browse', () => readSource(item))}>{item.title}</button>
            <small>{item.count} excerpts · version {item.version}</small>
          </li>
        {:else}
          <li>{busy === 'sources' ? 'Loading sources…' : indexed.length ? 'No sources match this filter.' : 'Imported pages and files appear here.'}</li>
        {/each}
      </ul>
      {#if !configured.length && error}<button type="button" disabled={!!busy} on:click={loadSources}>Reload sources</button>{/if}
    </section>

    <section class="panel" aria-labelledby="import-title">
      <h2 id="import-title">Add a source</h2>
      <form on:submit|preventDefault={addWebsite}>
        <label for="website">Public website address</label>
        <input id="website" type="url" bind:value={website} maxlength="2000" placeholder="https://example.com/page" disabled={!!busy} />
        <button class="primary" disabled={!!busy || !website.trim()}>{busy === 'website' ? 'Reading website…' : 'Import website'}</button>
      </form>
      <form class="file-form" on:submit|preventDefault={upload}>
        <label for="local-file">HTML, CSV, or TXT file · up to 2 MiB</label>
        <input id="local-file" type="file" accept=".html,.htm,.csv,.txt" bind:files disabled={!!busy} />
        <button disabled={!!busy || !files?.length}>{busy === 'upload' ? 'Importing…' : 'Import file'}</button>
      </form>
      {#if configured.length}
        <details>
          <summary>Bundled websites and files</summary>
          <fieldset disabled={!!busy}>
            <legend>Choose the pages to read</legend>
            <div class="source-options">
              {#each html as item (item.id)}
                <label class="check"><input type="checkbox" value={item.id} bind:group={selectedHTML} /><span>{item.label}</span></label>
              {/each}
            </div>
          </fieldset>
          <div class="actions">
            <button disabled={!!busy || !selectedHTML.length} on:click={() => ingest('html')}>{busy === 'html' ? 'Processing HTML…' : 'Process HTML'}</button>
            <button disabled={!!busy || !csv.length} on:click={() => ingest('csv')}>{busy === 'csv' ? 'Processing CSV…' : 'Import bundled CSVs'}</button>
          </div>
        </details>
      {/if}
    </section>
  </div>

  <section class="panel query" aria-labelledby="local-query-title">
    <div class="bar query-heading">
      <h2 id="local-query-title">Ask the graph</h2>
      <button disabled={!!busy} on:click={showExample}>Try comparison example</button>
    </div>
    <p>Find matching passages in your saved pages and files.</p>
    <form on:submit|preventDefault={search}>
      <label for="local-source">Source</label>
      <select id="local-source" bind:value={source} disabled={!!busy || !indexed.length}>
        <option value="">All saved sources</option>
        {#each indexed as item (item.id)}<option value={item.id}>{item.label}</option>{/each}
      </select>
      <label for="local-question">Question</label>
      <input id="local-question" type="search" maxlength="500" bind:value={question} placeholder="Which institute is organizing GATE 2027?" disabled={!!busy || !indexed.length} />
      <div class="actions">
        <button class="primary" disabled={!!busy || !question.trim() || !indexed.length}>{busy === 'search' ? 'Searching…' : 'Search excerpts'}</button>
        {#if source}<button type="button" disabled={!!busy || !question.trim()} on:click={saveQuestion}>Save question</button>{/if}
      </div>
      <small>Choose one source to save a question and check it when you compare versions.</small>
    </form>

    {#if !indexed.length && !busy}<p>Import a source to start searching.</p>{/if}

    {#if viewedSource}
      {@const item = viewedSource}
      <div class="source-header">
        <h3>{item.title}</h3>
        <p>Version {item.version} · {item.count} excerpts{item.saved_at ? ' · Saved ' + versionDate(item.saved_at) : ''}</p>
        {#if item.url}<a href={item.url} target="_blank" rel="noreferrer">Open original website</a>{/if}
        <div class="actions">
          <button aria-pressed={view === 'source'} disabled={!!busy} on:click={() => perform('browse', () => readSource(item))}>Read excerpts</button>
          <button aria-pressed={view === 'history'} disabled={!!busy} on:click={() => perform('history', () => readHistory(item))}>Compare versions</button>
          {#if item.url}<button disabled={!!busy} on:click={() => refreshWebsite(item)}>{busy === 'refresh' ? 'Refreshing…' : 'Refresh website'}</button>{/if}
        </div>
      </div>
      {#if savedQuestions.length}
        <details class="saved-questions">
          <summary>Saved questions · {savedQuestions.length}</summary>
          <ul>
            {#each savedQuestions as saved (saved.key)}
              <li><span>{saved.question}</span><button aria-label={`Remove question: ${saved.question}`} disabled={!!busy} on:click={() => removeQuestion(item, saved.key)}>Remove</button></li>
            {/each}
          </ul>
        </details>
      {/if}
    {/if}

    {#if view === 'example' && comparison}
      <SourceComparison report={comparison} {downloadText} />
    {:else if view === 'history' && viewedSource}
      {@const item = viewedSource}
      <div class="history" aria-live="polite">
        {#if versions.length < 2}
          <p>One version saved. {item.url ? 'Refresh the website' : 'Upload an updated file with the same name'} to save a new version when its content changes.</p>
        {:else}
          <form class="versions" on:submit|preventDefault={() => compare(item)}>
            <label>Earlier version
              <select bind:value={before} disabled={!!busy} on:change={() => comparison = null}>
                {#each versions as version}<option value={version.version} disabled={version.version >= after}>Version {version.version} · {versionDate(version.saved_at)}</option>{/each}
              </select>
            </label>
            <label>Later version
              <select bind:value={after} disabled={!!busy} on:change={() => comparison = null}>
                {#each versions as version}<option value={version.version} disabled={version.version <= before}>Version {version.version} · {versionDate(version.saved_at)}</option>{/each}
              </select>
            </label>
            <button class="primary" disabled={!!busy || before >= after}>See what changed</button>
          </form>
        {/if}
        {#if comparison}<SourceComparison report={comparison} {downloadText} />{/if}
      </div>
    {:else if matches}
      <div class="matches" aria-live="polite">
        <div class="bar result-heading">
          <h3>{view === 'source' ? 'Saved excerpts' : 'Search results'}</h3>
          {#if matches.length}<button on:click={saveExcerpts}>Save excerpts</button>{/if}
        </div>
        {#if view === 'search'}<p>{searchedQuestion}</p>{/if}
        {#each matches as match}
          <article>
            {#if view === 'search'}<strong>{match.title}</strong>{/if}
            {#if match.heading}<small>{match.heading}</small>{/if}
            <p>{match.text}</p>
            {#if match.url}<a href={match.url} target="_blank" rel="noreferrer">Open source</a>{:else}<small>{match.label} · excerpt {match.position}</small>{/if}
          </article>
        {:else}
          <p>No matching excerpts. Try another term or a different source.</p>
        {/each}
        {#if viewedSource && total > pageSize}
          {@const item = viewedSource}
          <div class="bar pager">
            <button disabled={!!busy || offset === 0} on:click={() => perform('browse', () => readSource(item, offset - pageSize))}>Previous</button>
            <small>{offset + 1}–{offset + matches.length} of {total}</small>
            <button disabled={!!busy || offset + pageSize >= total} on:click={() => perform('browse', () => readSource(item, offset + pageSize))}>Next</button>
          </div>
        {/if}
      </div>
    {/if}
  </section>
</div>

<style>
  .workspace { display: grid; grid-template-columns: minmax(230px, .88fr) minmax(0, 2.3fr); gap: 20px; align-items: start; }
  .library { display: grid; gap: 14px; min-width: 0; }
  .panel { min-width: 0; padding: 20px; border: 1px solid var(--line); border-radius: 4px; background: var(--surface); }
  h2 { font-size: 1.16rem; font-weight: 650; margin-bottom: 10px; }
  h3 { font-size: 1rem; font-weight: 650; }
  p, small, legend { color: var(--ink-muted); }
  p, label, legend, li { font-size: .9rem; }
  label, legend { font-weight: 550; }
  form { display: grid; gap: 8px; }
  .query form { margin: 12px 0; }
  .query-heading h2 { margin-bottom: 0; }
  .saved-questions li { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-top: 8px; }
  .file-form, details, .source-header { border-top: 1px solid var(--line); padding-top: 12px; margin-top: 12px; }
  .source-header p, .history p { margin: 5px 0; }
  .actions, .bar { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
  .actions { margin-top: 8px; }
  .bar { justify-content: space-between; }
  button { width: fit-content; padding: 8px 13px; border: 1px solid var(--line); border-radius: 5px; font-size: .86rem; font-weight: 600; background: white; }
  .primary { color: white; background: var(--blue); border-color: var(--blue); }
  button[aria-pressed='true']:not(.source-link) { background: var(--blue-soft); border-color: var(--blue); }
  button:disabled { opacity: .55; cursor: default; }
  input:not([type='checkbox']), select { width: 100%; padding: 8px 10px; border: 1px solid var(--line); border-radius: 5px; font-size: .9rem; }
  .source-options { display: grid; gap: 8px; margin-top: 8px; max-height: 168px; overflow-y: auto; }
  .check { display: flex; gap: 7px; align-items: flex-start; font-weight: 400; }
  .check input { margin-top: 4px; }
  .indexed { margin-top: 7px; max-height: 340px; overflow-y: auto; }
  .indexed li { padding: 8px 0; border-bottom: 1px solid var(--line); }
  .indexed small { display: block; }
  .source-link { padding: 0; border: 0; background: none; color: var(--blue); text-align: left; }
  .source-link:hover, .source-link[aria-pressed='true'] { text-decoration: underline; }
  .notice { margin: 0 0 14px; padding: 11px 14px; background: var(--surface); border: 1px solid var(--line); border-radius: 4px; }
  .error { color: #a02637; }
  .matches, .history { margin-top: 18px; }
  .result-heading { margin-bottom: 8px; }
  article { border-top: 1px solid var(--line); padding: 10px 0; }
  article p { color: var(--ink); margin: 5px 0; }
  article small { display: block; font-size: .8rem; }
  a { color: var(--blue); text-decoration: underline; font-size: .85rem; }
  .versions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
  span, li, article, .source-header { overflow-wrap: anywhere; }
  @media (max-width: 900px) { .workspace { grid-template-columns: 1fr; } }
  @media (max-width: 540px) { .versions { grid-template-columns: 1fr; } .panel { padding: 15px; } }
</style>
