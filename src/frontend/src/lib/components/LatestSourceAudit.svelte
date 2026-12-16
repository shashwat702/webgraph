<script lang="ts">
  import { latestAudit, pendingAudit } from '$lib/stores/sourceAudit';
  import FileDifference from './FileDifference.svelte';
</script>

<section class="activity" aria-labelledby="latest-source-audit" aria-live="polite">
  <header>
    <h2 id="latest-source-audit">Latest source check</h2>
    {#if $latestAudit && !$pendingAudit}<time datetime={$latestAudit.time}>{new Date($latestAudit.time).toLocaleString()}</time>{/if}
  </header>
  {#if $pendingAudit}
    <p class="source">{$pendingAudit.operation} in progress · {$pendingAudit.source}</p>
    {#if $pendingAudit.question}<h3>{$pendingAudit.question}</h3>{/if}
    <p>Waiting for the source result…</p>
  {:else if $latestAudit}
    <p class="source">{$latestAudit.operation} · {$latestAudit.source}</p>
    {#if $latestAudit.question}<h3>{$latestAudit.question}</h3>{/if}
    <p class="outcome">{$latestAudit.outcome}</p>
    {#each $latestAudit.fileChanges || [] as report}<FileDifference {report} />{/each}
    {#if $latestAudit.checks.length}
      <h4>How this result was checked</h4>
      <ul>{#each $latestAudit.checks as check}<li>{check}</li>{/each}</ul>
    {/if}
    {#if $latestAudit.evidence.length}
      <details>
        <summary>Inspect evidence</summary>
        {#each $latestAudit.evidence as entry}
          <div class="evidence">
            {#if entry.url && /^https:\/\//i.test(entry.url)}
              <a href={entry.url} target="_blank" rel="noreferrer">{entry.label}</a>
            {:else}<strong>{entry.label}</strong>{/if}
            {#if entry.text}<p>{entry.text}</p>{/if}
          </div>
        {/each}
      </details>
    {/if}
  {:else}
    <p>Search, import, refresh or compare a source in <strong>Data &amp; graph → Local sources</strong>. Its outcome and checks will appear here.</p>
  {/if}
</section>

<style>
  .activity { margin-bottom: 20px; background: var(--surface); border: 1px solid var(--line); border-left: 3px solid var(--blue); border-radius: 5px; padding: 18px; overflow-wrap: anywhere; }
  header { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: 4px 12px; }
  h2 { font-size: 1.16rem; font-weight: 650; }
  time, .source { font-size: .84rem; color: var(--ink-muted); }
  p { margin-top: 6px; }
  h3 { margin-top: 12px; font-weight: 650; }
  .outcome { font-size: 1rem; }
  h4, summary { font-size: .9rem; font-weight: 600; }
  h4, details { margin-top: 12px; }
  ul { list-style: disc; padding-left: 20px; font-size: .9rem; }
  li { margin-top: 4px; }
  summary { cursor: pointer; }
  .evidence { margin-top: 8px; border-left: 2px solid var(--line); padding-left: 10px; font-size: .88rem; }
  a { color: var(--blue); text-decoration: underline; }
</style>
