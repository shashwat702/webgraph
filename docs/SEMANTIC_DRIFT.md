# Detecting and Repairing Semantic Drift in Web-to-Knowledge-Graph Extraction

A table can keep the same values and data types while changing what each column
means. The audit checks the entity, predicate and value as a single relationship
before writing it to the verified graph. The prototype covers synthetic
university fees in INR and product prices in USD.

## Start the Windows demo

From the repository root in PowerShell, install the small research dependencies
and the existing frontend dependencies:

```powershell
python -m venv .venv
./.venv/Scripts/python -m pip install -r requirements-evidence.txt
Push-Location src/frontend
npm ci --no-audit --no-fund
Pop-Location
```

Run the cloud-free demo with ephemeral storage:

```powershell
./scripts/start-policy-demo.ps1 -Memory
```

For durable revisions, start Docker Desktop with Linux containers, start the
existing database, and use the same launcher with Neo4j:

```powershell
docker compose -p evidence-research -f compose.evidence.yml up -d --wait --wait-timeout 90
./scripts/start-policy-demo.ps1
```

The launcher exposes the UI at `http://localhost:5173` and FastAPI at
`http://localhost:8000`. Press Ctrl+C to stop the application. The local Neo4j
Browser uses port 17474 and Bolt uses port 17687. See [database credentials and
configuration](POLICY_RESEARCH.md#start-the-full-local-demo-on-windows). A clean
memory process lets you repeat publication from the beginning. Persistent demo
revisions remain available for replay.

1. In **Web extraction audit**, choose **Original fee table**. The positional
   rule finds the correct application fee on this revision. Moving complete
   columns on a test copy exposes its reliance on position and triggers repair.
2. Choose **Swap the fee columns**. The positional candidate for B.Tech CSE's
   application fee is **INR 3,500**, from the counselling fee header. The graph
   verifies **INR 1,200**, from the application fee header. Open the failed
   **Move complete columns** check to see how the positional candidate changes
   on an equivalent table.
3. Select **INR 1,200** in the verified column to inspect the exact scope heading,
   row, entity, field and value. **Look up verified fee** asks that revision for
   the same graph edge and its evidence.
4. Choose **Remove the application fee heading** and repeat the lookup.
   Application-fee claims require review. Counselling fees remain verified.
   Return to the swapped revision to query the historical fee.

[Browser preview](../reports/screenshots/drift-audit.png)

## Verification design

The DOM parser keeps visible headings, table captions, labeled record boundaries
and paired amounts. An evidence reference binds a tag's DOM path, start-tag line
and column, and normalized quote with half-open Unicode offsets within the
element. Reparsed references must match. Money is stored in integer minor units.
The rendered preview removes all source attributes and active elements, escapes
text, and uses a sandboxed iframe with a restrictive content security policy.
The original HTML is also available as escaped source text.

Each JSON rule declares the domain, predicate, record boundary and selector,
identity locator, allowed field labels, value locator, datatype, unit and
cardinality. Selectors support an allowlisted tag and at most one literal class.
The positional and label-associated locators are implemented in Python. The
deterministic candidate provider enumerates the supported shapes found in the
current DOM. The optional Hugging Face provider asks the inherited model adapter
for the same bounded rule declarations. Only validated declarations enter the
interpreter. Accepted rules carry a digest of the declaration and schema version
and are reused from source history or the declared template family.

The table interpreter checks header identity, record shape and cardinality. It
also checks that the evidence refers to the correct header and the corresponding
cell in the specific row. Repeated cards and lists use one definition list per
record and pair each label with its own value. A missing scope heading, ambiguous
label, unsupported structure, invalid amount or incomplete record coverage
requires review for that predicate.

Controlled probes run on freshly parsed copies. They exercise wrappers and class
renames, record order, whole field order, single amounts, label-only swaps,
repeated values under different fields and entities, missing labels, and scope
moves. Development probe expectations use handwritten edge annotations and the
known effects of each operation. On an unlabeled snapshot, the suite checks
relative invariants and controlled deltas against the as-is extraction. As-is
semantic binding is a separate check. The repair provider receives HTML and field
definitions. Development gold is used by the gate only, and the benchmark's
holdout annotations are used by its scorer only. When multiple passing rules
imply different edges or cite different occurrences, the gate abstains.

Neo4j links a source to immutable revisions, accepted rules and verified edges.
An edge links to an entity, a normalized value and its rule version, with the
original value and evidence attached. A write transaction checks the source
version, writes that revision and advances its latest pointer together. An
identical revision retry returns the stored result. A stale competing publication
is rejected. Probe copies never enter the publishing path. A revision with a
failed field still advances the source and records review so current lookups
cannot fall back to an old verified edge. A previously known record absent from
a readable new snapshot is marked removed, and previous revisions remain
queryable. Lookup reads the materialized graph when Neo4j is selected.

## Reproduce the comparison

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
./.venv/Scripts/python -m drift_audit.benchmark
```

The [raw results](../reports/drift-benchmark.json) contain per-page errors,
withheld facts, fixture timings and the summaries by domain and split. Three
development families supply six labeled development snapshots. Seven additional
source lineages contain two originals each. Only the later revision is scored.
Four later revisions use known families and three use template families unseen
during development. Every derivative remains with its source lineage. The
unrelated HTML bundled by upstream was outside both target domains. The recorded
corpus uses synthetic originals only. No reusable real snapshot in the target
domains was included.

| Approach | Precision | Recall | F1 | Coverage | Wrong edges | Correct withheld | Correct evidence / emitted edges | Lookup accuracy | ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A · flattened text + existing HF adapter | — | — | — | — | — | — | — | — | — |
| B · enrolled positional rule | 33.3% | 14.3% | 0.200 | 42.9% | 8 | 24 | 4 / 12 | 14.3% | 17.224 |
| C · same rule + structure, datatype and quote checks | 20.0% | 7.1% | 0.105 | 35.7% | 8 | 26 | 2 / 10 | 7.1% | 14.313 |
| D · installed rule and semantic gates, before repair | 100% | 35.7% | 0.526 | 35.7% | 0 | 18 | 10 / 10 | 35.7% | 255.025 |
| D · after bounded repair | 100% | 78.6% | 0.880 | 78.6% | 0 | 6 | 22 / 22 | 78.6% | 1,571.455 |

Coverage counts annotated entity and predicate keys that received any value.
Exact lookup accuracy counts keys with the correct value as their single
answer, with an abstention scored as missing. Evidence is checked against a
separate fixture locator annotation for the record, scope heading, entity,
field and value. Timings are from one local fixture run and exclude enrollment
and database writes. D includes positional diagnostics, probe execution and
candidate validation. The result measures the combined workflow. The fee-table
example also isolates the reorder probe's ability to reject a rule whose
as-is associations are correct. The repeated offers illustrate why currency
validation and quote matching alone leave some relationships ambiguous.

On known-template revisions D verified **14 of 16** annotated edges. On unseen
families it verified **8 of 12**. Repair recovered **2 of 3** attempted fields
for known templates and **4 of 6** for unseen families. The Firth lighting
fixture deliberately publishes two identical offer labels for one item. The
predicate-level gate withholds both items' sale prices, including one with a
usable label. The Orchard catalog supports internally consistent product-name
and series-code interpretations. The gate withholds its four edges. Both cases
lower coverage and count against recall.

The deterministic runs used **zero model calls**. A is unmeasured because no live
Hugging Face credentials were configured. With the inherited model dependencies
installed and credentials configured, `python -m drift_audit.benchmark --live` uses one model
adapter for A and D and writes a separate report with provider usage when supplied.
The live A prompt requests the shared field schema after the inherited
flattening/chunking step. Its loss of DOM information prevents exact location
scoring unless comparable evidence is available.

## Checks and scope

- `./.venv/Scripts/python -m pytest -q` passed 50 tests, with five Neo4j tests
  skipped in this default run.
- With `EVIDENCE_TEST_NEO4J=1`, `NEO4J_URI=bolt://127.0.0.1:17687` and the demo
  password, `./.venv/Scripts/python -m pytest -q -m neo4j` passed all five
  integration tests. This includes durable historical reads, source-level
  concurrency rejection, idempotent retries and the absence of rejected edges.
- `npm run check` and `npm run build` passed from `src/frontend`. The browser smoke
  script `node tests/drift/ui-smoke.mjs` exercised the local fixture workflow,
  including the Neo4j-backed path, inert evidence, review and mobile width.
  It uses Windows Edge and imports Playwright from the workspace's ignored
  `.tools` directory. To run it in a fresh checkout, install Playwright there
  with `npm install --prefix .tools playwright-core`.

The fee audit uses a single header row and simple cells, or explicit definition
pairs in repeated cards/lists. An `h2` supplies scope. Spanning cells, nested
records, ambiguous identities, conflicting labels, JavaScript-rendered content,
unknown aliases, and implicit or unsupported currencies need separate handling.
When an entire page loses its usable record structure the audit reports review.
Field-wide abstention can withhold otherwise sound edges on the same page.
The transformation suite checks specified effects under this grammar. A page can
still be consistently misleading, and the small synthetic benchmark cannot
establish field accuracy on public websites. The UI loads bundled originals.
The service can process an additional approved snapshot through the same
interface when its source and template family are provided.

The supplied HTML and CSV ingestion, Hugging Face model adapter and graph QA
remain the upstream project components. The revision storage conventions and
Research Studio shell come from earlier local extensions. This extension adds
the `drift_audit` parser, rule interpreter, probes, publication and scoped lookup,
the Svelte audit, the split corpus, and its benchmark and tests. Upstream credit
is recorded in [ATTRIBUTION.md](../ATTRIBUTION.md).
