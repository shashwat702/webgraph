# Versioned Admissions Policy Intelligence and Budget-Aware Decision Verification

This local extension builds on the earlier evidence-tracked deadline prototype.
It connects revisioned admissions policies, cited lookup, deterministic eligibility,
dependency-based recomputation and budgeted evidence verification. All bundled
policies and applicants are synthetic. No cloud key is needed for the local demo.

The five-view walkthrough below records the earlier Research Studio interface.
The current app opens to **Data & graph**. The policy API and fixture tests remain available.

## Start the full local demo on Windows

From the repository root in PowerShell:

```powershell
python -m venv .venv
./.venv/Scripts/python -m pip install -r requirements-evidence.txt
Push-Location src/frontend
npm ci --no-audit --no-fund
Pop-Location
```

Start Docker Desktop in Linux-container mode. The existing Compose service runs
Neo4j Community on loopback ports 17474 and 17687 with a persistent local volume:

```powershell
docker compose -p evidence-research -f compose.evidence.yml up -d --wait --wait-timeout 90
./scripts/start-policy-demo.ps1
```

Open `http://localhost:5173`, choose **Policy desk** or **Open policy workspace**, then
**Load guided demo**. No separate data script or manual Cypher is
needed. The launcher starts the existing FastAPI and Svelte apps; keep its
terminal open and use Ctrl+C to stop its two servers. Startup logs are in the
ignored `.runtime/` directory. It refuses to replace an existing process on either
port. A fresh memory-only alternative is:

```powershell
./scripts/start-policy-demo.ps1 -Memory
```

The memory backend is explicitly ephemeral. Durable resume and historical records
across API restarts require Neo4j. For separate terminals, use
`./scripts/start-evidence.ps1` (or `-Memory`) and `npm run dev` in `src/frontend`.
The startup scripts select fixture extraction by default. Neo4j Browser is at
`http://localhost:17474`, Bolt `bolt://127.0.0.1:17687`, user `neo4j`, initial demo
password `evidence-local-only`. Set `EVIDENCE_NEO4J_PASSWORD` before the first
Compose startup to choose another password; changing the environment does not
change a password already stored in an existing volume. Explicit `NEO4J_URI`,
`NEO4J_USERNAME`, `NEO4J_PASSWORD`, and `NEO4J_DATABASE` support another local DB.

Python 3.14.4 and Node 24.15.0 were used for the recorded fixture run. The smaller
`requirements-evidence.txt` and the existing frontend lockfile are sufficient.
The original heavy model requirements are unnecessary for fixture extraction.

## Walkthrough: five connected views

### Sources and revisions

The one-click demo publishes Vellore and Chennai policies at a 70% cutoff and a
Trichy policy missing its document requirement. It records three synthetic
applicants, evaluates them, publishes Vellore's 75% revision, adds Trichy's missing
document policy, introduces a conflicting 70% source for Vellore, and records an
intentional failed ingestion. The impact view initially selects the cutoff flip.

Use the source view to publish any bundled revision, inspect HTML and job errors,
open a source's revision history, choose a before/after pair, or select a historical
manifest for the explorer. **Unsupported extraction audit** shows rejected units
and reasons. HTML is displayed as escaped text and never executed. Retrying a
successful revision is a no-op; it does not move a source back to that historical
revision. The one-click demo is also idempotent. To repeat the initial story from
an empty state, use a fresh memory process or a separate disposable database.

### Policy explorer

Specify institution, campus, program, intake, round and policy effective-on date.
The example scope is Synthetic University / Vellore / BSc AI / 2027 / General.
The demo date is 2027-06-01. Supported sample questions are:

- What is the minimum score?
- What is the application deadline?
- What is the application fee?
- Which documents are required?
- What waiver alternatives are allowed?

The API resolves a small validated intent and uses structured scope. It never
generates Cypher or fills an evidentiary gap with a model/web answer. Missing
scope, unsupported or ambiguous intents, missing evidence and conflicts have
separate statuses. Current incompatible values appear together with their
citations. Open a citation to inspect raw value, source, revision, observed time,
effective date, normalized block, table caption/headers/row label and offsets.
The relationship view shows the actual source→revision→evidence→claim→scope links.
Use the historical manifest selector to query old evidence without reactivating it.

### Eligibility simulator

Select or edit a synthetic profile. Evaluation includes score, application date
and supplied documents. Fees are displayed as information. A 72% Vellore profile
is eligible under 70%, ineligible under 75%, and needs review when those cutoffs
are simultaneously supported. An unrelated Chennai profile is unaffected by the
Vellore edit. Trichy's previously missing document policy selects its waiting
profile for reevaluation. The result lists each rule and citation and offers
proof inspection when finalized.

### Change impact

Choose a publication event or compare a pair in source history. The view identifies
changed lookup keys and the selected applicants, shows their previous dependency
statuses, and compares old/new decisions and evidence. A new revision can trigger
recomputation even when a normalized policy value stays unchanged: citations must
be rebound to its new occurrence. Earlier decisions and their original proofs
remain inspectable.

### Budget verification

Choose a scenario's observed revision set, a synthetic cohort, a strategy and a
call budget. Create a pinned run, inspect the next ranked unit, step once or run
the remaining budget. The default **shared-impact** workload has 20 Vellore
profiles one verification away from a decision and 100 Chennai profiles needing
three complementary verifications. One adaptive call finalizes the 20 Vellore
cases and is reused by every affected applicant.

Open an applicant to compare the previous pinned result with the current result.
The indexed refresh displays how many applicants were evaluated versus reused;
**Export offline audit bundle** packages the run for database-free replay. See
`DESIGN_AND_AUDIT.md` and `STUDIO_RESULTS.md` for the subsequent UI/architecture upgrade.
**Inspect decision proof → Replay independent checker** validates it from stored
snapshots. Open a pending case to see whether its blocker is pending extraction,
missing evidence, conflict or unsupported policy. The expired-deadline scenario
finalizes ineligible at zero budget despite a pending score edit. The failure
scenario consumes attempts and remains pending. Saved runs can be reloaded after
refreshing the workspace; with Neo4j they survive API restarts.

Every scenario begins with its own verified baseline cache. A previously verified
different scenario or an earlier interactive run cannot secretly eliminate its
changed-unit budget. Baseline preparation calls are shown separately. Baseline
final decisions also have replayable proofs. No partial verification run silently
publishes a source revision: its projection is specific to its pinned manifest.

## Supported policy model and normalization

`policy_graph/contract.py` defines the five-dimensional `Scope`, typed candidates,
applicant snapshots and version `admissions-and-or-v1`. The four primary claims
are `MINIMUM_SCORE`, `APPLICATION_DEADLINE`, `APPLICATION_FEE` and
`REQUIRED_DOCUMENT`; `WAIVER` adds explicit document alternatives.

The controlled grammar uses explicit headings such as `Institution: Synthetic
University`, `Campus: Vellore`, `Program: BSc AI`, `Intake: 2027`, `Round: General`
and optional `Effective from: 2027-01-01`. Paragraphs use these forms:

```text
Minimum score: 75%.
Application deadline: 2027-06-30.
Application fee: INR 1,200.00.
Required documents: Transcript; English test.
Waiver alternatives: English test => Medium of instruction certificate.
```

Use `Required documents: none` for a verified empty requirement list and `Waiver
alternatives: none` for verified absence of modeled alternatives. A missing waiver
policy is not equivalent to `none` when a waiver could change the outcome.

Code normalizes percentages into [0,100], ISO dates with real calendar validation,
and explicit INR/USD/EUR/GBP amounts with Decimal into two-decimal strings. Fee
values are bounded to the prototype's documented maximum of one billion currency
units. Document names are case-folded sets. Scope identity strips surrounding
whitespace and case-folds; there is no entity alias resolution. Original value
strings remain in evidence. Fees cannot alter eligibility in this model.

Eligibility is a three-valued expression:

```text
(score >= verified minimum)
AND (application day <= verified deadline)
AND for each required document:
    (document supplied OR any explicitly modeled alternative document supplied)
```

Exact cutoff and deadline days are inclusive. Dates have day precision; no local
closing-hour/timezone model is inferred. Missing requirements are unresolved, not
false. A verified false mandatory condition settles an AND only if pending units
cannot change that condition or its applicability. A supplied document can settle
its OR while waiver verification remains pending. Other unresolved branches are
recorded as skipped in the proof. Multiple current incompatible values at the
same latest applicable effective date are conflicts. Future policies do not apply
before their effective date. Source observation/retrieval time is stored separately
and is never substituted for policy effective time.

## Revision, evidence and storage design

The earlier parser, canonical JSON hashing, extraction configuration and official
Neo4j driver are reused. The shared block parser now includes table captions.
The policy wrapper retains visible prose outside supported tags as an unsupported
unit instead of silently dropping it. Unknown layouts/applicability widen coverage
across the cohort. Simple rectangular tables require one header row, unique column
headers and explicit `th scope="row"` row labels; merged/multilevel/nested tables
remain unsupported.

Canonical extraction input is exactly text, enclosing heading path, caption,
associated column headers, row label and issue state. Its fingerprint includes
parser, prompt, schema, model and settings identifiers. It excludes source, revision
and location. Both the fixture extractor and the existing HF model adapter receive
that same input. Reused candidates are validated and rebound against every new
occurrence. Scope, effective-date and raw-value quotes require exact offsets into
the stored normalized fields. Incomplete scope, unsupported expressions and invalid
model outputs are audited and excluded from claim support.

Observed HTML is immutable with content hash, source, revision, retrieval time and
observation time. A completed policy publication uses a Neo4j source write lock
and expected-version check inside the write transaction, then atomically creates
revision, claims, evidence, cache and the current pointer. Failed fetch, parse,
extraction or stale publication leaves the old pointer in place. Historical
retries cannot reactivate old support. Active evidence is selected from each
source's current revision, preserving support from another current source.

```mermaid
flowchart LR
  Source[PISource] -->|PI_HAS_REVISION| Revision[PIRevision]
  Revision -->|PI_HAS_EVIDENCE| Evidence[PIEvidence occurrence]
  Evidence -->|PI_SUPPORTS| Claim[PIClaim normalized value]
  Claim -->|PI_IN_SCOPE| Scope[PIScope: institution campus program intake round]
  Profiles[Immutable profile snapshots] --> Dependencies[Positive dependencies and missing/conflict watches]
  Revision --> Change[Changed lookup keys]
  Change --> Dependencies
  Dependencies --> Decisions[New decision records; old records retained]
```

Observation, job, profile, decision, impact event, run pin, mutable run state,
checkpoint and proof records are persisted in namespaced `PIRecord` collections.
This JSON-backed record layer favors inspectability over a production graph
ontology. `PI*` labels do not replace the earlier `EG*` graph or inherited generic
CSV/HTML nodes. Every read query is fixed and parameterized. The policy routes
accept no arbitrary Cypher. A failed post-publication impact job is marked
`impact_pending`; retrying that immutable publication resumes the same event.

## Exact dependency and scheduling mechanisms

Each decision records five scoped lookup keys, including lookups returning missing,
conflicting or unsupported evidence. The key hashes normalized scope, claim kind
and policy model version. A publication compares old and new evidence projections,
including normalized values and provenance. Profiles are selected by intersecting
changed keys with their recorded dependencies. This handles additions and missing
evidence becoming present, removals, conflicts, and citation changes. Selection is
conservative: some recomputations keep the same eligibility status.

Before verification, each unit receives a conservative set of possible lookup
keys. Well-formed explicit rules can narrow kind and fully supplied scope. Missing
scope widens over compatible cohort scopes, ambiguity includes every matching
scope, and unknown applicability/layout widens all kinds over the cohort. Pending
or unsupported units guard those lookups even if an older verified source supports
a value. Deletions remove support from the new projection without consuming an
extraction call.

The planner groups equivalent unresolved condition sets and builds an inverted
index from lookup keys to eligible pending/failed units. Let `R(p)` be the current
set of relevant eligible unit groups for unresolved profile `p`. Its deterministic
score for unit `u` is:

```text
score(u) = SUM over unresolved p touched by u of 1 / |R(p)|^2
```

This values shared evidence while favoring applicants closer to completion. Twenty
one-unit cases score 20; 100 three-unit cases contribute about 11.11 to each unit.
The denominator changes after each result, so complementary work is reconsidered.
Ties follow deterministic source/unit order, then fingerprint. This is a heuristic,
not a globally optimal budget allocation algorithm. Source-order and largest-
affected-cohort baselines share the same parser, evidence validation and proof rules.

Successful input groups are shared across every matching occurrence and profile.
Finalized profiles leave the planner's remaining-work set. Failed attempts can be
retried up to two total attempts per unit, subject to the remaining budget. A
durable CAS reservation increments spent calls **before** each extraction attempt;
failure never refunds it. Step request IDs are idempotent. An inflight reservation
is not reissued by another worker during its 60-second lease. After interruption,
an expired lease can be retried with a new explicit step request, spending another
attempt; the original reservation stays charged. A crash after payment but before
recording a response may lose useful work, but cannot create a free retry.

The run stops when all decisions settle, eligible work is exhausted, or the hard
attempt budget is used. Zero-budget runs can settle from verified cache evidence
or a decisive verified branch. Missing evidence without an eligible unit and
verified conflicts remain unresolved. The interactive fixture and tested single-
invoke HF contract count every explicit attempt. Actual provider-internal billing
or opaque transport retries still require live instrumentation; those have not
been certified by this local fixture run.

## Independent replay guarantee

Each finalized decision contains an immutable profile/cohort snapshot, policy model
version, source manifest, checkpoint of verified and pending units, decisive rule
outcomes, evidence IDs and skipped branches. `checker.py` does not import the
planner or decision evaluator. It:

1. Verifies proof/checkpoint hashes and the pinned manifest/profile/model.
2. Binds immutable observation IDs to HTML hashes, reparses HTML and checks blocks.
3. Rebuilds the complete extraction-unit universe; omission of a pending unit is
   an error, not evidence that it cannot matter.
4. Revalidates quotes/offsets and reconstructs guarded policy lookup results.
5. Independently interprets the AND/OR model and checks the claimed decisive
   outcomes, evidence and skipped branches.

Historical replay uses the original pin, not the latest source pointer. Changing
the current graph therefore does not invalidate a valid historical result. Using
old evidence under a different manifest, altering an excerpt/profile, dropping
coverage or claiming an outcome not settled by the model is rejected. These are
content-integrity checks, not external digital signatures or a defense against an
administrator rewriting an entire database and all external references.

**Guarantee:** an accepted final decision cannot be changed by unresolved branches
under the supported versioned rule model and validated evidence in that run's
pinned corpus. It does not prove that source text is true, that the corpus contains
every relevant source, that arbitrary natural language was extracted correctly,
or that a real applicant will be admitted. Extraction correctness is measured
separately against hand-labeled fixtures. Finite tests enumerate all 27 partial
truth assignments of a small mandatory-rule model and all completions of its
accepted cases; document-OR and pending-waiver behavior are tested separately.

## Reproduce tests and experiments

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
./.venv/Scripts/python -m pytest -q
# With the bundled Neo4j service running:
$env:NEO4J_URI = 'bolt://127.0.0.1:17687'
$env:NEO4J_PASSWORD = 'evidence-local-only'
$env:EVIDENCE_TEST_NEO4J = '1'
./.venv/Scripts/python -m pytest -q -W ignore::DeprecationWarning
./.venv/Scripts/python -m policy_graph.experiments
Push-Location src/frontend
npm run check
npm run build
Pop-Location
```

The report is `reports/policy-experiments.json`, with a CSV companion. It compares:

- Full block extraction, text-only cache and contextual cache over hand-labeled
  revisions, including retries, context edits, movement, duplicates and support
  lifecycle. Text-only stale context is rejected, so its failure appears as missing
  claims. Counts aggregate discrepancies over successive published snapshots.
- Full versus dependency-based evaluation for 500 profiles, with 499 unrelated
  profiles. Both use the same policy projection/evaluator; this evaluation-core
  timing excludes persistence and proof generation for both strategies.
- Full-refresh reference and three strategies at budgets 0–4 on shared evidence,
  little-sharing, column-context/conflict and persistent-failure workloads. Every
  strategy starts with the same baseline cache and cohort and uses identical
  deterministic responses. Runtime includes planning, checkpoints and proof
  checking, but excludes separately reported baseline preparation. Finalized
  decisions are compared with the full-refresh result and replayed.

The corpus is already bundled. `policy_graph/corpus.py` declares separately
authored normalized expected labels; `fixtures/expected-claims.json` exposes them
without running an extractor. `python -m policy_graph.corpus` reconstructs HTML and
labels for maintainers and is not part of ordinary demo startup.

For optional real-browser checks, start a fresh memory API/UI, then:

```powershell
npm install --prefix .tools --no-save --package-lock=false --no-audit --no-fund playwright-core
node tests/policy/ui-smoke.mjs
node tests/evidence/ui-smoke.mjs
```

These use an existing Microsoft Edge installation. The policy walkthrough is
idempotent; the older evidence walkthrough expects an initially empty evidence
module. Neo4j integration tests use unique synthetic sources, exercise real CAS
publication and persistent budget/proof replay, and retire their test source nodes.
Inactive test record/cache/claim nodes may remain; use a disposable database.

## Optional Hugging Face mode

`PolicyHuggingFaceExtractor` reuses `app.llm.Llm` and its configured HF model builder.
It invokes the built chat model directly once per reservation, rather than using
the inherited three-attempt application retry wrapper. Keep HF keys in environment
variables. With the original model dependencies installed in an appropriate
environment, select `POLICY_GRAPH_EXTRACTOR=hf` for manual startup or
`./scripts/start-policy-demo.ps1 -PolicyExtractor hf` for the launcher. Fixture mode
remains the default. Existing CSV/QA still use their original adapters and settings.

The optional experiment command is:

```powershell
./.venv/Scripts/python -m policy_graph.experiments --extractor hf --output reports/policy-live-hf.json
```

That records provider outputs and replays the same response tape to make strategy
comparisons fair. Planner budgets there count logical replay attempts, while actual
provider calls and provider-reported token usage are reported separately. Unknown
usage stays null. It does not silently replace malformed live output with fixture
claims. Interactive HF verification calls the provider directly, without this tape.
Live inference latency, billing behavior and real-world extraction accuracy have
not been verified because no HF credentials were configured. Model services or
local LoRA weights changing under a stable identifier require an operator-managed
new extraction contract; automatic weight revision pinning is not implemented.

## Inherited functionality, attribution and limits

Original CSV ingestion, flattened HTML ingestion, generic Neo4j dumping, Streamlit
code and the original QA entry point are retained. Main FastAPI integration adds
the research router, keeps legacy imports lazy, and corrects the old always-true
Neo4j health flag by probing only an explicitly configured URI. A memory demo can
correctly show Neo4j disconnected while its research modules work. Existing live
model/QA and inherited Aura credentials were not exercised. The original supplied
requirements also omit some imported optional model packages; see the earlier
guide before setting up that separate legacy environment.

The research extension is intentionally bounded: explicit policy grammar, simple
tables, day-level dates, string scope identity, and document-based waivers. It does
not support arbitrary waiver conditions, free-form conditional admissions policy,
PDF/JavaScript rendering, natural-language dates, timezones, aliases, fees as an
eligibility rule, a universal optimizer, or production access control. Unsupported
changes stay unresolved instead of being guessed. The local API should bind to
loopback. Public fetching is opt-in through `policy_graph/public_sources.json`
entries `{"id":"name","url":"https://public-host/path"}`; requests cannot supply
arbitrary URLs. Fetches are HTML-only, size/time bounded, reject private addresses
and cross-host redirects. Real public pages have not been network-tested here.

Publication CAS is per source. The local singleton serializes ingest/impact work;
a distributed multi-source event coordinator and global snapshot isolation are
not implemented. Compare results pin explicit manifests and do not claim a global
transaction over unrelated simultaneous writers. Observations, records and cache
have no retention cleanup. JSON-backed records and exhaustive replay are designed
for inspection, not production-scale throughput. Heuristic scheduling can lose to
baselines at some budgets, and proof work can dominate cheap fixture extraction.

See [POLICY_RESULTS.md](POLICY_RESULTS.md) for actual results, and
[DEPENDENCY_AND_PROOF_NOTE.md](DEPENDENCY_AND_PROOF_NOTE.md) for prior-art comparison
axes. [ATTRIBUTION.md](../ATTRIBUTION.md) preserves the upstream contribution
boundary. All changes remain on a local branch with no remote, push or deployment.
Patent novelty and patentability are open questions; no such claims are made.
