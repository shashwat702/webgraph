"""Render the checked experiment artifact; never invent or rerun measurements."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
report = json.loads((ROOT / "reports/policy-experiments.json").read_text(encoding="utf-8"))
rows = report["budget_comparisons"]
parts = ["""# Recorded policy and verification results — 25 November 2026

These are **deterministic synthetic fixture-mode** results. They do not measure
real admissions policy accuracy, a paid model's latency/cost, or patent novelty.
The full artifact is [policy-experiments.json](../reports/policy-experiments.json)
and the strategy rows are available as [CSV](../reports/policy-experiments.csv).

## Extraction and claim lifecycle

All modes share the parser, extractor contract, typed schema, quote checking and
source publication lifecycle. Counts include extraction failures and retry work;
discrepancies are summed over published revision snapshots.

| Mode | Calls | Stale claims | Missing claims | Wrong scope | Wrong revision evidence | Elapsed ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
"""]
for row in report["extraction"]:
    parts.append(f"| {row['mode']} | {row['extractor_calls']} | {row['stale_claims']} | {row['missing_claims']} | {row['wrongly_scoped_claims']} | {row['wrong_revision_evidence']} | {row['elapsed_ms']:.3f} |\n")
full = next(r for r in report["extraction"] if r["mode"] == "full")
context = next(r for r in report["extraction"] if r["mode"] == "context")
parts.append(f"""
Contextual reuse avoided {full['extractor_calls'] - context['extractor_calls']} calls
({100 * (1 - context['extractor_calls'] / full['extractor_calls']):.2f}%) while matching
all expected claims. Text-only reuse fails closed when its old context cannot be
grounded in the new block, so its problem appears as missing claims rather than
publishing fabricated or wrongly scoped claims. This cheap fixture extractor is
not a proxy for provider cost or latency. Timings are one observed local run and
are not a statistical performance estimate.

The sequence includes heading-only and column-only edits, unrelated edits, moved
blocks, duplicated text under different scopes, second-source support and its
removal, missing-to-present requirements, conflicts, unsupported tables/scope,
failed extraction and retry. The permanent failure preserves the prior published
manifest; successful historical retries are idempotent in the behavioral tests.

## Decision recomputation

""")
d = report["decision_recomputation"]
parts.append(f"""| Strategy | Profiles evaluated | Decision and citation agreement | Elapsed ms |
| --- | ---: | ---: | ---: |
| Full recomputation | {d['full_profiles_evaluated']} | {d['decision_and_citation_agreement']}/{d['cohort']} | {d['full_elapsed_ms']:.3f} |
| Recorded dependencies | {d['dependency_profiles_evaluated']} | {d['decision_and_citation_agreement']}/{d['cohort']} | {d['dependency_elapsed_ms']:.3f} |

Vellore changed; 499 Chennai profiles were unrelated. These are **evaluation-core**
timings: both strategies exclude persistence and proof generation. The dependency
timing includes selecting affected profiles. Separate integration and browser checks
cover persisted impact events, old/new decisions and proofs. No production throughput
claim follows from this deliberately favorable scope distribution.

## Equal-budget verification

Each strategy starts with the same verified baseline cache, observed revisions,
cohort, deterministic extraction responses and proof rules. The reference refreshes
every observed unit and also checks its finalized results. Baseline preparation
calls are recorded separately. Strategy runtime includes planning, checkpoints,
decisions, proof generation and independent replay. A spent call means an attempt,
including a failed attempt; repeated use by another profile costs no extra call.

Shared-impact workload: 20 Vellore profiles need one cutoff verification, while
100 Chennai profiles need three complementary successful verifications.

| Budget | Source-order finalized | Largest-cohort finalized | Adaptive finalized |
| ---: | ---: | ---: | ---: |
""")
for budget in sorted({r["budget"] for r in rows}):
    values = {r["strategy"]: r["finalized_correct"] for r in rows if r["workload"] == "shared-impact" and r["budget"] == budget}
    parts.append(f"| {budget} | {values['source_order']} | {values['largest_cohort']} | {values['adaptive']} |\n")
parts.append("""
The heuristic wins at one and two calls and loses at three calls in this workload.
At four calls all strategies settle the entire cohort. It is not universally
better than a cohort-size heuristic and does not solve optimal budget allocation.

Selected one-call results (total runtime includes proof work):

| Workload | Strategy | Finalized correct | Pending | Calls | Runtime ms |
| --- | --- | ---: | ---: | ---: | ---: |
""")
for row in rows:
    if row["budget"] == 1:
        parts.append(f"| {row['workload']} | {row['strategy']} | {row['finalized_correct']} | {row['pending']} | {row['calls_spent']} | {row['elapsed_ms']:.3f} |\n")
incorrect = sum(r["incorrect_finalized"] for r in rows)
parts.append(f"""
Across all {len(rows)} workload/budget/strategy comparisons, incorrect finalized
decisions totaled **{incorrect}**. A conflict remains pending in the context workload
even with sufficient budget. In the little-sharing workload all strategies settle
the same number of independent profiles at each tested budget; there is no sharing
advantage. Persistent failure uses at most two charged attempts and never finalizes
its affected case. Zero-budget behavior is included in the machine-readable report.

The independent checker and fixture grammar make these controlled functional
results. They do not establish accuracy on free-form policy prose or sources
outside the pinned corpus. Proof generation can make an early-finalizing planner
slower in runtime even while it resolves more decisions at the same call budget.

## Completed checks

- **41 backend tests passed** with real local Neo4j enabled, covering the preserved
  evidence module plus policy/API/budget/proof behavior. Default fixture-only runs
  skip four explicitly enabled Neo4j tests.
- Real Neo4j publication CAS, immutable history, second-source support lifecycle,
  durable run resume, idempotent attempts and independent proof replay passed.
- Pending/missing/conflicting/unsupported evidence, scope ambiguity, header edits,
  duplicate/moved evidence, failed fetch/parse/extraction, missing-to-present watches,
  score/date boundaries, currency normalization and provenance refresh were checked.
- All 27 partial truth assignments of a finite mandatory-rule model were tested;
  each of its 20 accepted cases held across every modeled Boolean completion.
  Document OR and pending-waiver completion behavior were also checked.
- Cross-worker attempt reservation, an expired interrupted reservation, zero budget,
  retry limits, altered proofs/manifests/profiles/checkpoints and omitted dependency
  coverage were checked. The optional HF adapter's single-invocation/usage contract
  and response-tape fairness were checked with injected adapters, not live inference.
- Svelte check: **zero errors and zero warnings**. Production build: **passed**.
- Headless Edge passed the five-view policy walkthrough through
  `scripts/start-policy-demo.ps1` using real local Neo4j: one-click demo, old/new
  evidence, cited conflicts, eligibility, shared verification, proof replay,
  pending failure and a 390px mobile viewport. No browser runtime errors.
- The preserved 16-fixture evidence browser walkthrough also passed against that
  same local Neo4j launcher, including its final empty state and retry behavior.
- The one-command PowerShell launcher was exercised, not merely documented.
  Python compilation and Git whitespace checks passed. Work remains local and
  unpushed on `research/evidence-tracked-updates`, with no remote configured.

## Environment and unrun checks

Python {report['python']}; Neo4j Community 5.26.34; Neo4j driver 5.28.2. Compose pins
the tested image digest and disables usage reporting. Python/Node frontend
dependencies use the existing local environment and frontend lockfile. The build
emits an inherited Browserslist data-age notice; Starlette/httpx emits a deprecation
notice. Neither prevented validation.

**Not run live:** Hugging Face inference, provider billing/token accounting, actual
configured public university fetches, inherited model-backed CSV/HTML ingestion or
legacy QA/web fallback. No HF credentials were configured. Stubbed fetches and
adapter contract tests do not count as those live checks. No results were invented
for them. The separate HF response-tape option records actual provider usage when
available and distinguishes replayed logical attempts from paid calls.

Other limits include the explicit grammar and waiver model, per-source publication
CAS without distributed multi-source impact coordination, JSON record storage and
no production-scale/security evaluation. There was no prior-art search and no
patentability conclusion. See [POLICY_RESEARCH.md](POLICY_RESEARCH.md), the
[technical note](DEPENDENCY_AND_PROOF_NOTE.md), and [attribution](../ATTRIBUTION.md).
""")
(ROOT / "docs/POLICY_RESULTS.md").write_text("".join(parts), encoding="utf-8")
print("Wrote docs/POLICY_RESULTS.md from recorded experiment results")
