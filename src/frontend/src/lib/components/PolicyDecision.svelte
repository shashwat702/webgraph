<script lang="ts">
  import type { Citation, Decision } from '../api/policy';
  import { valueText } from '../api/policy';
  import StatusBadge from './StatusBadge.svelte';
  export let decision: Decision;
  export let title = 'Decision';
  export let inspect: (citation: Citation) => void;
  export let openProof: (id: string) => void;
  const reasons: Record<string, string> = {
    inclusive_cutoff_met: 'The score meets this policy\'s minimum.',
    below_minimum_score: 'The score is below the required minimum.',
    on_or_before_deadline: 'The application date is on or before the deadline.',
    after_deadline: 'The application date is after the deadline.',
    documents_or_waivers_met: 'The required documents or a verified alternative are supplied.',
    required_document_not_met: 'A required document and its modeled alternatives are missing.',
    missing_evidence: 'No supported policy evidence is available for this requirement.',
    pending_extraction: 'A relevant source change has not been verified yet.',
    conflict: 'The supporting policies disagree. This requirement needs review.',
    unsupported_policy: 'This policy or its scope needs manual interpretation.'
  };
</script>

<article class="decision" data-decision={decision.decision}>
  <div class="top"><h4>{title}</h4><StatusBadge status={decision.decision} /></div>
  <p class="muted">Synthetic profile: {decision.profile_id}</p>
  {#each Object.entries(decision.rules) as [name, rule]}
    <section>
      <div class="rule"><b>{name}</b><StatusBadge status={rule.truth === null ? 'pending' : rule.truth ? 'met' : 'not_met'} label={rule.truth === null ? 'Unresolved' : rule.truth ? 'Met' : 'Not met'} /></div>
      <p>{reasons[rule.reason] ?? rule.reason.replaceAll('_', ' ')}</p>
      {#each rule.branches as branch}<p class="muted">{branch.document}: {branch.reason === 'provided_document' ? 'supplied; no waiver needed' : branch.reason === 'verified_waiver' ? 'satisfied by a verified alternative' : branch.reason.replaceAll('_', ' ')}</p>{/each}
      {#each rule.citations as citation}<button class="link" on:click={() => inspect(citation)}>{citation.raw_value} · {citation.revision} · {citation.block.location}</button>{/each}
    </section>
  {/each}
  <p class="muted">Fee (information only): {decision.fees.status === 'supported' ? decision.fees.values.map(valueText).join(' / ') : decision.fees.status.replaceAll('_', ' ')}</p>
  {#if decision.decisive.length}<p>Decisive: {decision.decisive.join(', ')}.</p>{/if}
  {#if decision.skipped.length}<p class="muted">The other requirements cannot overturn the decisive rule under this pinned policy model: {decision.skipped.join(', ')}.</p>{/if}
  {#if decision.proof_id}<button class="proof" on:click={() => decision.proof_id && openProof(decision.proof_id)}>Inspect decision proof</button>{:else}<p class="muted">No final proof: unresolved evidence requires review.</p>{/if}
</article>

<style>

  .decision { background:white; border:1px solid var(--line); border-radius:12px; padding:22px; min-width:0; box-shadow:var(--shadow-sm); border-top:3px solid #9bacc7; }
  .decision[data-decision="eligible"] { border-top-color:#58a48d; } .decision[data-decision="ineligible"] { border-top-color:#d27b92; } .decision[data-decision="needs_review"] { border-top-color:#d7b06a; }
  .top { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px; } h4 { font-size:1rem; font-weight:650; color:#36506f; } section { border-top:1px solid #edf1f7; padding-top:15px; margin-top:16px; }
  .rule { display:flex; align-items:center; justify-content:space-between; gap:10px; text-transform:capitalize; } .rule b { font-size:.875rem; color:#566f91; font-weight:600; } p { margin:9px 0; font-size:.9375rem; color:#68809d; } .muted { color:var(--ink-muted); font-size:.875rem; }
  .link { display:block; padding:3px 0; text-align:left; color:var(--blue); font-size:.875rem; margin:6px 0; overflow-wrap:anywhere; background:transparent; border:0; } .link:hover { text-decoration:underline; }
  .proof { width:100%; border:1px solid #d4e1f5; border-radius:7px; padding:10px 14px; margin-top:15px; color:#5878ab; background:#f5f8ff; font-size:.875rem; font-weight:550; } .proof:hover { background:#edf3ff; }
  button:focus-visible { outline:3px solid #b2c8ff; outline-offset:2px; }

</style>
