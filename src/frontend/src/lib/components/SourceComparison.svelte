<script lang="ts">
  import type { EvidenceMatch, QuestionEvidence, SourceComparison } from '$lib/api/localData';
  import DiffText from './DiffText.svelte';

  export let report: SourceComparison;
  export let downloadText: (text: string, filename: string) => void;

  const status: Record<QuestionEvidence['outcome'], string> = {
    text_changed: 'Matching text changed',
    same_matches: 'Same matching text',
    ranking_changed: 'Passages ranked differently',
    no_matches: 'No matching text'
  };
  $: changed = report.questions.filter(item => item.outcome === 'text_changed').length;

  function quoteLines(rows: EvidenceMatch[]) {
    if (!rows.length) return ['No matching passages.'];
    return rows.map(row => `Excerpt ${row.position}${row.heading ? ' / ' + row.heading : ''}${row.changed ? ' (changed)' : ''}\n${row.text}`);
  }

  function saveReport() {
    const lines = [
      'WebToGraph comparison report',
      `Source: ${report.source.label}`,
      ...(report.source.url && report.source.url !== report.source.label ? [report.source.url] : []),
      `Earlier: version ${report.before.version} / ${report.before.title}${report.before.saved_at ? ` / ${report.before.saved_at}` : ''}`,
      `Later: version ${report.after.version} / ${report.after.title}${report.after.saved_at ? ` / ${report.after.saved_at}` : ''}`,
      `Page changes: ${report.added.count} excerpts added, ${report.removed.count} removed${report.reordered_only ? ' (excerpts reordered)' : ''}.`,
      `Question evidence: ${changed} of ${report.questions.length} showed added or removed matching text. Up to ${report.match_limit} passages per version.`,
    ];
    for (const item of report.questions) {
      lines.push(`${item.question}\n${status[item.outcome]}`, 'Earlier version', ...quoteLines(item.before),
        'Later version', ...quoteLines(item.after));
    }
    for (const { title, change } of [{ title: 'Added excerpts', change: report.added }, { title: 'Removed excerpts', change: report.removed }]) {
      lines.push(`${title} (${change.excerpts.length} of ${change.count} shown)`,
        ...change.excerpts.map(row => [row.heading, row.text].filter(Boolean).join('\n')));
    }
    downloadText(lines.join('\n\n'), 'webtograph-comparison.txt');
  }
</script>

<div class="comparison">
  <div class="report-heading">
    <div><h3>{report.source.label}</h3><p>Version {report.before.version} → {report.after.version}</p></div>
    <button on:click={saveReport}>Download comparison report</button>
  </div>

  <section aria-label="Question evidence">
    {#if report.added.count || report.removed.count || report.before_title !== report.after_title}
      <p class="legend"><DiffText text="" parts={[{text: 'Removed wording', changed: true}]} removed /> · <DiffText text="" parts={[{text: 'Added wording', changed: true}]} /></p>
    {/if}
    <h3>What changed for your questions?</h3>
    {#if report.questions.length}
      <p>Matching text changed for <strong>{changed} of {report.questions.length}</strong> questions. Each check compares up to {report.match_limit} keyword matches per version.</p>
      {#each report.questions as item}
        <details open={item.outcome === 'text_changed'}>
          <summary>{item.question} <strong class:changed={item.outcome === 'text_changed'}>{status[item.outcome]}</strong></summary>
          <div class="columns">
            {#each [{ title: 'Earlier version', rows: item.before }, { title: 'Later version', rows: item.after }] as side}
              <section class="quotes" aria-label={side.title}>
                <h4>{side.title}</h4>
                {#each side.rows as row}
                  <blockquote class:modified={row.changed}>
                    <small>Excerpt {row.position}{#if row.heading} · <DiffText text={row.heading} parts={row.heading_diff} removed={side.title === 'Earlier version'} />{/if}</small>
                    <p><DiffText text={row.text} parts={row.text_diff} removed={side.title === 'Earlier version'} /></p>
                  </blockquote>
                {:else}<p>No matching passages.</p>{/each}
              </section>
            {/each}
          </div>
        </details>
      {/each}
    {:else}
      <p>Save a question for this source and compare again to check which passages changed for it.</p>
    {/if}
  </section>

  <details class="all-changes" open={report.source.id.startsWith('file:') || report.source.id.startsWith('upload:')}>
    <summary>All page changes · {report.added.count} added, {report.removed.count} removed</summary>
    <p>Each passage is identified by its section heading and text. A wording change shows the earlier passage as removed and the later passage as added. Similar passages are paired to highlight the edited words.</p>
    {#if report.before_title !== report.after_title}<p><strong>Title changed</strong> · <DiffText text={report.before_title} parts={report.title_diff?.[0]} removed /> → <DiffText text={report.after_title} parts={report.title_diff?.[1]} /></p>{/if}
    {#if report.added.count || report.removed.count}
      <div class="columns diff">
        {#each [{ title: 'Removed', change: report.removed }, { title: 'Added', change: report.added }] as side}
          <section class="quotes">
            <h4>{side.title} · {side.change.count}</h4>
            {#if side.change.count > side.change.excerpts.length}<p>Showing the first {side.change.excerpts.length} changes.</p>{/if}
            {#each side.change.excerpts as row}
              <blockquote>{#if row.heading}<small><DiffText text={row.heading} parts={row.heading_diff} removed={side.title === 'Removed'} /></small>{/if}<p><DiffText text={row.text} parts={row.text_diff} removed={side.title === 'Removed'} /></p></blockquote>
            {:else}<p>No excerpts {side.title.toLowerCase()}.</p>{/each}
          </section>
        {/each}
      </div>
    {:else}
      <p>{report.reordered_only ? 'The same excerpts appear in a different order.' : 'Both versions contain the same excerpts.'}</p>
    {/if}
  </details>
</div>

<style>
  .comparison { margin-top: 16px; padding-top: 14px; border-top: 1px solid var(--line); overflow-wrap: anywhere; }
  .report-heading { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 8px; margin-bottom: 14px; }
  h3, h4 { font-weight: 650; } h4 { font-size: .88rem; }
  p, small { font-size: .87rem; color: var(--ink-muted); }
  button { border: 1px solid var(--line); border-radius: 5px; background: white; padding: 8px 10px; font-size: .86rem; font-weight: 600; }
  details { border-top: 1px solid var(--line); padding: 9px 0; }
  summary { font-size: .9rem; cursor: pointer; }
  summary strong { color: var(--ink-muted); margin-left: 6px; font-size: .81rem; }
  summary strong.changed { color: #806030; }
  .columns { display: grid; grid-template-columns: repeat(2, minmax(0,1fr)); gap: 10px; margin-top: 8px; }
  .quotes { padding: 10px; border: 1px solid var(--line); background: var(--surface-soft); }
  blockquote { margin-top: 7px; padding: 5px 8px; border-left: 2px solid var(--line); }
  blockquote.modified { border-left-color: #89714f; background: var(--surface); }
  blockquote p { color: var(--ink); }
  .all-changes { margin-top: 10px; }
  @media (max-width: 575px) { .columns { grid-template-columns: 1fr; } }
</style>
