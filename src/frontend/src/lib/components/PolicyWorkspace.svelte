<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { policyAPI, kinds, valueText, type Catalog, type Citation, type DecisionRecord, type Fixture, type Impact, type Lookup, type Manifest, type Profile, type Publication, type Scope, type State } from '../api/policy';
  import BudgetVerification from './BudgetVerification.svelte';
  import PolicyDecision from './PolicyDecision.svelte';
  import StatusBadge from './StatusBadge.svelte';
  export let startDemo = false;
  const tabs = ['Sources & revisions', 'Policy explorer', 'Eligibility', 'Change impact', 'Budget verification'];
  const dimensions: (keyof Scope)[] = ['institution', 'campus', 'program', 'intake', 'round'];
  let tab = tabs[0];
  let busy = false;
  let error = '';
  let notice = '';
  let showAdvanced = false;
  let catalog: Catalog | null = null;
  let state: State | null = null;
  let selectedFixture = 'vellore-75';
  let preview = '';
  let history: Publication[] = [];
  let historySource = '';
  let beforeRevision = '';
  let afterRevision = '';
  let historicManifest: Manifest | null = null;
  let scope: Scope = { institution: 'Synthetic University', campus: 'Vellore', program: 'BSc AI', intake: '2027', round: 'General' };
  let effectiveOn = '2027-06-01';
  let policies: Lookup[] = [];
  let question = 'What is the minimum score?';
  let answer: (Lookup & { needed?: string[] }) | null = null;
  let relationships: Record<string, unknown>[] = [];
  let sample = 'vellore-72';
  let applicant: Profile = { id: 'vellore-72', scope: { ...scope }, score: 72, documents: ['Transcript'], application_date: '2027-06-01' };
  let documents = 'Transcript';
  let decision: DecisionRecord | null = null;
  let selectedImpact = '';
  let impact: Impact | null = null;
  let selectedAffected = '';
  let citation: Citation | null = null;
  let observation: { html: string; source: string; revision: string; observed_at: string; content_hash: string } | null = null;
  let proof: Record<string, unknown> | null = null;
  let replay: { valid: boolean; reason?: string; guarantee?: string } | null = null;
  let publicSource = '';
  $: fixture = catalog?.fixtures.find(f => f.id === selectedFixture);
  $: sourceVersion = state?.sources.find(s => s.source === fixture?.source)?.version ?? 0;
  $: affected = impact?.affected?.find(a => a.profile.id === selectedAffected);

  async function guarded(action: () => Promise<void>) {
    busy = true; error = ''; notice = '';
    try { await action(); } catch (e) { error = e instanceof Error ? e.message : 'Policy request failed'; } finally { busy = false; }
  }
  async function refreshState() { state = await policyAPI.state(); }
  async function initialize() {
    await guarded(async () => { [catalog, state] = await Promise.all([policyAPI.catalog(), policyAPI.state()]); });
  }
  async function demo() {
    await guarded(async () => {
      const result = await policyAPI.demo(); await refreshState();
      impact = result.events[0]; selectedImpact = impact.id ?? ''; selectedAffected = impact.affected[0]?.profile.id ?? '';
      tab = 'Change impact'; notice = 'Example loaded. A Vellore applicant with 72% qualified before the cutoff rose. The Chennai rules stayed the same.';
    });
  }
  async function ingest() {
    await guarded(async () => {
      try { const result = await policyAPI.ingest(selectedFixture, sourceVersion); notice = result.job.status === 'published' ? 'Page version saved.' : `Page version: ${result.job.status.replaceAll('_', ' ')}`; }
      finally { await refreshState(); }
    });
  }
  async function refreshPublic() {
    await guarded(async () => {
      const source = catalog?.public_sources.find(s => s.id === publicSource);
      const version = state?.sources.find(s => s.source === source?.url)?.version ?? 0;
      try { await policyAPI.refresh(publicSource, version); } finally { await refreshState(); }
    });
  }
  async function loadHistory(source: string) {
    historySource = source; history = await policyAPI.history(source);
    beforeRevision = history[0]?.id ?? ''; afterRevision = history[history.length - 1]?.id ?? '';
  }
  async function compare() {
    await guarded(async () => {
      const before = history.find(h => h.id === beforeRevision), after = history.find(h => h.id === afterRevision);
      if (!before || !after) return;
      impact = await policyAPI.compare(before.after_manifest, after.after_manifest);
      selectedAffected = impact.affected[0]?.profile.id ?? ''; tab = 'Change impact';
    });
  }
  async function loadPolicies() {
    policies = await Promise.all(kinds.map(kind => policyAPI.query(scope, kind, effectiveOn, historicManifest)));
  }
  function selectSample() {
    const p = catalog?.profiles.find(p => p.id === sample);
    if (p) { applicant = { ...p, scope: { ...p.scope }, documents: [...p.documents] }; documents = p.documents.join('; '); }
  }
  async function evaluate() {
    await guarded(async () => { applicant = { ...applicant, documents: documents.split(';').map(d => d.trim()).filter(Boolean) }; decision = await policyAPI.evaluate(applicant); await refreshState(); });
  }
  async function inspect(item: Citation) {
    await guarded(async () => { citation = item; observation = await policyAPI.observation(item.observation); await tick(); document.querySelector('[aria-label="Policy evidence"]')?.scrollIntoView({ behavior: 'smooth', block: 'start' }); });
  }
  async function openProof(id: string) {
    await guarded(async () => { proof = await policyAPI.proof(id); replay = null; await tick(); document.querySelector('[aria-label="Decision proof"]')?.scrollIntoView({ behavior: 'smooth', block: 'start' }); });
  }
  async function replayProof() {
    if (!proof) return;
    await guarded(async () => { replay = await policyAPI.replay(String(proof?.id)); });
  }
  function chooseImpact() {
    impact = state?.impacts.find(i => i.id === selectedImpact) ?? null;
    selectedAffected = impact?.affected[0]?.profile.id ?? '';
  }
  function reasonLabel(reasons: unknown[]) {
    return reasons.map(item => {
      if (typeof item === 'string') return item.toLowerCase().replaceAll('_', ' ');
      const reason = item as { kind?: string; status?: string };
      return `${reason.kind?.toLowerCase().replaceAll('_', ' ') ?? 'Policy evidence'}${reason.status ? ` (previously ${reason.status.replaceAll('_', ' ')})` : ''}`;
    }).join(' · ');
  }
  onMount(async () => { await initialize(); if (startDemo && catalog) await demo(); });
</script>

<section class="workspace" aria-label="Policy Intelligence & Decision Verification" aria-busy={busy}>
  <div class="hero"><div><p class="eyebrow">SAMPLE ADMISSIONS CASE</p><h2 id="policy-title">Policy desk</h2><p>Load the guided demo to see fictitious admissions rules, applicants, and what happens when a cutoff changes.</p></div><button class="primary" aria-label="Run one-click synthetic demo" disabled={busy || !catalog} on:click={demo}>{busy ? 'Working…' : 'Load guided demo'}</button></div>
  <p class="meta">{state ? `${state.sources.length} policy pages in use` : 'Loading the enabled local research backend…'}</p>
  {#if error}<div class="error" role="alert">{error}<p>If a page fails to save, you can still use the last saved version. Refresh to see which version is in use.</p></div>{/if}
  {#if notice}<p class="notice" role="status">{notice}</p>{/if}
  <nav aria-label="Policy workspace views">{#each tabs.filter(name => showAdvanced || name !== 'Budget verification' || tab === name) as name}<button class:active={tab === name} aria-current={tab === name ? 'page' : undefined} on:click={() => tab = name}>{name}</button>{/each}<button aria-expanded={showAdvanced} on:click={() => showAdvanced = !showAdvanced}>{showAdvanced ? 'Fewer tools' : 'More tools'}</button><button on:click={() => guarded(refreshState)} disabled={busy}>Refresh workspace</button></nav>
  {#if catalog && state}
    {#if tab === 'Sources & revisions'}
      <h3>Add a page version</h3><p class="meta">Pick a sample page and save it to use its rules in the workspace. Open the page code to see what the app reads.</p>
      <div class="formline"><label>Sample page version<select bind:value={selectedFixture}>{#each catalog.fixtures as f}<option value={f.id}>{f.title} · {f.revision}</option>{/each}</select></label><button class="primary" disabled={busy} on:click={ingest}>Save page version</button><button disabled={busy} on:click={() => guarded(async () => { preview = (await policyAPI.fixture(selectedFixture)).html; })}>View page code</button></div>
      {#if fixture}<p class="meta">Page address: {fixture.source}</p>{/if}{#if preview}<details open><summary>Escaped source HTML</summary><pre>{preview}</pre></details>{/if}
      {#if catalog.public_sources.length}<div class="formline"><label>Configured public HTML source<select bind:value={publicSource}><option value="">Choose a source</option>{#each catalog.public_sources as item}<option value={item.id}>{item.id} · {item.url}</option>{/each}</select></label><button disabled={busy || !publicSource} on:click={refreshPublic}>Refresh public source</button></div>{:else}<p class="meta">The examples in this view are bundled with the app.</p>{/if}
      <h4>Pages currently in use</h4>{#if !state.sources.length}<p class="empty">No supporting policy evidence has been published. Run the synthetic demo or publish a bundled revision.</p>{:else}<p class="table-help" id="policy-pages-help">Revision is the page’s label (such as r2). Saved version counts how many versions of that page you’ve saved here. Open its history to compare two versions.</p><div class="scroll"><table aria-describedby="policy-pages-help"><thead><tr><th>Page address</th><th>Revision</th><th>Saved version</th><th>History</th></tr></thead><tbody>{#each state.sources as source}<tr><td>{source.source}</td><td>{source.revision}</td><td>{source.version}</td><td><button class="link" on:click={() => guarded(() => loadHistory(source.source))}>Inspect revisions</button></td></tr>{/each}</tbody></table></div>{/if}
      {#if history.length}<h4>Compare versions of {historySource}</h4><p class="meta">Pick an older and a newer copy to see which rules and applicant results changed.</p><div class="formline"><label>Before<select bind:value={beforeRevision}>{#each history as h}<option value={h.id}>{h.revision} · observed {h.observed_at}</option>{/each}</select></label><label>After<select bind:value={afterRevision}>{#each history as h}<option value={h.id}>{h.revision} · published {h.published_at}</option>{/each}</select></label><button on:click={compare} disabled={busy}>Compare selected revisions</button></div>
        <div class="buttons">{#each history as h}<button on:click={() => guarded(async () => { historicManifest = h.after_manifest; await loadPolicies(); tab = 'Policy explorer'; })}>Explore historical {h.revision}</button>{/each}</div>
        <details><summary>Unsupported extraction audit for stored revisions</summary>{#each history as h}{#each Object.values(h.units) as unit}{#each unit.issues ?? [] as issue}<p>{h.revision}: {issue}</p>{/each}{/each}{/each}</details>
      {/if}
      <details><summary>Import details</summary><p class="table-help" id="policy-import-help">Each row is an attempt to read a page. The table shows whether it worked, how much was read again, and what was reused from earlier checks.</p><div class="scroll"><table aria-describedby="policy-import-help"><thead><tr><th>Source</th><th>Outcome</th><th>Step</th><th>New checks / reused</th><th>Problems found</th></tr></thead><tbody>{#each [...state.jobs].sort((a,b) => b.started_at.localeCompare(a.started_at)) as job}<tr><td>{job.source}</td><td><StatusBadge status={job.status} /></td><td>{job.phase ?? '—'}</td><td>{job.extractor_calls ?? 0} / {job.cache_hits ?? 0}</td><td>{job.error_type ?? (job.unsupported_units ? `${job.unsupported_units} unsupported units; inspect revision audit` : '—')}</td></tr>{/each}</tbody></table></div></details>
    {:else if tab === 'Policy explorer'}
      <h3>Find the rules for this course</h3><p class="meta">{historicManifest ? 'Looking at saved older versions.' : 'Looking at the page versions currently in use.'} Choose the course and start year, then set the date you want the rules to apply to.</p>
      <div class="scope-grid">{#each dimensions as dimension}<label>{dimension}<input bind:value={scope[dimension]} /></label>{/each}<label>Policy effective on<input type="date" bind:value={effectiveOn} /></label></div>
      <div class="buttons"><button class="primary" disabled={busy} on:click={() => guarded(loadPolicies)}>Find matching rules</button>{#if historicManifest}<button on:click={() => { historicManifest = null; }}>Use current revisions</button>{/if}</div>
      <p class="meta">Ask about a score, deadline, fee, required document, or waiver. You can open the page text behind each answer.</p><div class="formline"><label>Policy question<input bind:value={question} /></label><button disabled={busy} on:click={() => guarded(async () => { answer = await policyAPI.ask(question, scope, effectiveOn, historicManifest); })}>Ask with citations</button></div>
      {#if answer}<div class="answer"><StatusBadge status={answer.status} /><p>{answer.explanation}</p>{#if answer.values}<p>{answer.values.map(valueText).join(' / ')}</p>{/if}{#if answer.needed}<p>Needed: {answer.needed.join(', ')}</p>{/if}{#each answer.citations ?? [] as item}<button class="link" on:click={() => inspect(item)}>Open answer citation · {item.revision} · {item.raw_value}</button>{/each}</div>{/if}
      {#if policies.length}<p class="meta"><strong>Supported</strong> means a saved page backs the answer. <strong>Conflict</strong> means the applicable pages disagree.</p>{/if}<div class="policy-grid">{#each policies as item}<article><div class="card-header"><h4>{item.kind.toLowerCase().replaceAll('_', ' ')}</h4><StatusBadge status={item.status} /></div>{#if item.values.length}{#each item.values as value}<p class="value">{valueText(value)}</p>{/each}{:else}<p class="empty">No applicable supporting evidence.</p>{/if}<p class="meta">{item.explanation}</p>{#each item.citations as cite}<div class="citation-actions"><button class="link" on:click={() => inspect(cite)}>{cite.raw_value} · {cite.revision} · open evidence</button><button class="link" on:click={() => guarded(async () => { relationships = await policyAPI.relationships(cite.claim.id); })}>View policy relationships</button></div>{/each}</article>{/each}</div>
      {#if relationships.length}<h4>Where this rule comes from</h4><p class="table-help" id="policy-links-help">Each row links the rule to the saved page and passage that back it. Current tells you whether that page version is in use.</p><div class="scroll"><table aria-describedby="policy-links-help"><thead><tr><th>Source</th><th>Revision</th><th>Evidence</th><th>Claim</th><th>Current</th></tr></thead><tbody>{#each relationships as edge}<tr><td>{String(edge.source)}</td><td>{String(edge.revision).slice(0,12)}</td><td>{String(edge.evidence).slice(0,12)}</td><td>{String(edge.claim).slice(0,12)}</td><td>{String(edge.current)}</td></tr>{/each}</tbody></table></div>{/if}
    {:else if tab === 'Eligibility'}
      <h3>Check a sample applicant</h3><p class="meta">Choose a fictional applicant, then change their score, date, or documents to see which rules they meet. The fee is shown for reference.</p>
      <label>Sample applicant<select bind:value={sample} on:change={selectSample}>{#each catalog.profiles as p}<option value={p.id}>{p.id} · {p.scope.campus} · {p.score}%</option>{/each}</select></label>
      <div class="scope-grid"><label>Applicant ID<input bind:value={applicant.id} /></label>{#each dimensions as dimension}<label>{dimension}<input bind:value={applicant.scope[dimension]} /></label>{/each}<label>Score (%)<input type="number" min="0" max="100" step="0.01" bind:value={applicant.score} /></label><label>Application date<input type="date" bind:value={applicant.application_date} /></label><label>Supplied documents (semicolon separated)<input bind:value={documents} /></label></div><button class="primary" disabled={busy} on:click={evaluate}>Evaluate synthetic applicant</button>
      {#if decision}<div class="decision-wrap"><PolicyDecision decision={decision.result} title="Evidence-backed evaluation" {inspect} {openProof} /></div>{/if}
      <h4>Saved sample applicants</h4><p class="table-help" id="policy-applicants-help">See each applicant’s campus and latest saved result.</p><div class="scroll"><table aria-describedby="policy-applicants-help"><thead><tr><th>Applicant</th><th>Campus</th><th>Current decision</th></tr></thead><tbody>{#each state.profiles as p}<tr><td>{p.id}</td><td>{p.profile.scope.campus}</td><td><StatusBadge status={p.decision?.result.decision ?? 'pending'} label={p.decision ? '' : 'Not evaluated'} /></td></tr>{/each}</tbody></table></div>
    {:else if tab === 'Change impact'}
      <h3>Who needs another check?</h3><p class="meta">See which applicants used a rule that changed and compare their old and new results.</p>
      <label>Published revision change<select bind:value={selectedImpact} on:change={chooseImpact}><option value="">Select a change event</option>{#each state.impacts.filter(i => i.profiles_evaluated > 0) as event}<option value={event.id}>{event.source} · {event.revision} · {event.profiles_evaluated} affected</option>{/each}</select></label>
      {#if impact}<div class="notice">{impact.profiles_evaluated} applicant{impact.profiles_evaluated === 1 ? '' : 's'} reevaluated. Unrelated applicants kept their previous decisions.</div>
        {#if impact.changes?.length}<p class="table-help" id="policy-changes-help">Compare the old and new rules for each campus and intake. A row can appear when its source changes, even if the value stays the same.</p><div class="scroll"><table aria-describedby="policy-changes-help"><thead><tr><th>Campus / intake</th><th>Rule</th><th>Before</th><th>After</th></tr></thead><tbody>{#each impact.changes as change}<tr><td>{change.scope.campus} · {change.scope.intake}</td><td>{change.kind.toLowerCase().replaceAll('_', ' ')}</td><td>{change.before.status}: {change.before.values.map(valueText).join(' / ')}</td><td>{change.after.status}: {change.after.values.map(valueText).join(' / ')}</td></tr>{/each}</tbody></table></div>{/if}
        <p class="table-help" id="policy-impact-help">These applicants were checked again because they used a rule in the update. Select a name to compare their results and the evidence behind them.</p><div class="scroll"><table aria-describedby="policy-impact-help"><thead><tr><th>Applicant</th><th>Old result</th><th>New result</th><th>Why checked again</th></tr></thead><tbody>{#each impact.affected as item}<tr><td><button class="link" on:click={() => selectedAffected = item.profile.id}>{item.profile.id}</button></td><td><StatusBadge status={item.before?.result.decision ?? 'pending'} label={item.before ? '' : 'No previous decision'} /></td><td><StatusBadge status={item.after.result.decision} /></td><td>{reasonLabel(item.reasons)}</td></tr>{/each}</tbody></table></div>
        {#if affected}<div class="comparison">{#if affected.before}<PolicyDecision title="Before the source edit" decision={affected.before.result} {inspect} {openProof} />{/if}<PolicyDecision title="After recomputation" decision={affected.after.result} {inspect} {openProof} /></div>{/if}
        <details><summary>Pinned old and new source manifests</summary><pre>{JSON.stringify({ before: impact.before_manifest, after: impact.after_manifest }, null, 2)}</pre></details>
      {:else}<p class="empty">No change selected. Run the one-click demo or compare a revision pair in Sources & revisions.</p>{/if}
    {:else if tab === 'Budget verification'}
      <BudgetVerification {catalog} savedRuns={state.runs} {inspect} {openProof} />
    {/if}
  {/if}
  {#if proof}<aside class="proof-view" aria-label="Decision proof"><div class="card-header"><h3>Replayable decision proof</h3><button on:click={() => { proof = null; replay = null; }}>Close proof</button></div><p>Decision: {String(proof.decision)} · decisive rules: {JSON.stringify(proof.decisive)}</p><p class="meta">Run the check again against the same saved pages and rules to see whether they still lead to this result.</p><button class="primary" disabled={busy} on:click={replayProof}>Replay independent checker</button>{#if replay}<p class="notice" role="status">{replay.valid ? 'Proof accepted' : 'Proof rejected'} · {replay.guarantee ?? replay.reason}</p>{/if}<details><summary>Complete immutable proof record</summary><pre>{JSON.stringify(proof, null, 2)}</pre></details></aside>{/if}
  {#if citation && observation}<aside class="citation" aria-label="Policy evidence"><div class="card-header"><h3>Exact policy evidence</h3><button on:click={() => { citation = null; observation = null; }}>Close policy evidence</button></div><p class="meta">{citation.source} · revision {citation.revision}</p><blockquote>{citation.raw_value}</blockquote><p>Effective from: {citation.claim.effective_from ?? 'Not specified in source'} · observed: {citation.observed_at}</p><p>Heading path: {citation.block.heading_path.join(' / ')}</p>{#if citation.block.table_caption}<p>Table caption: {citation.block.table_caption}</p>{/if}{#if citation.block.column_headers.length}<p>Column: {citation.block.column_headers.join(' / ')} · row: {citation.block.row_label}</p>{/if}<p>Text from the page: {citation.block.text}</p><p class="table-help" id="policy-quote-help">This table points to the exact words used for each part of the rule. The numbers mark the quote’s position in the text.</p><div class="scroll"><table aria-describedby="policy-quote-help"><thead><tr><th>Rule detail</th><th>Quote</th><th>Text location</th></tr></thead><tbody>{#each Object.entries(citation.evidence) as [name, span]}<tr><td>{name}</td><td>{span.quote}</td><td>{span.field} · {span.start}, {span.end}</td></tr>{/each}</tbody></table></div><details><summary>Immutable source HTML · {observation.content_hash.slice(0,16)}</summary><pre>{observation.html}</pre></details></aside>{/if}
</section>

<style>
  .citation-actions { display: flex; gap: 5px 14px; flex-wrap: wrap; }

  .workspace { color: var(--ink); min-width: 0; }
  .hero { display:flex; align-items:center; justify-content:space-between; gap:24px; margin-bottom:10px; }
  .hero p:not(.eyebrow) { color:var(--ink-muted); margin-top:8px; max-width:620px; }
  .eyebrow { font-size:.7rem; letter-spacing:.12em; color:#7890af; font-weight:650; margin-bottom:7px; }
  h2 { font-size:2rem; line-height:1.25; font-weight:650; letter-spacing:-.8px; }
  h3 { font-size:1.2rem; font-weight:650; margin:27px 0 7px; letter-spacing:-.25px; }
  h4 { font-size:1rem; font-weight:650; margin:23px 0 12px; }
  p { margin:.5rem 0; overflow-wrap:anywhere; } .meta { color:var(--ink-muted); font-size:.875rem; }
  nav { display:flex; flex-wrap:wrap; gap:5px; background-color:white; border:1px solid var(--line); padding:7px; border-radius:11px; margin:24px 0 26px; box-shadow:var(--shadow-sm); }
  nav button { font-size:.875rem; padding:.65rem .85rem; border:0; color:#6e7f97; background:transparent; }
  nav button:last-child { margin-left:auto; } nav .active { color:var(--blue); background:var(--blue-soft); font-weight:650; }
  button { border:1px solid var(--line); border-radius:8px; padding:.67rem .9rem; min-height:43px; font-size:.9375rem; font-weight:550; background-color:white; color:#4f6585; }
  button:hover { border-color:#adc0df; background:#f8faff; } button:disabled { opacity:.5; cursor:wait; }
  .primary { background:var(--blue); color:white; border-color:var(--blue); box-shadow:0 3px 8px #365cdd16; } .primary:hover { background:#294cc7; color:white; }
  button:focus-visible, input:focus-visible, select:focus-visible { outline:3px solid #b2c8ff; outline-offset:2px; }
  label { display:block; font-size:.875rem; color:#627690; font-weight:550; min-width:0; text-transform:capitalize; }
  input, select { display:block; width:100%; min-height:44px; padding:.65rem .8rem; font-size:.9375rem; font-weight:400; color:var(--ink); border:1px solid #dbe3ef; border-radius:7px; background-color:#fff; margin-top:7px; }
  .formline { display:flex; flex-wrap:wrap; gap:14px; align-items:end; margin:17px 0; padding:20px; background-color:white; border:1px solid var(--line); border-radius:11px; box-shadow:var(--shadow-sm); }
  .formline label { flex:1; min-width:14rem; } .scope-grid { display:grid; grid-template-columns:repeat(3,1fr); gap:18px; margin:17px 0; padding:22px; background-color:white; border:1px solid var(--line); border-radius:11px; }
  .buttons { display:flex; flex-wrap:wrap; gap:9px; margin:16px 0; }
  .scroll { overflow-x:auto; max-width:100%; background-color:white; border:1px solid var(--line); border-radius:10px; margin:14px 0; }
  table { width:100%; min-width:640px; border-collapse:collapse; font-size:.875rem; } th, td { padding:14px 16px; text-align:left; border-bottom:1px solid #edf1f7; max-width:27rem; overflow-wrap:anywhere; color:#556c88; vertical-align:top; }
  td:first-child { min-width:180px; } td .link { min-width:7rem; }
  th { background:#f8fafd; color:var(--ink-muted); font-weight:550; font-size:.875rem; white-space:nowrap; } tr:last-child td { border-bottom:none; } tbody tr:hover { background:#fbfcff; }
  .link { border:0; background:transparent; box-shadow:none; padding:3px 0; min-height:24px; color:var(--blue); font-size:.875rem; font-weight:500; text-align:left; overflow-wrap:anywhere; text-decoration:none; } .link:hover { background:transparent; text-decoration:underline; }
  details { border:1px solid var(--line); border-radius:9px; background-color:white; padding:15px 18px; margin:16px 0; } summary { cursor:pointer; color:#587499; font-size:.875rem; font-weight:550; }
  pre { font-size:.8125rem; color:#5d7390; white-space:pre-wrap; overflow-wrap:anywhere; max-height:28rem; overflow:auto; margin-top:14px; line-height:1.7; }
  .notice, .answer { border:1px solid #cee7de; border-left:3px solid #50a88c; background:#f1faf5; border-radius:8px; padding:15px 18px; color:#36745e; margin:18px 0; font-size:.9375rem; }
  .error { background:var(--rose-soft); border:1px solid #f2d3dd; border-left:3px solid var(--rose); border-radius:8px; color:#9e405b; padding:16px 18px; margin:18px 0; } .error p { font-size:.875rem; }
  .empty { background:#fafcfe; border:1px dashed #d3deed; color:#7489a4; padding:19px; border-radius:8px; font-size:.9375rem; }
  .policy-grid { display:grid; grid-template-columns:1fr 1fr; gap:18px; margin-top:24px; } article { border:1px solid var(--line); background-color:white; padding:22px; border-radius:12px; box-shadow:var(--shadow-sm); }
  .card-header { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px; } .card-header h4 { font-size:.875rem; text-transform:capitalize; color:#657a98; letter-spacing:.025em; margin:0; } .value { font-size:1.55rem; font-weight:600; color:#2f4869; margin:20px 0 12px; letter-spacing:-.35px; }
  .comparison { display:grid; grid-template-columns:1fr 1fr; gap:18px; margin:24px 0; } .comparison > :global(*) { min-width:0; } .decision-wrap { max-width:760px; margin:24px 0; }
  aside { border:1px solid #c8d9f0; background-color:white; box-shadow:var(--shadow); border-radius:12px; padding:25px; margin-top:28px; scroll-margin-top:24px; } aside h3 { margin:0; } blockquote { border-left:3px solid #7e9fe5; background:#f5f8ff; border-radius:0 8px 8px 0; padding:17px 20px; font-size:1.6rem; font-weight:600; color:#365d98; margin:20px 0; }
  @media(max-width:950px) { .hero { align-items:start; flex-direction:column; gap:16px; } .scope-grid { grid-template-columns:1fr 1fr; } }
  @media(max-width:650px) { .scope-grid, .comparison, .policy-grid { grid-template-columns:1fr; } .formline { padding:15px; } .formline label { min-width:100%; } nav button { padding:9px; font-size:.8125rem; } nav button:last-child { margin-left:0; } aside { padding:18px; } }

</style>
