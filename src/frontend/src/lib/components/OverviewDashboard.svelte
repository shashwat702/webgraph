<script lang="ts">
  import { onMount } from 'svelte';
  import { Files, Users, ShieldCheck, FlaskConical, FileText, Network, Database, RefreshCw, Clock3 } from 'lucide-svelte';
  import { policyAPI, type State } from '../api/policy';
  import StatusBadge from './StatusBadge.svelte';
  export let openPolicy: (demo?: boolean) => void;
  export let openEvidence: () => void;
  export let openLegacy: () => void;
  let state: State | null = null;
  let loading = true;
  let unavailable = '';
  async function refresh() {
    loading = true;
    try { state = await policyAPI.state(); unavailable = ''; }
    catch (e) { unavailable = 'Start the local research backend to see your workspace activity.'; }
    finally { loading = false; }
  }
  function sourceName(source: string) {
    const slug = source.split('/').filter(Boolean).pop() ?? source;
    return ({ 'z-vellore': 'Vellore admissions', 'a-chennai': 'Chennai admissions', 'trichy': 'Trichy admissions', 'support': 'Secondary policy bulletin' } as Record<string, string>)[slug] ?? slug.replaceAll('-', ' ');
  }
  function timeLabel(timestamp: string) {
    return new Intl.DateTimeFormat('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' }).format(new Date(timestamp));
  }
  $: reviewCount = state?.profiles.filter(p => p.decision?.result.decision === 'needs_review').length ?? 0;
  $: sourceJobs = (state?.jobs ?? []).filter(job => !/^policy-(?:integration|cas)-[0-9a-f-]{36}$/.test(job.source));
  $: hiddenTestJobs = (state?.jobs.length ?? 0) - sourceJobs.length;
  $: jobs = [...sourceJobs].sort((a,b) => b.started_at.localeCompare(a.started_at)).slice(0, 4);
  onMount(refresh);
</script>

<div class="dashboard">
  <div class="greeting"><div><h1>Workspace overview</h1><p>Recent activity in the admissions examples.</p></div><button class="refresh" aria-label="Refresh overview" disabled={loading} on:click={refresh}><RefreshCw size={16} class={loading ? 'spin' : ''} /> Refresh</button></div>
  <div class="demo-actions">
    <button class="research-button primary" aria-label="Open policy intelligence workspace" on:click={() => openPolicy(false)}>Open policy workspace</button>
    <button class="research-button" on:click={() => openPolicy(true)}>Try the guided demo</button>
  </div>
  <section class="metrics" aria-label="Current workspace metrics">
    <article><span class="metric-icon blue"><Files size={20} strokeWidth={1.7} /></span><span class="metric-label">Published sources</span><strong>{loading ? '—' : state?.sources.length ?? 0}</strong><p>Current source revisions</p></article>
    <article><span class="metric-icon teal"><Users size={20} strokeWidth={1.7} /></span><span class="metric-label">Saved applicants</span><strong>{loading ? '—' : state?.profiles.length ?? 0}</strong><p>Synthetic profiles in this workspace</p></article>
    <article><span class="metric-icon amber"><ShieldCheck size={20} strokeWidth={1.7} /></span><span class="metric-label">Review needed</span><strong>{loading ? '—' : reviewCount}</strong><p>Evidence still needs attention</p></article>
    <article><span class="metric-icon violet"><FlaskConical size={20} strokeWidth={1.7} /></span><span class="metric-label">Verification runs</span><strong>{loading ? '—' : state?.runs.length ?? 0}</strong><p>Pinned cohorts and call budgets</p></article>
  </section>
  {#if unavailable}<p class="backend-note" role="status">{unavailable} <code>scripts/start-policy-demo.ps1</code></p>{/if}
  <div class="lower-grid">
    <section class="activity panel"><div class="section-title"><div><h2>Workspace activity</h2><p>Recent page imports</p></div><span class="subtle-label">LIVE WORKSPACE</span></div>
      {#if jobs.length}<div class="activity-list">{#each jobs as job}<div class="activity-row"><span class="activity-icon"><FileText size={18} /></span><div class="activity-copy"><strong title={job.source}>{sourceName(job.source)}</strong><p><Clock3 size={12} /> {timeLabel(job.started_at)} <span>·</span> {job.extractor_calls ?? 0} extraction calls</p></div><StatusBadge status={job.status} /></div>{/each}</div>{:else}<div class="empty-activity"><span><Files size={25} strokeWidth={1.4} /></span><strong>No example pages imported yet.</strong><p>Load the guided demo to watch a revision change a decision, or bring in a bundled policy.</p><button on:click={() => openPolicy(true)}>Load a synthetic example</button></div>{/if}
      <div class="activity-footer"><span>{hiddenTestJobs ? 'Integration-test activity is retained in the source audit.' : 'History stays available after a source changes.'}</span><button on:click={() => openPolicy(false)}>Review sources</button></div>
    </section>
    <section class="tools panel"><div class="section-title"><div><h2>Pick up your work</h2><p>Three ways into the evidence.</p></div></div>
      <button class="tool-row" on:click={() => openPolicy(false)}><span class="tool-icon blue"><Network size={20} /></span><span><strong>Policy desk</strong><small>Explore claims and evaluate applicants</small></span><span class="tool-shortcut">OPEN</span></button>
      <button class="tool-row" aria-label="Open evidence research module" on:click={openEvidence}><span class="tool-icon teal"><FileText size={20} /></span><span><strong>Evidence lab</strong><small>Inspect context changes and source revisions</small></span><span class="tool-shortcut">OPEN</span></button>
      <button class="tool-row" on:click={openLegacy}><span class="tool-icon violet"><Database size={20} /></span><span><strong>Data & graph</strong><small>Import pages and files, then search their contents</small></span><span class="tool-shortcut">OPEN</span></button>
      <div class="integrity-note"><ShieldCheck size={19} /><div><strong>Make the reasoning portable.</strong><p>Export a verification run and replay its proofs offline. Keep the evidence with your submission.</p></div></div>
    </section>
  </div>
</div>

<style>
  .demo-actions { display: flex; flex-wrap: wrap; gap: 8px; margin: 16px 0; }
  .greeting { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 24px; } h1 { font-size: 1.75rem; font-weight: 650; letter-spacing: -.7px; color: #21314b; } .greeting p:last-child { color: var(--ink-muted); font-size: .9rem; margin-top: 5px; } .refresh { display: inline-flex; gap: 7px; align-items: center; padding: 8px 12px; border: 1px solid var(--line); background: white; border-radius: 7px; font-size: .875rem; color: #5b6d88; }
  .metrics { display: grid; grid-template-columns: repeat(4,1fr); gap: 16px; margin: 22px 0 26px; } .metrics article { position: relative; border: 1px solid var(--line); border-radius: 11px; padding: 19px 20px; background: white; box-shadow: var(--shadow-sm); } .metric-icon { position: absolute; top: 18px; right: 18px; width: 34px; height: 34px; display: grid; place-items: center; border-radius: 9px; } .blue { background: #edf2ff; color: #6283d1; } .teal { background: #eaf7f2; color: #58a48d; } .amber { background: #fff5e5; color: #bd9657; } .violet { background: #f0effb; color: #8b83bd; } .metric-label { font-size: .875rem; color: #6d7e99; padding-right: 30px; display: block; } .metrics strong { display: block; font-size: 1.9rem; font-weight: 650; letter-spacing: -.8px; line-height: 1.4; color: #273d5d; margin-top: 8px; } .metrics p { font-size: .75rem; color: #61718a; margin-top: 3px; }
  .lower-grid { display: grid; grid-template-columns: 1.2fr 1fr; gap: 22px; } .panel { background: white; border: 1px solid var(--line); border-radius: 12px; overflow: hidden; box-shadow: var(--shadow-sm); } .section-title { padding: 21px 23px 16px; display: flex; align-items: center; justify-content: space-between; gap: 10px; } .section-title h2 { font-size: 1rem; font-weight: 650; color: #354a68; } .section-title p { font-size: .875rem; color: #61718a; margin-top: 4px; } .subtle-label { font-size: .75rem; letter-spacing: .07em; color: #61718a; white-space: nowrap; } .activity-list { padding: 0 23px 9px; } .activity-row { display: flex; align-items: center; gap: 11px; padding: 15px 0; border-top: 1px solid #eef2f8; } .activity-icon { width: 33px; height: 35px; border: 1px solid #e6edf5; border-radius: 7px; color: #849ab6; background: #f8fafe; display: grid; place-items: center; flex-shrink: 0; } .activity-copy { min-width: 0; flex: 1; } .activity-copy strong { font-size: .9375rem; font-weight: 550; color: #47607e; text-transform: capitalize; } .activity-copy p { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; color: #61718a; font-size: .75rem; margin-top: 4px; }
  .empty-activity { margin: 5px 23px 20px; padding: 25px; text-align: center; background: #fafcfe; border: 1px dashed #dfe7f1; border-radius: 9px; } .empty-activity > span { display: inline-flex; color: #809abd; } .empty-activity strong { display: block; font-size: .875rem; font-weight: 600; color: #54708e; margin-top: 10px; } .empty-activity p { font-size: .875rem; color: #61718a; max-width: 310px; margin: 7px auto 12px; } .empty-activity button { color: #476bc0; font-size: .875rem; font-weight: 550; } .activity-footer { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 7px; padding: 14px 23px; background: #fbfcfe; border-top: 1px solid #edf1f7; font-size: .75rem; color: #61718a; } .activity-footer button { color: #58759e; font-weight: 600; }
  .tool-row { display: flex; align-items: center; gap: 12px; text-align: left; width: calc(100% - 46px); margin: 0 23px; padding: 14px 0; border-top: 1px solid #edf1f7; } .tool-icon { width: 35px; height: 37px; display: grid; place-items: center; border-radius: 9px; flex-shrink: 0; } .tool-row strong { display: block; font-size: .9375rem; font-weight: 550; color: #405978; } .tool-row small { display: block; margin-top: 3px; font-size: .875rem; color: #61718a; } .tool-shortcut { margin-left: auto; font-size: .75rem; letter-spacing: .04em; color: #a4b0bf; } .tool-row:hover strong { color: var(--blue); } .integrity-note { display: flex; gap: 10px; margin: 11px 23px 20px; padding: 13px; border: 1px solid #e1eee9; border-radius: 7px; background: #f3faf7; color: #6b9a89; } .integrity-note :global(svg) { flex-shrink: 0; margin-top: 2px; } .integrity-note strong { font-size: .875rem; color: #5a8274; font-weight: 600; } .integrity-note p { font-size: .7rem; margin-top: 4px; color: #61718a; } .backend-note { color: #6b7f9c; border: 1px solid #dce7f5; background: #edf4fd; border-radius: 8px; padding: 12px 16px; margin: -5px 0 22px; font-size: .875rem; } .backend-note code { margin-left: 6px; font-size: .875rem; }
  @media(min-width: 1500px) { }
  @media(max-width: 1150px) { .metrics { gap: 10px; } .metrics article { padding: 16px; } .metric-icon { width: 28px; height: 28px; right: 12px; top: 14px; } .lower-grid { grid-template-columns: 1fr; } .metrics p { max-width: 130px; } }
  @media(max-width: 650px) { .greeting { align-items: start; } h1 { font-size: 1.5rem; } .greeting p:last-child { font-size: .85rem; } .refresh { font-size: 0; padding: 9px; } .metrics { grid-template-columns: 1fr 1fr; gap: 11px; } .metric-label { font-size: .875rem; } .metrics strong { font-size: 1.7rem; } .metrics p { font-size: .75rem; } .section-title { padding: 20px; } .subtle-label { display: none; } .tool-shortcut { display: none; } .activity-copy p { font-size: .75rem; } }
</style>
