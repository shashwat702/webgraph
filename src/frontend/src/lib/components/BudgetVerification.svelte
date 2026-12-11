<script lang="ts">
  import { policyAPI, type Catalog, type Citation, type Decision, type Manifest, type Run, type RunSummary } from '../api/policy';
  import PolicyDecision from './PolicyDecision.svelte';
  import StatusBadge from './StatusBadge.svelte';
  export let catalog: Catalog;
  export let savedRuns: RunSummary[] = [];
  export let inspect: (citation: Citation) => void;
  export let openProof: (id: string) => void;
  let scenario = 'shared-impact';
  let budget = 1;
  let cohort = 'scenario';
  let strategy = 'adaptive';
  let busy = false;
  let error = '';
  let run: Run | null = null;
  let manifest: Manifest = {};
  let selected: Decision | null = null;
  let restore = '';
  let caseFilter = 'all';
  let auditMessage = '';
  $: workload = catalog.scenarios.find(s => s.id === scenario);
  $: shownCases = run?.cases.filter(c => caseFilter === 'all' || (caseFilter === 'pending' ? c.decision === 'needs_review' : c.decision !== 'needs_review')) ?? [];
  async function action(fn: () => Promise<void>) {
    busy = true; error = '';
    try { await fn(); } catch (e) { error = e instanceof Error ? e.message : 'Verification failed'; } finally { busy = false; }
  }
  async function create() {
    await action(async () => { run = await policyAPI.createRun(scenario, budget, strategy, cohort); selected = null; manifest = (await policyAPI.run(run.id)).pin.manifest; });
  }
  async function step(all = false) {
    if (!run) return;
    await action(async () => { run = await (all ? policyAPI.resume(run!.id) : policyAPI.step(run!.id)); if (selected) selected = run.cases.find(c => c.profile_id === selected?.profile_id) ?? null; });
  }
  async function load() {
    if (!restore) return;
    await action(async () => { const result = await policyAPI.run(restore); run = result.run; manifest = result.pin.manifest; selected = null; });
  }
  async function downloadAudit() {
    if (!run) return;
    await action(async () => {
      const result = await policyAPI.audit(run!.id);
      if (!result.verification.valid) throw new Error('The exported evidence did not pass replay.');
      const url = URL.createObjectURL(new Blob([result.download_json], { type: 'application/json' }));
      const anchor = document.createElement('a'); anchor.href = url; anchor.download = `webtograph-audit-${run!.id.slice(0,8)}.json`; anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      auditMessage = `${result.verification.proofs_checked} proofs replayed. ${result.verification.finalized_decisions} current decisions reproduced; ${result.verification.pending} remain pending. Bundle ${result.verification.bundle_id.slice(0,12)}.`;
    });
  }
</script>

<div class="budget">
  <h3>Verification queue</h3>
  <p class="sub">Choose a sample group and set a limit on checks. One piece of evidence can help several applicants.</p>
  <div class="controls">
    <label>Sample scenario<select bind:value={scenario} disabled={busy}>{#each catalog.scenarios as s}<option value={s.id}>{s.title}</option>{/each}</select></label>
    <label>Applicants to check<select bind:value={cohort} disabled={busy}><option value="scenario">Scenario cohort ({workload?.cohort_size ?? 0})</option><option value="first">First synthetic applicant</option><option value="last">Last synthetic applicant</option></select></label>
    <label>Maximum checks<input type="number" min="0" max="1000" bind:value={budget} disabled={busy} /></label>
    <label>Strategy<select bind:value={strategy} disabled={busy}><option value="adaptive">Adaptive impact per call</option><option value="source_order">Source order</option><option value="largest_cohort">Largest affected cohort</option></select></label>
  </div>
  <p class="sub">Baseline: {workload?.baseline.join(', ')}. Observed: {workload?.observed.join(', ')}. Baseline preparation is shown separately from verification spending.</p>
  <button class="primary" on:click={create} disabled={busy}>Create pinned verification run</button>
  {#if savedRuns.length}<div class="restore"><label>Resume a saved run<select bind:value={restore}><option value="">Select run</option>{#each savedRuns as saved}<option value={saved.id}>{saved.scenario} · {saved.spent}/{saved.budget} calls · {saved.id.slice(0, 8)}</option>{/each}</select></label><button on:click={load} disabled={busy || !restore}>Load saved run</button></div>{/if}
  {#if error}<p class="error" role="alert">{error}</p>{/if}
  {#if run}
    <div class="stats" aria-live="polite"><div><strong>{run.spent} / {run.budget}</strong><span>Calls spent / limit</span></div><div><strong>{run.settled}</strong><span>Finalized with proofs</span></div><div><strong>{run.pending}</strong><span>Pending review</span></div><div><strong>{run.condition_groups.length}</strong><span>Unresolved condition groups</span></div></div>
    <p class="sub">Run {run.id} · {run.stop_reason?.replaceAll('_', ' ') ?? 'Ready for the next verification'} · baseline preparation: {run.preparation_calls ?? 'saved'} calls.</p>
    <div class="buttons"><button class="primary" on:click={() => step(false)} disabled={busy || !!run.stop_reason}>Verify next evidence unit</button><button on:click={() => step(true)} disabled={busy || !!run.stop_reason}>Run remaining budget</button><button class="audit-button" on:click={downloadAudit} disabled={busy}>Export offline audit bundle</button></div>
    {#if auditMessage}<p class="audit-result" role="status">{auditMessage}</p>{/if}
    {#if run.evaluation_stats && run.events.length}
      <div class="evaluation-footprint"><div><strong>{run.evaluation_stats.last_profiles_evaluated.length} applicants checked</strong><span>{run.evaluation_stats.last_reused} unchanged decisions reused on the last refresh</span></div><div class="footprint-bar" aria-hidden="true"><span style:width={`${100 * run.evaluation_stats.last_profiles_evaluated.length / run.cases.length}%`}></span></div><p>Only watchers of changed policy lookups are reevaluated. Earlier proofs remain attached to their original checkpoints.</p></div>
    {/if}
    <details><summary>Pinned source manifest and policy model</summary><p>admissions-and-or-v1 · applicant snapshots are immutable within this run.</p><pre>{JSON.stringify(manifest, null, 2)}</pre></details>
    {#if run.ranking.length && !run.stop_reason}
      <div class="next"><h4>Next selected work</h4><p>{run.ranking[0].text}</p><p>{run.ranking[0].source}</p><p>{run.ranking[0].impacted_profiles.length} affected profiles · {run.ranking[0].one_unit_away} one unit away · score {run.ranking[0].score}</p><p class="sub">{run.ranking[0].reason}</p></div>
    {/if}
    {#if run.events.length}<h4>Verification choices</h4><p class="table-help" id="budget-choices-help">Each row shows one check. “One check away” counts applicants who only needed that evidence. The priority score comes from the strategy you chose.</p><div class="scroll"><table aria-describedby="budget-choices-help"><thead><tr><th>Evidence checked</th><th>Applicants affected</th><th>One check away</th><th>Priority score</th><th>Result</th></tr></thead><tbody>{#each run.events as event}<tr><td>{event.text}</td><td>{event.impacted_profiles.length}</td><td>{event.one_unit_away}</td><td>{event.score}</td><td><StatusBadge status={event.status ?? 'pending'} />{event.error ? ` · ${event.error}` : ''}</td></tr>{/each}</tbody></table></div>{/if}
    <div class="case-header"><h4>Applicants and blockers</h4><label>Show<select bind:value={caseFilter}><option value="all">All applicants</option><option value="pending">Pending cases</option><option value="settled">Finalized cases</option></select></label></div>
    <p class="table-help" id="budget-applicants-help">See each applicant’s result so far and what still needs checking. Select a name to see the rules and evidence behind it.</p><div class="scroll cases"><table aria-describedby="budget-applicants-help"><thead><tr><th>Applicant</th><th>Decision</th><th>Reason / proof</th></tr></thead><tbody>{#each shownCases as item}<tr><td><button class="link" on:click={() => selected = item}>{item.profile_id}</button></td><td><StatusBadge status={item.decision} /></td><td>{item.proof_id ? 'Checked proof available' : Object.values(item.rules).filter(r => r.truth === null).map(r => r.reason.replaceAll('_', ' ')).join('; ')}</td></tr>{/each}</tbody></table></div>
    {#if selected}<h4>Applicant inspection: {selected.profile_id}</h4><div class="comparison">{#if run.previous[selected.profile_id]}<PolicyDecision title="Previous pinned policy" decision={run.previous[selected.profile_id]} {inspect} {openProof} />{/if}<PolicyDecision title="Current verification result" decision={selected} {inspect} {openProof} /></div>{/if}
    <details><summary>All extraction units, attempts and pending failures</summary>{#each Object.entries(run.units) as [key, unit]}<p>{unit.status} · {unit.attempts} attempts · {unit.input.text} {unit.error ? `(${unit.error})` : ''}</p>{/each}</details>
  {/if}
</div>

<style>

  h3 { font-size:1.25rem; font-weight:650; letter-spacing:-.3px; } h4 { font-size:1rem; font-weight:650; margin:25px 0 12px; }
  p { margin:.55rem 0; overflow-wrap:anywhere; color:#5e7390; } .sub { color:var(--ink-muted); font-size:.875rem; }
  .controls { display:grid; grid-template-columns:2fr 1.35fr .7fr 1.35fr; gap:16px; padding:22px; border:1px solid var(--line); background-color:white; border-radius:11px; margin:20px 0 14px; }
  label { font-size:.875rem; min-width:0; color:#637792; font-weight:550; } select,input { display:block; width:100%; background-color:white; color:var(--ink); border:1px solid #dbe3ef; border-radius:7px; padding:.65rem .75rem; min-height:44px; font-size:.9375rem; font-weight:400; margin-top:7px; }
  button { background-color:white; color:#4f6585; border:1px solid var(--line); border-radius:8px; padding:.67rem .9rem; min-height:43px; font-size:.9375rem; font-weight:550; } button:hover { background:#f8faff; border-color:#adc0df; } button:disabled { opacity:.5; } button:focus-visible,input:focus-visible,select:focus-visible { outline:3px solid #b2c8ff; outline-offset:2px; }
  .primary { background:var(--blue); color:white; border-color:var(--blue); } .primary:hover { background:#294cc7; } .buttons { display:flex; flex-wrap:wrap; gap:10px; margin:18px 0; } .audit-button { margin-left:auto; color:var(--teal); border-color:#c8e1da; background:#f6fbf9; }
  .stats { display:grid; grid-template-columns:repeat(4,1fr); gap:14px; margin-top:25px; } .stats div { background-color:white; border:1px solid var(--line); border-radius:10px; padding:20px; box-shadow:var(--shadow-sm); } .stats strong { display:block; color:#3e62af; font-size:1.8rem; font-weight:650; letter-spacing:-.7px; } .stats div:nth-child(2) strong { color:var(--teal); } .stats div:nth-child(3) strong { color:var(--amber); } .stats div:nth-child(4) strong { color:#627392; } .stats span { color:var(--ink-muted); font-size:.875rem; display:block; margin-top:4px; }
  details { background-color:white; border:1px solid var(--line); padding:15px 18px; border-radius:9px; margin:18px 0; } summary { cursor:pointer; color:#587499; font-size:.875rem; font-weight:550; } pre { font-size:.8125rem; color:#5e7491; white-space:pre-wrap; overflow-wrap:anywhere; margin-top:14px; }
  .next { border:1px solid #d4e1f5; border-left:3px solid #7699e4; background:linear-gradient(105deg,#f8faff,#edf4ff); padding:20px 23px; border-radius:10px; margin:22px 0; } .next h4 { margin:0 0 12px; color:#405f93; } .next p:first-of-type { font-size:1.1rem; font-weight:600; color:#3c5884; }
  .scroll { overflow-x:auto; background-color:white; border:1px solid var(--line); border-radius:10px; } .cases { max-height:28rem; overflow:auto; } table { width:100%; min-width:600px; border-collapse:collapse; font-size:.875rem; } th,td { padding:13px 16px; text-align:left; border-bottom:1px solid #edf1f7; color:#5f7390; vertical-align:top; } th { font-size:.875rem; font-weight:550; color:var(--ink-muted); background:#f8fafd; white-space:nowrap; } tbody tr:last-child td { border-bottom:0; } tbody tr:hover { background:#f7faff; }
  .link { padding:3px 0; min-height:24px; border:0; background:transparent; color:var(--blue); font-size:.875rem; } .link:hover { text-decoration:underline; background:transparent; } .case-header { display:flex; align-items:center; justify-content:space-between; gap:16px; margin:23px 0 12px; } .case-header h4 { margin:0; } .case-header label { min-width:150px; }
  .comparison { display:grid; grid-template-columns:1fr 1fr; gap:18px; } .restore { display:flex; gap:12px; align-items:end; margin:20px 0; } .restore label { flex:1; } .error { background:var(--rose-soft); border:1px solid #f2d3dd; border-left:3px solid var(--rose); border-radius:8px; padding:16px; color:var(--rose); }
  .evaluation-footprint { border:1px solid #cfe5df; background:#f5fbf8; border-radius:10px; padding:19px 22px; margin:22px 0; } .evaluation-footprint > div:first-child { display:flex; flex-wrap:wrap; justify-content:space-between; gap:8px; } .evaluation-footprint strong { color:#367b66; font-size:.9375rem; font-weight:600; } .evaluation-footprint span { color:#72988b; font-size:.875rem; } .footprint-bar { height:7px; background:#cce7de; overflow:hidden; border-radius:5px; margin:13px 0; } .footprint-bar > span { display:block; height:100%; background:#5f85d5; } .evaluation-footprint p { font-size:.875rem; color:#718c83; }
  .audit-result { border:1px solid #cfe5df; background:var(--teal-soft); color:var(--teal); padding:15px 18px; border-radius:8px; font-size:.875rem; }
  @media(max-width:1100px) { .controls { grid-template-columns:1fr 1fr; } }
  @media(max-width:650px) { .controls,.comparison { grid-template-columns:1fr; } .stats { grid-template-columns:1fr 1fr; } .stats div { padding:16px; } .restore { flex-direction:column; align-items:stretch; } .audit-button { margin-left:0; } .evaluation-footprint { padding:16px; } }

</style>
