# Research Studio upgrade: recorded verification

This upgrade adds a redesigned frontend, indexed verification refresh and portable
offline audit bundles. Earlier policy/scheduler measurements remain in
`POLICY_RESULTS.md`; this report concerns the subsequent architecture and UI work.

## Evaluation work

Command: `python -m policy_graph.architecture_benchmark` with `PYTHONPATH=src`.
Raw measurements are in [architecture-upgrade.json](../reports/architecture-upgrade.json).
Both modes start from identical cloned observations, timestamps, verified cache,
cohort and deterministic extraction responses. Totals include the initial cohort
evaluation; preparation is excluded from timing. Counts refer to the primary
evaluator. Independent proof replay is checked separately and included in runtime.

| Fixture workload | Cohort | Budget / calls in both modes | Full evaluations | Indexed evaluations | Outcomes and citation IDs agree |
| --- | ---: | ---: | ---: | ---: | --- |
| Shared evidence | 120 | 4 / 4 | 600 | 440 | Yes |
| Little sharing | 12 | 3 / 3 | 48 | 15 | Yes |
| Context edit and conflict | 21 | 1 / 1 | 42 | 41 | Yes |

On the first shared-evidence step, only 20 applicants are evaluated rather than
120; the other 100 case records are reused. Across all four steps, evaluation work
falls by 26.7%, including the initial pass. All 120 final proofs replay correctly.
The little-sharing fixture still saves evaluation work even though its extraction
schedule has no evidence-sharing advantage. The context/conflict fixture saves
only one evaluation and retains the unresolved conflict.

| Workload | Full elapsed ms | Indexed elapsed ms |
| --- | ---: | ---: |
| Shared evidence | 4493.527 | 2797.485 |
| Little sharing | 1105.523 | 1112.257 |
| Context edit and conflict | 665.995 | 602.636 |

These are single observed local runs including planning, checkpoints and proof
generation. Fewer evaluations did **not** improve elapsed time in the little-sharing
sample. The measurements are not production throughput or universal speedup claims.
No live model cost or accuracy measurement is inferred from the fixture extractor.

## Offline handoff

The browser test downloads the actual file to `reports/design-audit.json`, then the
standalone CLI checks it without a database connection:

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
./.venv/Scripts/python -m policy_graph.audit verify reports/design-audit.json
```

The shared-evidence example contains 140 replayed proofs: 120 for its historical
baseline and 20 current finalized decisions. It preserves the other 100 pending
cases. The exported file passed replay after a complete browser download; it was
not merely checked before serialization. A regression test protects canonical
numeric values across that browser boundary.

## Checks completed

- **43 cloud-free backend tests passed; four local Neo4j integration tests passed**
  (47 tests verified). They include the original evidence/policy behavior, indexed
  versus full agreement, negative/conflict watches, scope ambiguity, persistent
  runs, export replay, changed HTML, omitted evidence and forged final-case rejection.
- The Svelte check completed with **zero errors and zero warnings**; the production
  build passed. The inherited Browserslist data-age notice remains.
- The existing five-view policy and 16-fixture evidence browser walkthroughs passed
  in the new application shell, including responsive layout and proof replay.
- The new design walkthrough checks live overview counts, the indexed-step count,
  a real audit download, desktop/mobile navigation and browser runtime errors. Its
  screenshots are saved in `reports/screenshots/`.
- The downloaded audit also passed the independent command-line verifier. Both
  in-memory and persistent Neo4j run/export paths were exercised.
- Python compilation and Git whitespace checks passed. No remote was configured
  and nothing was pushed or published.

## Scope and limitations

The UI shows synthetic research data and actual workspace counts. The new integrity
layer certifies replay within the supported pinned model; it does not certify source
truth, corpus completeness or provider billing. Audit files include profile snapshots
and HTML, and are not signed documents. Old proofs retain their own checkpoints.

HF inference, real public university fetching and inherited cloud-backed QA remain
unverified live. The explicit policy grammar, per-source CAS, record-storage and
other limits in `POLICY_RESEARCH.md` still apply. Patent novelty remains open; no
prior-art search or patentability conclusion was made.
