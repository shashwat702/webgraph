# Recorded local verification — 25 November 2026

This is a **synthetic fixture-mode** evaluation, with a deterministic rule-based
extractor. It is not a live language-model accuracy or cost evaluation.

## Benchmark

Command: `python -m evidence_graph.benchmark --repeats 5` with `PYTHONPATH=src`.
The full machine-readable run, including per-fixture results and repeat samples,
is [reports/evidence-benchmark.json](../reports/evidence-benchmark.json).

| Mode | Extractor calls | Stale claims | Missing claims | Incorrect evidence | Missing evidence | Median elapsed ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full block reprocessing | 21 | 0 | 0 | 0 | 0 | 49.179 |
| Block-text-only cache | 10 | 0 | 24 | 0 | 25 | 39.796 |
| Context-aware cache | 14 | 0 | 0 | 0 | 0 | 56.523 |

Context-aware reuse required **7 fewer extractor calls (33.3%)** than full
reprocessing, while matching every labeled claim and evidence occurrence in
the corpus. All five repeats had identical accuracy and call counts.

The text-only baseline shares the same strict evidence validator. Its outdated
context quotes fail validation, so its failure manifests as missing claims and
support rather than publishing stale dates or identities. Missing counts are
summed across all revision snapshots, not unique claims across the corpus.

The context-aware run was slower than full reprocessing in this recorded timing
sample. The fixture extractor is cheap; fingerprinting, validation, copying and
evaluation overhead can exceed the avoided work. These timings do **not**
demonstrate a latency speedup. The measured benefit is fewer extraction calls
at equal fixture correctness. Live model costs and latency remain unmeasured.

All modes exercised heading-only and column-header-only edits, unrelated edits,
block movement, duplicate text in distinct sections, two-source support,
individual and total removal, conflicting dates, an unsupported table,
extraction failure, atomic rollback and retries. Every published revision's
idempotent retry required zero additional extraction calls. Failure work is
included in the call totals. Evidence checks include source, revision, location,
context, quote and offsets into stored normalized blocks.

## Checks completed

- **19 Python tests passed with real local Neo4j enabled.** This includes the
  entire 16-fixture labeled sequence against Neo4j, conflict and support lifecycle,
  extraction failure leaving publication unchanged, retained historical evidence,
  and concurrent writers where exactly one publication succeeds and one is stale.
- Default cloud-free test execution skips the two optional Neo4j tests.
- Fabricated or out-of-range evidence, unsupported tables, Unicode normalization,
  duplicate model candidates, occurrence duplication, moved evidence attachment,
  immutable revision collisions and old-revision retries were checked.
- Existing CSV, HTML and QA HTTP routes passed dispatch/response regression checks
  using injected legacy services. The inherited service files and adapter remain
  unchanged. This is not a claim of live legacy model or Aura connectivity.
- Svelte `npm run check`: **zero errors and zero warnings**.
- Svelte `npm run build`: **passed**.
- Headless Microsoft Edge completed the **16-fixture UI walkthrough**: before/
  after, stored evidence, header context, block movement with zero extraction
  calls, conflicts, failed extraction and retry, idempotence, empty graph and
  a 390px mobile viewport. No browser runtime errors or horizontal overflow.
- Python compilation and Git diff whitespace checks passed. No Git remote is
  configured; all changes remain local and unpushed on
  `research/evidence-tracked-updates`.
- One later rerun encountered a refused local Neo4j connection. After restarting
  the service and waiting for readiness, the final integration suite passed all
  19 tests again. The setup guide now explicitly waits for container health.

## Environment and notices

- Windows, Python **3.14.4**, Node **24.15.0**, npm **11.12.1**.
- Neo4j Community **5.26.34**, official Python driver **5.28.2**.
- Docker **29.5.2**; the Compose file pins the tested image digest:
  `sha256:c5fd91e41d44858ea678813fd53f8e60602e771a7656c502385247ffbcb0aec0`.
- Exact Python versions are in `requirements-evidence-lock.txt`. The frontend
  uses its updated `package-lock.json`. An unused Svelte 5 CLI was removed to
  fix the supplied Svelte 4 peer dependency conflict.
- The Python environment emits a Starlette/httpx deprecation notice; the Neo4j
  5.x driver also emits Python 3.14 deprecations unless filtered. These did not
  fail the checks. The frontend build emits an inherited Browserslist data-age
  notice. No package-wide upgrade was required to pass the build.

## Still requiring live or broader verification

- No Hugging Face credentials were configured, so **no live HF run, model latency,
  provider token counts or API cost results are claimed**. The optional adapter
  and separate reporting command are provided in the research guide.
- Legacy HTML/CSV model extraction, QA fallback and the inherited external Neo4j
  configuration were not exercised live. Their API contracts were tested with
  injected services; their implementations were preserved.
- No arbitrary real university page corpus, large-scale benchmark, browser
  compatibility matrix, production load/failover test or semantic entailment
  evaluation has been run.
- Patent novelty remains an open question. No prior-art search or patentability
  conclusion was made. Credit the inherited project in academic submissions;
  see [ATTRIBUTION.md](../ATTRIBUTION.md).

For setup and reproduction, use [EVIDENCE_RESEARCH.md](EVIDENCE_RESEARCH.md).
