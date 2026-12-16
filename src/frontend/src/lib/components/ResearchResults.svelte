<script lang="ts">
  import results from '../data/research-results.json';

  const total = results.drift[0].gold;
  const percent = (value: number) => (100 * value).toFixed(1) + '%';
  const workloadNames: Record<string, string> = {
    'shared-impact': 'Shared evidence',
    'little-sharing': 'Little sharing',
    'context-and-conflict': 'Context change and conflict'
  };
</script>

<section class="panel" aria-labelledby="results-title">
  <header>
    <h2 id="results-title">Benchmark results</h2>
    <p>Recorded fixture runs on synthetic HTML. The drift benchmark scores {total} gold edges across {results.scoredSnapshots} held-out revisions.</p>
  </header>

  <div class="tables">
    <div class="outcomes">
      <h3>Extraction after layout changes</h3>
      <p class="legend" aria-hidden="true"><span class="swatch"></span> Correct gold edges <span class="swatch remainder"></span> Missing gold edges</p>
      <div class="scroll">
        <table>
          <thead><tr><th scope="col">Method</th><th scope="col">Gold recovered</th><th scope="col">Wrong edges</th><th scope="col">Precision</th></tr></thead>
          <tbody>
            {#each results.drift as row}
              <tr>
                <th scope="row">{row.method}</th>
                <td>
                  <span class="bar" aria-hidden="true"><span style:width={percent(row.recall)}></span></span>
                  {row.correct} / {row.gold}
                </td>
                <td>{row.wrong_edges}</td>
                <td>{percent(row.precision)}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    </div>
    <div>
      <h3>Deadline extraction cache</h3>
      <div class="scroll">
        <table>
          <thead><tr><th scope="col">Mode</th><th scope="col">Calls</th><th scope="col">Missing claims</th></tr></thead>
          <tbody>
            {#each results.cache as row}
              <tr><th scope="row">{row.method}</th><td>{row.extractor_calls}</td><td>{row.missing_claims}</td></tr>
            {/each}
          </tbody>
        </table>
      </div>
      <h3>Policy evaluation work</h3>
      <div class="scroll">
        <table>
          <thead><tr><th scope="col">Workload</th><th scope="col">Full</th><th scope="col">Indexed</th></tr></thead>
          <tbody>
            {#each results.incremental as row}
              <tr><th scope="row">{workloadNames[row.workload] ?? row.workload}</th><td>{row.full}</td><td>{row.indexed}</td></tr>
            {/each}
          </tbody>
        </table>
      </div>
    </div>
  </div>
</section>

<style>
  .panel { margin: 0 0 18px; padding: 20px; background: var(--surface); border: 1px solid var(--line); border-radius: 4px; }
  h2 { font-size: 1.22rem; font-weight: 700; }
  h3 { font-weight: 650; }
  p { margin-top: 6px; color: var(--ink-muted); font-size: .87rem; }
  .tables { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr); gap: 24px; margin-top: 19px; }
  .scroll { overflow-x: auto; margin: 5px 0 13px; }
  table { width: 100%; border-collapse: collapse; font-size: .82rem; font-variant-numeric: tabular-nums; }
  td, th { padding: 7px 6px; border-bottom: 1px solid var(--line); text-align: left; }
  thead { background: var(--surface-raised, #f3f4ef); }
  tbody th { font-weight: 550; }
  .legend { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin: 5px 0; }
  .swatch { width: 10px; height: 10px; border-radius: 2px; background: #28634e; }
  .swatch.remainder { margin-left: 9px; background: #dbe3dd; }
  .bar { display: block; width: 100%; min-width: 60px; height: 6px; border-radius: 2px; background: #dbe3dd; }
  .bar > span { display: block; height: 100%; border-radius: inherit; background: #28634e; }
  @media (max-width: 850px) { .tables { grid-template-columns: minmax(0, 1fr); gap: 12px; } }
</style>
