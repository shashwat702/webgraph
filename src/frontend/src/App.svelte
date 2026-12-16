<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { Network, Database, BookOpen, FileSearch, Menu, ChevronRight } from 'lucide-svelte';
  import { appState } from './lib/stores/appState';
  import { healthCheck } from './lib/api/client';
  import QueryForm from './lib/components/QueryForm.svelte';
  import CSVProcessor from './lib/components/CSVProcessor.svelte';
  import HTMLProcessor from './lib/components/HTMLProcessor.svelte';
  import ResponseDisplay from './lib/components/ResponseDisplay.svelte';
  import LoadingSpinner from './lib/components/LoadingSpinner.svelte';
  import DriftWorkspace from './lib/components/DriftWorkspace.svelte';
  import LocalDataWorkspace from './lib/components/LocalDataWorkspace.svelte';
  import ResearchResults from './lib/components/ResearchResults.svelte';
  type Page = 'drift' | 'legacy' | 'notes';
  let page: Page = 'legacy';
  let menuOpen = false;
  let apiReady = false;
  let hostedData = false;
  let resultsElement: HTMLElement;
  const sections = [
    { id: 'legacy', label: 'Data & graph', icon: Database },
    { id: 'drift', label: 'Web extraction audit', icon: FileSearch },
    { id: 'notes', label: 'Research notes', icon: BookOpen }
  ] as const;
  $: pageTitle = sections.find(item => item.id === page)?.label ?? 'Data & graph';
  function navigate(next: Page) { page = next; menuOpen = false; window.scrollTo({ top: 0 }); }
  onMount(async () => {
    document.documentElement.classList.remove('dark');
    const health = await healthCheck();
    apiReady = health.status === 'success';
    appState.update(s => ({ ...s, neo4jConnected: !!health.data?.neo4j_connected }));
  });
  $: if (page === 'legacy' && hostedData && ($appState.response || $appState.error)) scrollToResults();
  async function scrollToResults() { await tick(); resultsElement?.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
</script>

<svelte:head><title>WebToGraph</title><meta name="description" content="Import pages and files, search their contents, and check the original sources." /></svelte:head>
<a class="skip-link" href="#main-content">Skip to workspace</a>
<div class="app-shell">
  <aside class:open={menuOpen} class="sidebar" aria-label="Main sidebar">
    <button class="wordmark" on:click={() => navigate('legacy')} aria-label="WebToGraph home"><Network size={19} /><strong>WebToGraph</strong></button>
    <nav aria-label="Main navigation">{#each sections as item}<button class:current={page === item.id} aria-current={page === item.id ? 'page' : undefined} on:click={() => navigate(item.id)}><svelte:component this={item.icon} size={19} strokeWidth={1.7} /><span>{item.label}</span></button>{/each}</nav>
  </aside>
  {#if menuOpen}<button class="mobile-backdrop" aria-label="Close navigation" on:click={() => menuOpen = false}></button>{/if}
  <div class="main-shell">
    <header class="topbar"><div class="breadcrumb"><button class="menu-button" aria-label="Toggle navigation" aria-expanded={menuOpen} on:click={() => menuOpen = !menuOpen}><Menu size={21} /></button><span class="workspace-label">Workspace</span><ChevronRight size={14} /><strong>{pageTitle}</strong></div><span class:ready={apiReady} class="connection"><span></span>{apiReady ? ($appState.neo4jConnected ? 'Neo4j connected' : 'App running') : 'Backend offline'}</span></header>
    <main id="main-content">
      {#if page === 'drift'}
        <DriftWorkspace />
      {:else if page === 'legacy'}
        <div class="page-heading"><h1>Data & graph</h1><p>Save pages and files, search their contents, and see what changes over time.</p></div>
        <div class="data-mode" role="group" aria-label="Data processing mode">
          <button aria-pressed={!hostedData} on:click={() => hostedData = false}>Local sources</button>
          <button aria-pressed={hostedData} on:click={() => hostedData = true}>Hosted model</button>
        </div>
        {#if hostedData}
          <p class="hosted-note">Uses the Hugging Face model and Neo4j connection you set up for hosted processing.</p>
          <section class="legacy-section"><div class="section-heading"><h2>Bring in your data</h2><span>Original ingestion services</span></div><div class="legacy-grid"><CSVProcessor /><HTMLProcessor /></div></section>
          <section class="legacy-section"><div class="section-heading"><h2>Ask the graph</h2><span>Existing model-backed QA</span></div><div class="legacy-query"><QueryForm /></div></section>
          <section bind:this={resultsElement}>{#if $appState.isLoading}<LoadingSpinner />{/if}{#if $appState.error}<ResponseDisplay type="error" content={$appState.error} />{/if}{#if $appState.response && !$appState.isLoading}<ResponseDisplay type="success" content={$appState.response} />{/if}</section>
        {:else}
          <LocalDataWorkspace />
        {/if}
      {:else}
        <div class="page-heading"><h1>Research notes</h1></div>
        <ResearchResults />
        <div class="notes-grid">
          <article><Database size={23} /><h2>Local sources</h2><p>Neo4j stores the passages read from each source. Search shows matches from the latest saved version and links back to the page.</p></article>
          <article><BookOpen size={23} /><h2>Comparing versions</h2><p>A refresh saves a new version when the title, headings, or passages change. The comparison shows added and removed passages from two saved copies.</p></article>
          <article><FileSearch size={23} /><h2>Web extraction audit</h2><p>Inspect the outcome and evidence from your latest source check. The Riverbend example shows how a column swap can make an extraction rule read the wrong fee.</p><p>Method and results are in <code>docs/SEMANTIC_DRIFT.md</code>.</p></article>
        </div>
      {/if}
    </main>
  </div>
</div>

<style>
  .app-shell { min-height: 100vh; }
  .sidebar { width: 216px; position: fixed; inset: 0 auto 0 0; z-index: 40; padding: 22px 14px; background: #232f29; color: #dce3d9; }
  .wordmark { display: flex; align-items: center; gap: 10px; color: #fffcf5; padding: 5px 9px 19px; margin-bottom: 14px; width: 100%; border-bottom: 1px solid #4b584e; text-align: left; }
  .wordmark strong { font-size: 1.1rem; }
  nav { display: grid; gap: 3px; }
  nav button { display: flex; align-items: center; gap: 10px; border-left: 2px solid transparent; padding: 9px 10px; text-align: left; font-size: .9rem; }
  nav button:hover { background: #34443a; }
  nav button.current { background: #3c4d42; border-left-color: #b8cda9; color: #fff; }
  .main-shell { margin-left: 216px; }
  .topbar { min-height: 51px; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 8px 26px; border-bottom: 1px solid var(--line); background: var(--surface); }
  .breadcrumb, .connection { display: flex; align-items: center; gap: 8px; font-size: .82rem; color: var(--ink-muted); }
  .breadcrumb strong { color: var(--ink); }
  .connection > span { width: 7px; height: 7px; border-radius: 50%; background: #a66853; }
  .connection.ready > span { background: #47754b; }
  main { max-width: 1380px; margin: auto; padding: 27px 30px 42px; min-width: 0; }
  .page-heading { margin-bottom: 16px; }
  h1 { font-family: Georgia, serif; font-size: 2.15rem; line-height: 1.12; font-weight: 600; }
  .page-heading p { color: var(--ink-muted); margin-top: 7px; }
  .data-mode { display: flex; gap: 8px; margin-bottom: 15px; border-bottom: 1px solid var(--line); }
  .data-mode button { padding: 8px 10px; color: var(--ink-muted); border-bottom: 2px solid transparent; font-size: .88rem; }
  .data-mode button[aria-pressed='true'] { color: var(--blue); border-bottom-color: var(--blue); font-weight: 650; }
  .legacy-section { margin: 22px 0; }
  .hosted-note { color: var(--ink-muted); font-size: .9rem; }
  .section-heading { margin-bottom: 10px; }
  .section-heading h2, article h2 { font-size: 1.12rem; font-weight: 650; }
  .section-heading span, article p { color: var(--ink-muted); font-size: .9rem; }
  .legacy-grid, .notes-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
  .legacy-query, article { min-width: 0; border: 1px solid var(--line); border-radius: 4px; padding: 18px; background: var(--surface); }
  article h2 { margin: 9px 0; }
  article p { margin-top: 8px; }
  code { overflow-wrap: anywhere; }
  .menu-button, .mobile-backdrop { display: none; }
  .skip-link { position: fixed; top: -80px; left: 15px; z-index: 60; padding: 10px; background: var(--surface); }
  .skip-link:focus { top: 10px; }
  @media (max-width: 800px) {
    .sidebar { visibility: hidden; transform: translateX(-100%); }
    .sidebar.open { visibility: visible; transform: none; }
    .main-shell { margin-left: 0; }
    .menu-button, .mobile-backdrop { display: block; }
    .mobile-backdrop { position: fixed; inset: 0; z-index: 30; background: #20272060; }
    .topbar { padding-inline: 14px; }
    .workspace-label { display: none; }
    main { padding: 19px 14px 32px; }
    .legacy-grid, .notes-grid { grid-template-columns: 1fr; }
  }
</style>
