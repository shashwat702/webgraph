<script lang="ts">
  import type { ClaimGroup, Occurrence } from '../api/evidence';
  export let claims: ClaimGroup[] = [];
  export let inspect: (occurrence: Occurrence) => void;
</script>

{#if !claims.length}
  <p class="empty">No supporting evidence. No claims are currently published.</p>
{:else}
  {#each claims as claim (claim.key)}
    <article class:conflict={claim.conflict}>
      <div class="label">{claim.kind.replaceAll('_', ' ')}</div>
      <h4>{claim.campus} · {claim.subject}</h4>
      <p>Admissions cycle {claim.cycle}</p>
      {#if claim.conflict}<strong class="warning">Conflicting dates — review both sources</strong>{/if}
      {#each Object.entries(claim.dates) as [date, evidence]}
        <div class="date"><strong>{date}</strong><span>{evidence.length} supporting excerpt{evidence.length === 1 ? '' : 's'}</span></div>
        {#each evidence as occurrence (occurrence.id)}
          <button on:click={() => inspect(occurrence)} title="Open stored source evidence">
            {occurrence.source.replace('https://synthetic.example/', '')} · {occurrence.revision} · {occurrence.location}
          </button>
        {/each}
      {/each}
    </article>
  {/each}
{/if}

<style>
  article { border: 1px solid var(--line); border-radius: .6rem; padding: 1rem; margin-bottom: .75rem; background: var(--surface); }
  article.conflict { border-color: var(--amber); }
  .label { font-size: .875rem; color: var(--ink-muted); letter-spacing: .04em; }
  h4 { font-size: 1.1rem; font-weight: 650; margin: .35rem 0; }
  p { color: var(--ink-muted); }
  .date { display: flex; flex-wrap: wrap; gap: .75rem; align-items: baseline; margin-top: .8rem; }
  .date span { font-size: .875rem; color: var(--ink-muted); }
  button { text-align: left; color: var(--blue); text-decoration: underline; display: block; margin-top: .4rem; overflow-wrap: anywhere; font-size: .875rem; }
  button:focus-visible { outline: 2px solid var(--blue); outline-offset: 3px; }
  .warning { display: block; color: var(--amber); margin-top: .7rem; font-size: .875rem; }
  .empty { padding: 1.5rem; border: 1px dashed #ced9e8; border-radius: .6rem; }
</style>
