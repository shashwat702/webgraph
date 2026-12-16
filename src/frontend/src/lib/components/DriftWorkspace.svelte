<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { ArrowRight, FileSearch } from 'lucide-svelte';
  import StatusBadge from './StatusBadge.svelte';
  import LatestSourceAudit from './LatestSourceAudit.svelte';
  import { latestAudit } from '$lib/stores/sourceAudit';
  import { amountText, driftAPI, fieldName } from '../api/drift';
  import type { Edge, EvidencePreview, History, Lookup, Probe, Revision, Snapshot } from '../api/drift';

  let catalog: Snapshot[] = [];
  let history: History[] = [];
  let revision: Revision | null = null;
  let preview: EvidencePreview | null = null;
  let previewPanel: HTMLElement;
  let lookup: Lookup | null = null;
  let entity = 'B.Tech CSE';
  let predicate = 'APPLICATION_FEE';
  let backend = '';
  let error = '';
  let busy = false;
  let selectedTest: Probe | null = null;
  let selectedTestGroup = '';
  let testResult: HTMLElement;
  $: next = catalog.find(item => !history.some(entry => entry.revision === item.revision));
  $: corrected = revision?.edges.filter(edge => edge.change === 'corrected').length ?? 0;
  $: reviewCount = revision?.edges.filter(edge => edge.status === 'review').length ?? 0;
  $: positionalReorder = selectedTestGroup === 'Positional rule' &&
    (selectedTest?.name === 'Move complete columns' || selectedTest?.name === 'Move complete label/value pairs');

  async function action(fn: () => Promise<void>) {
    busy = true;
    error = '';
    try { await fn(); }
    catch (cause) { error = cause instanceof Error ? cause.message : 'Unable to load audit'; }
    finally { busy = false; }
  }

  onMount(() => {
    void action(async () => {
      const settings = await driftAPI.catalog();
      catalog = settings.snapshots;
      backend = settings.backend;
      history = await driftAPI.history(catalog[0].source);
      if (history.length) show(await driftAPI.revision(history[0].id));
    });
  });

  function show(result: Revision) {
    revision = result;
    preview = null;
    selectedTest = null;
    lookup = null;
  }

  async function inspect(edge: Edge | null, baseline = false) {
    if (!revision) return;
    const id = revision.id;
    await action(async () => {
      preview = await driftAPI.snapshot(id, edge, baseline);
      await tick();
      previewPanel?.focus();
      previewPanel?.scrollIntoView({ block: 'start' });
    });
  }

  async function ingest(snapshot: Snapshot) {
    await action(async () => {
      history = await driftAPI.history(snapshot.source);
      show(await driftAPI.ingest(snapshot.id, history[0]?.version ?? 0));
      history = await driftAPI.history(snapshot.source);
    });
  }

  async function selectProbe(test: Probe, group: string) {
    selectedTest = test;
    selectedTestGroup = group;
    await tick();
    testResult?.scrollIntoView({ block: 'nearest' });
  }

  async function ask() {
    const observed = revision;
    if (!observed) return;
    await action(async () => {
      lookup = await driftAPI.lookup(observed.source, observed.revision, entity, predicate);
    });
  }

  function safeDocument(content: string) {
    return `<!doctype html><html><head><meta charset="utf-8">
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
      <style>
        body { font: 15px/1.55 system-ui, sans-serif; margin: 18px; color: #203552; }
        h1 { font-size: 1.1rem; } h2 { font-size: 1rem; width: fit-content; }
        table { border-collapse: collapse; min-width: 380px; margin: 12px 0; }
        th, td { border: 1px solid #cdd8e6; text-align: left; padding: 8px; }
        caption { text-align: left; padding-bottom: 8px; }
        .mark-record { background: #eef2ff; }
        .mark-heading { background: #fff0c9; outline: 2px solid #dca748; }
        .mark-entity, .mark-field { background: #dbe8ff; }
        .mark-value { background: #c4f0df; outline: 2px solid #409d83; }
      </style></head><body>${content}</body></html>`;
  }
</script>

<section class="workspace" aria-label="Web extraction audit" aria-busy={busy}>
  <header class="intro">
    <div><h1>Web extraction audit</h1>
      <p>Inspect the evidence behind your latest source operation.</p></div>
  </header>

  <LatestSourceAudit />
  <details class="demo" open={!$latestAudit}>
    <summary>Riverbend admissions fees · worked example</summary>
    <p>These three saved pages show how a layout change can attach the right number to the wrong fee. Follow the B.Tech CSE application fee through each revision.</p>
  {#if error}<p class="error" role="alert">{error}</p>{/if}
  {#if catalog.length}
    <section class="card steps" aria-label="Bundled revisions">
      <div><h2>Test the three revisions</h2><p>First find ₹1,200 under Application fee. Swap the columns and the old rule picks ₹3,500 from Counselling fee. Remove the application heading and the audit sends that fee for review. Click either amount to inspect the cell it came from.</p></div>
      {#if backend}<small>Audit storage · {backend === 'neo4j' ? 'Neo4j' : 'In memory'}</small>{/if}
      <div class="actions">
        {#each catalog as item}
          {@const saved = history.find(entry => entry.revision === item.revision)}
          <button class:primary={next?.id === item.id} aria-pressed={revision?.revision === item.revision}
            disabled={busy || (!saved && next?.id !== item.id)}
            on:click={() => saved ? action(async () => show(await driftAPI.revision(saved.id))) : ingest(item)}>
            {item.title}{#if next?.id === item.id}<ArrowRight size={15} />{/if}
          </button>
        {/each}
      </div>
    </section>
  {/if}

  {#if revision}
    <div class="results-title">
      <div><h2>{revision.title}</h2><p>Revision {revision.revision} · {revision.family}</p></div>
      <button disabled={busy} on:click={() => inspect(null)}>Open original snapshot</button>
    </div>
    <div class="tallies">
      <div><strong>{revision.verified.length}</strong><span>Fees checked</span></div>
      <div><strong>{corrected}</strong><span>Wrong fees corrected</span></div>
      <div><strong>{reviewCount}</strong><span>Need review</span></div>
    </div>
    <p class="table-help" id="audit-fees-help">Each row is one fee for one program. Compare the amount picked by column order with the amount backed by the page’s labels. Click an amount to see where it came from.</p>
    <div class="table-frame">
      <table aria-describedby="audit-fees-help">
        <thead><tr><th>Program / field</th><th>Read by column order</th><th>Checked against page</th><th>Outcome</th></tr></thead>
        <tbody>
          {#each revision.edges as edge}
            <tr>
              <th scope="row"><strong>{edge.entity}</strong><span>{fieldName(edge.predicate)}</span></th>
              <td>
                {#if edge.baseline}
                  <button class="link" disabled={busy} on:click={() => inspect(edge, true)}>{edge.baseline.raw}</button>
                  <span>From {edge.baseline.evidence.field.quote || 'an unlabeled field'}</span>
                {:else}<span>No candidate</span>{/if}
              </td>
              <td>
                {#if edge.claim}
                  <button class="link verified" aria-label={`Inspect verified ${edge.entity} ${fieldName(edge.predicate)}`}
                    disabled={busy} on:click={() => inspect(edge)}>{edge.claim.raw}</button>
                  <span>From {edge.claim.evidence.field.quote}</span>
                {:else}<span>{edge.status === 'removed' ? 'Removed' : 'Withheld'}</span>{/if}
              </td>
              <td>
                <StatusBadge status={edge.status === 'verified' ? 'supported' : edge.status}
                  label={edge.change === 'corrected' ? 'Wrong edge prevented' : edge.status === 'review' ? 'Needs review' : edge.change[0].toUpperCase() + edge.change.slice(1)} />
                {#if edge.reason}<span>{edge.reason}</span>{/if}
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>

    {#if preview}
      <section class="card preview" bind:this={previewPanel} tabindex="-1" aria-label="Snapshot evidence">
        <div class="results-title"><div><h2>Original snapshot</h2><p>{preview.source} · {preview.revision}</p></div>
          <button on:click={() => preview = null}>Close snapshot</button></div>
        {#if Object.keys(preview.evidence).length}<p>The highlights show the program, fee label, and amount that were read.</p>{/if}
        <iframe title="Inert original snapshot with evidence highlights" sandbox="" srcdoc={safeDocument(preview.preview)}></iframe>
        {#if Object.keys(preview.evidence).length}
          <dl class="locations">
            {#each Object.entries(preview.evidence) as [role, ref]}
              <div><dt>{role}</dt><dd>{ref.quote || '(blank)'}<small>Line {ref.line}, column {ref.column + 1} · {ref.path}</small></dd></div>
            {/each}
          </dl>
        {/if}
        <details><summary>View original HTML source</summary><pre>{preview.html}</pre></details>
      </section>
    {/if}

    <div class="audit-grid">
      <details class="card" aria-label="Transformation checks">
        <summary>How the page was checked</summary>
        <p>These tests edit a copy of the page. A pass means the app found the expected fee or correctly asked for review.</p>
        {#each revision.reports as report}
          <details open={report.predicate === 'APPLICATION_FEE'}>
            <summary>{fieldName(report.predicate)} <StatusBadge status={report.status === 'review' ? 'review' : 'supported'} label={report.status} /></summary>
            {#if report.reasons.length}
              <ul>{#each report.reasons as reason}<li>{reason}</li>{/each}</ul>
            {/if}
            {#each [{ label: 'Positional rule', tests: report.baseline_tests }, { label: 'Installed rule', tests: report.installed_tests },
              ...report.candidates.map((candidate, i) => ({label: `Candidate ${i + 1}`, tests: candidate.tests }))] as group}
              {#if group.tests.length}
                <h3>{group.label}</h3>
                <div class="probes">
                  {#each group.tests as test}
                    <button aria-pressed={selectedTest === test} on:click={() => selectProbe(test, group.label)}>
                      <span>{test.name}</span><StatusBadge status={test.passed ? 'supported' : 'failed'} label={test.passed ? 'Pass' : 'Fail'} />
                    </button>
                  {/each}
                </div>
              {/if}
            {/each}
            {#if report.candidates.length}
              <h3>Repair trials</h3>
              {#each report.candidates as candidate, i}
                <p>Candidate {i + 1}: {candidate.passed ? 'passed' : 'withheld'}{candidate.reasons.length ? ' · ' + candidate.reasons.join(' · ') : ''}</p>
                {#each candidate.development ?? [] as example}
                  <small>{example.snapshot} · {example.passed ? 'development check passed' : 'development check failed'}</small>
                {/each}
              {/each}
            {/if}
          </details>
        {/each}
        {#if selectedTest}
          <div class="test-result" class:failed={!selectedTest.passed} role="status" bind:this={testResult}>
            <h3>{selectedTestGroup} · {selectedTest.name}</h3>
            {#if positionalReorder}<p>Moving a label with its value should leave the relationship unchanged.</p>{/if}
            {#each selectedTest.mismatches as other}
              <p>{other.entity}, {fieldName(other.predicate)}. {positionalReorder ? 'Before the test' : 'Expected'}
                {other.expected ? amountText(...other.expected) : 'no edge'}.
                {positionalReorder ? 'After the test' : 'Extracted'} {other.actual ? amountText(...other.actual) : 'no edge'}.</p>
            {/each}
            {#each selectedTest.issues as issue}<p>{issue}</p>{/each}
            {#if selectedTest.passed}<p>{selectedTest.requires_review ? 'The missing label triggered the expected review.' : 'The extracted edges match the expected result.'}</p>{/if}
          </div>
        {/if}
      </details>
      <section class="card lookup" aria-label="Source-grounded lookup">
        <div class="lookup-title"><FileSearch size={20} /><h2>Ask this revision</h2></div>
        <p>Choose a program and fee type to see what the selected page version supports.</p>
        <form on:submit|preventDefault={ask}>
          <label>Program<input bind:value={entity} maxlength="120" required /></label>
          <label>Field<select bind:value={predicate}>
            <option value="APPLICATION_FEE">Application fee</option>
            <option value="COUNSELLING_FEE">Counselling fee</option>
          </select></label>
          <button class="primary" disabled={busy || !entity.trim()}>Look up verified fee</button>
        </form>
        {#if lookup}
          <div class="answer" role="status">
            {#if lookup.claim}<strong>{lookup.claim.raw}</strong><p>{lookup.claim.scope} · {lookup.revision}</p>
              <button class="link verified" disabled={busy} on:click={() => inspect(revision?.edges.find(e => e.claim?.entity === lookup?.claim?.entity && e.predicate === lookup?.claim?.predicate && e.scope === lookup?.claim?.scope) ?? null)}>Inspect lookup evidence</button>
            {:else}<strong>{lookup.status === 'review' ? 'Needs review' : 'No verified fee'}</strong><p>{lookup.reason}</p>{/if}
          </div>
        {/if}
        <details><summary>Technical details for the fee rules</summary><pre>{JSON.stringify(revision.rules, null, 2)}</pre></details>
      </section>
    </div>
  {:else if !busy && catalog.length}
    <p class="empty">No revision audited yet. Load the original fee table to begin.</p>
  {/if}
  </details>
</section>

<style>
  .workspace { color:var(--ink); }
  .demo { padding: 14px 16px; }
  .demo > summary { font-size: 1rem; }
  .demo > p { margin: 8px 0 14px; }
  .intro,.results-title { display:flex; justify-content:space-between; align-items:center; gap:14px; flex-wrap:wrap; }
  .intro { margin-bottom:24px; }
  h1 { font-size:2rem; font-weight:650; letter-spacing:-.035em; }
  h2 { font-size:1.16rem; font-weight:650; }
  h3 { font-size:.92rem; font-weight:650; margin-top:14px; }
  p { color:var(--ink-muted); font-size:.9rem; }
  .intro p { margin-top:5px; }
  .card,.table-frame,.tallies>div { padding:18px; background:white; border:1px solid var(--line); border-radius:12px; min-width:0; }
  .steps { background:var(--surface-soft); margin-bottom:16px; }
  .actions,.tallies { display:flex; gap:9px; flex-wrap:wrap; margin-top:14px; }
  button { display:inline-flex; align-items:center; gap:7px; border:1px solid var(--line); border-radius:8px; background:white; padding:.6rem .8rem; min-height:40px; color:#425a7a; font-size:.88rem; text-align:left; }
  button:hover { border-color:#a7bee1; }
  button:disabled { opacity:.55; cursor:default; }
  button[aria-pressed="true"] { background:var(--blue-soft); color:var(--blue); border-color:#a9bdf3; }
  .primary { background:var(--blue); border-color:var(--blue); color:white; }
  .tallies { margin-bottom:16px; }
  .tallies>div { min-width:148px; flex:1; padding:12px 16px; }
  .tallies strong { display:block; font-size:1.4rem; font-weight:650; }
  .tallies span { color:var(--ink-muted); font-size:.82rem; }
  .table-frame { overflow-x:auto; padding:0; margin-bottom:20px; }
  table { width:100%; min-width:620px; border-collapse:collapse; font-size:.9rem; }
  th,td { text-align:left; vertical-align:top; padding:.85rem 1rem; border-bottom:1px solid var(--line); }
  thead th { background:#f6f8fc; font-weight:600; }
  tbody tr:last-child>* { border-bottom:0; }
  tbody :is(td,th)>span { display:block; font-size:.79rem; font-weight:450; color:var(--ink-muted); margin-top:5px; }
  tbody th { font-weight:550; }
  .link { padding:0; min-height:0; background:transparent; border:0; color:var(--blue); text-decoration:underline; text-underline-offset:3px; }
  .verified { color:#167660; }
  .audit-grid { display:grid; grid-template-columns:minmax(0,1.3fr) minmax(0,1fr); gap:16px; align-items:start; }
  .lookup-title { display:flex; gap:8px; align-items:center; color:#2e608d; }
  form { display:grid; justify-items:start; gap:10px; margin-top:16px; }
  label { width:100%; font-size:.83rem; color:var(--ink-muted); }
  input,select { width:100%; margin-top:4px; background-color:white; color:var(--ink); padding:.6rem; border:1px solid var(--line); border-radius:7px; }
  .answer,.test-result { border-left:3px solid #499c8b; background:#f0f9f6; border-radius:6px; padding:12px; margin-top:12px; }
  .test-result.failed { border-left-color:var(--rose); background:var(--rose-soft); }
  .test-result h3 { margin-top:0; }
  details { margin-top:12px; padding:8px 10px; border:1px solid var(--line); border-radius:8px; }
  summary { cursor:pointer; font-size:.87rem; font-weight:600; }
  details p,details li,details small { font-size:.82rem; color:var(--ink-muted); }
  details small { display:block; }
  details ul { list-style:disc; padding-left:18px; }
  .probes { display:grid; grid-template-columns:1fr 1fr; gap:5px; margin-top:8px; }
  .probes button { justify-content:space-between; min-width:0; font-size:.78rem; padding:.32rem .5rem; }
  .preview { margin-bottom:18px; scroll-margin-top:12px; }
  iframe { width:100%; height:270px; border:1px solid var(--line); border-radius:8px; margin-top:10px; }
  .locations { display:grid; gap:6px; margin-top:8px; }
  .locations div { display:grid; grid-template-columns:5rem 1fr; gap:8px; font-size:.84rem; }
  dt { text-transform:capitalize; font-weight:600; }
  dd small { display:block; color:var(--ink-muted); }
  pre { white-space:pre-wrap; overflow-wrap:anywhere; max-height:17rem; overflow:auto; font-size:.78rem; padding:8px 0; }
  .error,.empty { padding:14px; border-radius:8px; margin:10px 0; background:#f7e9ed; color:#822d49; }
  .empty { background:#eef3fa; color:var(--ink-muted); }
  @media(max-width:980px) { .audit-grid { grid-template-columns:1fr; } }
  @media(max-width:460px) { .probes { grid-template-columns:1fr; } }
</style>
