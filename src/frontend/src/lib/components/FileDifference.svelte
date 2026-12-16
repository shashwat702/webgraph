<script lang="ts">
  import type { SourceComparison } from '$lib/api/localData';
  import DiffText from './DiffText.svelte';
  export let report: Pick<SourceComparison, 'source' | 'before' | 'after' | 'added' | 'removed' | 'reordered_only' | 'title_diff'>;
  let expanded = false;
</script>

<section class="edits" aria-label="File changes">
  <h4>File changes · version {report.before.version} → {report.after.version}</h4>
  <small>{report.source.id.startsWith('file:') ? 'src/' + report.source.id.slice(5) : report.source.label}</small>
  <p>Compared the title, section headings and passage text in reading order. Similar passages are paired by their wording. Strike-through marks removed words and underlining marks additions.</p>
  {#if report.before.title !== report.after.title}
    <p>Title · <DiffText text={report.before.title} parts={report.title_diff?.[0]} removed /> → <DiffText text={report.after.title} parts={report.title_diff?.[1]} /></p>
  {/if}
  {#if report.reordered_only}<p>The passages moved within the file.</p>{/if}
  <div class="sides">
    {#each [{label: 'Earlier', change: report.removed}, {label: 'Later', change: report.added}] as side}
      <div>
        <strong>{side.label} · {side.change.count} {side.label === 'Earlier' ? 'removed' : 'added'}</strong>
        {#each side.change.excerpts.slice(0, expanded ? undefined : 1) as row}
          <blockquote>
            <small><DiffText text={row.heading || 'Document text'} parts={row.heading_diff} removed={side.label === 'Earlier'} /></small>
            <p><DiffText text={row.text} parts={row.text_diff} removed={side.label === 'Earlier'} /></p>
          </blockquote>
        {/each}
      </div>
    {/each}
  </div>
  {#if Math.max(report.added.excerpts.length, report.removed.excerpts.length) > 1}
    <button on:click={() => expanded = !expanded}>{expanded ? 'Show first passage' : 'Show more changed passages'}</button>
  {/if}
  {#if expanded && (report.added.count > report.added.excerpts.length || report.removed.count > report.removed.excerpts.length)}
    <small>Showing {report.removed.excerpts.length} earlier and {report.added.excerpts.length} later passages.</small>
  {/if}
</section>

<style>
  .edits { margin: 12px 0; padding: 12px; border: 1px solid var(--line); border-radius: 5px; overflow-wrap: anywhere; }
  h4,strong { font-weight: 650; } p,small,button { font-size: .87rem; } small { color: var(--ink-muted); display: block; }
  .sides { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 12px; margin-top: 8px; }
  blockquote { border-left: 2px solid var(--line); margin: 6px 0; padding-left: 8px; }
  button { color: var(--blue); text-decoration: underline; }
  @media (max-width: 575px) { .sides { grid-template-columns: 1fr; } }
</style>
