# Evidence-Tracked Knowledge Graph Updates for Changing Web Pages

A local research prototype for university admissions and scholarship deadlines.
All bundled pages are synthetic `synthetic.example` documents. They are not
admissions advice. No web pages are fetched by this module.

The browser walkthrough below records the earlier research interface. The current
app opens to **Data & graph**. The evidence API and fixture tests remain available.

## Research question and contribution

Can extraction reuse remain correct when a fact's text is unchanged but its
meaning-bearing context changes? The prototype compares full reprocessing, a
text-only cache and a cache of the exact contextual extraction input. It couples
that comparison to validated evidence and a source revision lifecycle.

Example: `Application deadline: 2027-06-01.` moves from `Campus: North` to
`Campus: South` through a heading-only edit. The new input changes even though
the sentence does not. A scholarship table similarly changes admissions cycle
through a column-header edit while its date cell stays unchanged.

The contribution is the integrated, testable prototype and controlled evaluation.
It is not a claim that context-aware caching, provenance or graph revisioning
are individually novel. Patent novelty remains open; no prior-art search,
patentability opinion or legal conclusion is supplied.

## Inherited behavior and repository trace

| Component | Supplied behavior | Extension |
| --- | --- | --- |
| `src/app/main.py` | FastAPI HTML/CSV background tasks, QA, health | Opt-in `/evidence` routes; legacy imports deferred until called |
| `src/app/llm.py` | HF Qwen adapter, retries, optional local LoRA, JSON fallback | Reused lazily by `HuggingFaceExtractor`; original implementation retained |
| `src/services/Identity_retrival_for_html.py` | Local/remote HTML, BeautifulSoupTransformer flattening, overlapping text chunks | Retained; new deterministic parser is isolated |
| `src/services/Identity_retrival_for_csv.py` | CSV batches of 10, extraction, graph dumping | Retained |
| `src/datalayer/Neo4jDumper.py` | Official Neo4j driver and LangChain graph; MERGE generic nodes/relationships | Retained; evidence backend reuses the official driver with dedicated labels |
| `src/services/cypher_qa.py` | Generated Cypher, web-search and model fallback | Retained; evidence panel uses fixed parameterized queries exclusively |
| `src/frontend/src/lib/api/client.ts` | Existing localhost API client | Retained; typed `evidence.ts` client added |
| `src/frontend/src/App.svelte` | HTML/CSV, query and result panels | Opt-in research module added above existing panels |

The generic graph model does not represent revisions, evidence or retirement;
putting this lifecycle into its existing MERGE calls would change inherited
semantics. Evidence nodes use `EGSource`, `EGRevision`, `EGOccurrence`, `EGClaim`
and `EGCache`. The module does not delete or update generic ingestion nodes.
The existing QA route can still generate Cypher and fall back to the web; the
evidence UI does neither. Its empty state reports no supporting evidence.
The health route now probes explicitly configured Neo4j connection variables;
a memory demo can show Neo4j disconnected while its research state is usable.

## Windows PowerShell setup

Run from the repository root. Python 3.11+ and Node 18+ are intended; the
recorded run used Python 3.14.4 and Node 24.15.0 on Windows. Dependencies require
network access for their initial installation; fixture extraction needs no keys.

```powershell
python -m venv .venv
./.venv/Scripts/python -m pip install -r requirements-evidence.txt
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
./.venv/Scripts/python -m pytest -q
./.venv/Scripts/python -m evidence_graph.benchmark
```

`requirements-evidence-lock.txt` records the exact reference environment including
transitive dependencies. `pytest.ini` makes the new behavioral tests the default.
The inherited `tests/smoke` files are import scripts requiring the optional full
legacy environment; they are not passed off as behavioral regression tests.

### Local Neo4j

Start Docker Desktop in Linux-container mode, then:

```powershell
docker compose -p evidence-research -f compose.evidence.yml up -d --wait --wait-timeout 90
docker compose -p evidence-research -f compose.evidence.yml ps
./scripts/start-evidence.ps1
```

Open Neo4j Browser at `http://localhost:17474`, connect to
`bolt://localhost:17687`, user `neo4j`, password `evidence-local-only`.
These intentionally distinct ports avoid an existing local Neo4j instance.
The service binds to loopback, disables Neo4j usage reporting, and uses a named local volume. Set
`EVIDENCE_NEO4J_PASSWORD` before the first Compose startup to choose another
password; the start script reads it. Changing `NEO4J_AUTH` does not change a
password already stored in an existing volume.

The backend can also connect to Neo4j Desktop: set `NEO4J_URI`,
`NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE` to your local database before
running the start script. The evidence module does not read inherited Aura
credentials. Stop this demo service with:

```powershell
docker compose -p evidence-research -f compose.evidence.yml stop
```

For an ephemeral demo without Neo4j, use `./scripts/start-evidence.ps1 -Memory`.
The UI explicitly labels this storage `memory (ephemeral)`; it resets on restart.
Do not use multiple API workers with the memory backend.

### Frontend

In a second PowerShell terminal:

```powershell
Set-Location D:\LLM-WebToGraph-main\src\frontend
npm ci --no-audit --no-fund
npm run check
npm run build
npm run dev -- --host 127.0.0.1
```

Open `http://localhost:5173` and select **Open evidence research module**.
The backend binds to `127.0.0.1:8000`. Existing frontend services continue to
use that API. The module is disabled unless `EVIDENCE_GRAPH_ENABLED=1`.

The start script selects deterministic fixture extraction. For manual startup:

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
$env:EVIDENCE_GRAPH_ENABLED = '1'
$env:EVIDENCE_GRAPH_BACKEND = 'memory' # or neo4j with the variables above
$env:EVIDENCE_GRAPH_EXTRACTOR = 'fixture'
./.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The standalone `evidence_graph.api:app` entrypoint exposes only research routes.
Legacy HTML/CSV/QA still need the original requirements and their configuration.
The supplied full requirements omit `peft`, `langchain-neo4j` and
`duckduckgo-search`, which their source imports; install those in a separate
legacy environment if needed. Live legacy ingestion/QA was not validated here.

### Optional integration and browser checks

With the bundled Neo4j service running:

```powershell
$env:NEO4J_URI = 'bolt://localhost:17687'
$env:NEO4J_USERNAME = 'neo4j'
$env:NEO4J_PASSWORD = 'evidence-local-only'
$env:EVIDENCE_TEST_NEO4J = '1'
./.venv/Scripts/python -m pytest -q -W ignore::DeprecationWarning
```

The integration tests use uniquely prefixed test sources and remove those source
histories afterward. Inactive test claim/cache nodes may remain; use a disposable
database. Default tests skip integration unless explicitly enabled.

For browser checks, start a fresh memory API and the frontend as above. With
Microsoft Edge installed, run from the repository root:

```powershell
npm install --prefix .tools --no-save --package-lock=false --no-audit --no-fund playwright-core
node tests/evidence/ui-smoke.mjs
```

The browser walkthrough needs an empty memory graph. Restart the memory API before
repeating it. `.tools` is ignored by Git and is not a frontend dependency.

## Short demo walkthrough

Start with a fresh demo volume or a fresh memory process. Ingest fixtures in
numeric order. Merely selecting a fixture shows escaped HTML, never executes it.

1. **01 → 02:** the identical deadline sentence changes campus through its
   heading. Compare the retired North claim and added South claim. Open both
   evidence records to see the different source revision and heading path.
2. **03 → 04:** unrelated text changes, then the deadline moves. The moved block
   reuses extraction and gains a new occurrence at `block:1` in the new revision.
3. **05:** duplicate deadline text in West has independent heading context and
   evidence. It must not acquire South's identity.
4. **06 → 07:** the identical scholarship date cell changes cycle from 2027 to
   2028 because only its column header changes. The example deliberately leaves
   the date's calendar year unchanged to isolate the context effect.
5. **08 → 09 → 10:** two sources support South. Removing one keeps South active;
   removing the final support retires it. Historical evidence is still available.
6. **11:** West has June 1 and June 15 support. Both dates and both sources appear
   as a conflict; no date is selected as the truth automatically.
7. **12:** the first click fails on a synthetic extraction outage. The current
   graph remains unchanged. Click again to publish June 20 atomically. Click
   again to demonstrate idempotence with zero extraction calls.
8. **13 → 16:** retire the conflicting source, audit the rejected merged table,
   and remove the remaining support. The explicit empty state appears.

Use **Stored revisions** to inspect old blocks, unsupported output and source
HTML. **Save comparison JSON** downloads the current before/after record locally.
Refresh reloads current graph state. Re-ingesting an older already-published
revision is a no-op; it cannot roll the current source backward. To repeat a
demo from its beginning, use a new memory process or a separate fresh database.

## Canonical input, cache and evidence

`parser.py` emits paragraphs, list items and simple table data cells in document
order, with deterministic ordinal locations. Text is NFC normalized with
whitespace collapsed. Locations identify occurrences within a revision, not
stable semantic IDs across revisions.

Each model input is exactly `{text, heading_path, column_headers, row_label,
issue}`. For cells, `column_headers` contains the associated column header and
`row_label` is the explicitly marked row heading. The model is given no location,
URL, source revision, surrounding unsent text or hidden extraction attributes.

The context cache hashes canonical JSON of that input plus parser, prompt,
schema, model and extraction settings identifiers. The text baseline hashes only
block text plus those same identifiers. Full mode always invokes the extractor.
Contract changes must bump their identifier; a model service changing weights
under a stable model ID requires an explicit new model identifier.

Outputs have typed `APPLICATION_DEADLINE` or `SCHOLARSHIP_DEADLINE`, campus,
program/scholarship subject, admissions cycle and ISO date. Claim identity is
case-insensitive over kind/campus/subject/cycle; date is a separate canonical
variant. Context spelling and normalized spacing otherwise matter.

Evidence includes a normalized field name, exact quote, and zero-based Unicode
character offsets `[start,end)`. Campus, subject and cycle quotes must contain
their explicit labels; this prevents using a date's year as cycle evidence.
The deadline must be grounded in block text. Code checks offsets, quotes and
claim values, including every cache reuse. Invalid extractions are recorded in
`unsupported` and excluded from claim support. This is lexical validation within
the controlled grammar, not general semantic entailment verification.

Reused candidates are never reused occurrence records. Source, revision,
location and occurrence ID are rebuilt for the current block, and evidence is
resolved there. Extractor exceptions publish nothing and persist no staged
cache entries. A successful revision may contain audited unsupported candidates;
these are intentionally excluded, not silently carried forward.

## Publication and graph lifecycle

```mermaid
flowchart LR
  HTML[HTML revision] --> Parser[Blocks plus supplied context]
  Parser --> Fingerprint[Versioned input fingerprint]
  Fingerprint --> Cache[Lookup or extraction]
  Cache --> Validate[Resolve evidence against new blocks]
  Validate --> Tx[Atomic compare-and-swap publication]
  Tx --> Source[Source current revision pointer]
  Source --> Revision[Stored revision]
  Revision --> Occurrence[Evidence occurrences]
  Occurrence --> Claim[Canonical date variants]
```

Extraction runs before the write transaction. The transaction first locks the
source by incrementing a property with a direct read/write dependency, then
checks its expected integer version. This follows Neo4j's documented
[locking guidance](https://neo4j.com/docs/operations-manual/current/database-internals/concurrent-data-access/).
Revision, raw HTML, normalized blocks, evidence, canonical claims, cache and the
current pointer are published in one transaction. Uniqueness constraints and
stable IDs make transaction retries idempotent. A stale competing publication
rolls back instead of overwriting the newer pointer.

A source revision label is immutable: reusing it with different HTML or contract
is a collision. Retrying identical current or historical content is a no-op.
Only evidence reached through each source's current revision counts as active.
Retirement needs no global mutable `claim.active` flag, which avoids cross-source
lost support. Removing one occurrence or source leaves other current support
intact. Historical revisions and canonical claims remain queryable.

`/evidence/state`, `/history`, `/revision`, `/fixture`, `/fixtures` and `/ingest`
accept typed parameters; the backend's Cypher read strings are fixed and all
values are passed separately. No arbitrary Cypher endpoint exists in this module.

## Evaluation

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
./.venv/Scripts/python -m evidence_graph.benchmark --repeats 5 --output reports/evidence-benchmark.json
```

All modes use the same parser, extractor, hand-authored expected labels, schema,
validation and lifecycle. Every mode starts with an empty reference backend and
fresh cache. A common parser/schema warmup precedes timing. The report records
five samples and their median. Time covers ingestion, evaluation and an
idempotent retry, including parsing and Python copies; it does not estimate
network model latency or Neo4j performance.

For each published fixture, compare the entire currently supported claim set
against `fixtures/manifest.json`. Separately compare evidence multisets including
source, revision, location, heading path, column header and row label; resolve
quotes against the stored normalized revision. Counts sum discrepancies over
snapshots, so a persistent missing claim contributes at multiple steps. Calls
include the deliberately failed extraction and the work required to retry it.
Every successful revision is also retried with zero additional calls.

See [EVIDENCE_RESULTS.md](EVIDENCE_RESULTS.md) and the machine-readable report for
the measured run. Expected labels were authored separately from extraction;
`scripts/create_evidence_fixtures.py` can reconstruct the bundled corpus without
calling the parser or extractor.

### Optional live Hugging Face evaluation

Use a separate environment with the original model dependencies and a configured
`HF_TOKEN` or `HUGGINGFACEHUB_API_TOKEN`. `HuggingFaceExtractor` calls the existing
`app.llm.Llm` adapter with the same contextual input and typed claim contract:

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
./.venv/Scripts/python -m evidence_graph.benchmark --extractor hf --repeats 1 --output reports/evidence-hf.json
```

That command sends synthetic fixture text to the provider; it is an explicit
optional live run. Provider usage metadata is recorded verbatim when supplied;
missing token usage is `null`, never estimated from character counts. Internal
adapter retry token counts are unavailable when a failed attempt returns none.
The synthetic fail-once marker is a deterministic extractor behavior, so the
HF run does not claim to simulate a provider outage. Live malformed responses
fail the run; they are not replaced with fixture results.

## Limits and remaining verification

- Scope is explicit campus, program/scholarship and cycle labels with ISO dates.
  No natural-language date parsing, timezone deadlines, alias resolution or
  campus disambiguation from outside the supplied block context is implemented.
- Table support requires one complete header row, rectangular data, unique
  nonblank column headers, and a first cell explicitly marked `th scope="row"`
  per row. Row/column spans, nested tables, multilevel headers, explicit HTML
  `headers` associations and ambiguous layouts are rejected and audited.
- Paragraph/list extraction ignores arbitrary div-only text, captions, CSS and
  JavaScript rendering. Script/style/template/hidden nodes are removed; CSS-based
  visibility is not evaluated. Synthetic fixtures deliberately fit this parser.
- No dependency graph for arbitrary unsent context, distributed crawl ordering,
  automatic re-ingestion scheduler, authentication, retention cleanup or
  production deployment is implemented. Local revision ordering is supplied by
  expected version; revision labels themselves have no chronological ordering.
- The cache is persistent in Neo4j and process-local in memory. The deterministic
  fail-once marker resets on process restart. Only the context cache is exposed
  for publication through the UI; deliberately incorrect baselines are benchmark
  modes, not publishing options in the demo UI.
- Full revision payloads are stored as JSON properties for convenient inspection;
  this trades space and query granularity for prototype simplicity. The UI diff
  compares complete evidence and can report a provenance change without a date
  change. Before/after captures are sequential reads and can include another
  client's publication; they are not a global multi-source transaction snapshot.
- Model ID and extraction identifiers must be managed explicitly. The inherited
  HF adapter may load local LoRA weights; changing weights or providers under a
  stable identifier requires bumping the contract to avoid reuse.
- Fixture metrics are controlled functional evidence, not general LLM accuracy,
  cost savings, scalability, real admissions validation or patent novelty.
- Verified and pending checks are listed in the results document. Live HF and
  legacy ingestion/QA require their own configured environments.

## Attribution

See [ATTRIBUTION.md](../ATTRIBUTION.md). All work is local and unpushed. The
existing supplied README and notices are preserved. The local baseline records
the supplied snapshot, not upstream history.
