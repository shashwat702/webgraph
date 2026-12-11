# Dependency tracking, scheduling and proof mechanism

This note defines the implemented mechanism for technical and prior-art comparison.
It is not a novelty assertion or patentability opinion. The implementation uses
the supplied LLM-WebToGraph stack and the earlier contextual evidence prototype.

## Objects and invariants

- A source observation is immutable HTML plus normalized extraction units. Its ID
  binds source, revision label, HTML hash and parser identifier.
- A canonical lookup key hashes institution, campus, program, intake, round, kind
  and supported policy-model version. Both positive results and missing/conflict
  results are dependencies. Evidence occurrence identity additionally binds source,
  revision and block location; extraction identity does not.
- A run pin fixes a manifest of source observations, cohort snapshots, expression
  version, extraction configuration, starting cache digest and budget. It never
  substitutes a newer source silently.
- Each unresolved unit conservatively guards possible lookup keys. Guards cover
  missing scope and unsupported applicability; an older verified value does not
  cancel a pending guard. A disappeared unit contributes no new support.
- Each step reserves one durable attempt before invocation. Success is reusable
  across profiles; failure consumes an attempt. CAS plus idempotency request IDs
  prevent free retries. Recovery preserves already spent reservations.

## Recomputing after publication

Let `D(p)` be the recorded scoped lookups for profile `p`, including negative and
conflict watches. Let `C` be keys whose policy support/provenance signature changed.
The recomputation candidate set is `{p : D(p) intersects C}`. Recompute those
profiles against the new manifest and retain immutable old decisions. Equality of
normalized values does not suppress a provenance refresh. The present repository
derives this index in memory from recorded dependencies; it is not a distributed
incremental query engine.

This saves evaluation work when many profiles target unrelated scopes. The
500-profile fixture changes Vellore and keeps 499 Chennai profiles outside `C`.
When all scopes change or every profile shares an affected key, there is little
or no recomputation saving. Selection itself still costs work.

## Adaptive verification

Build an inverted index from guarded lookup keys to pending eligible unit groups.
Group profiles by equivalent unresolved keys and known rule outcomes. For each
unresolved profile let `R(p)` be its currently relevant eligible work. The score is
`sum(1 / |R(p)|²)` over unresolved profiles touched by a candidate unit. Recompute
scores after each result, remove settled profiles, and break ties by source/unit
order and fingerprint. A shared input is extracted once, then rebound and checked
at every occurrence.

This denominator rewards completion and complementarities rather than cohort size
alone. It does not predict unknown values, solve an optimal search problem, or
guarantee monotonic superiority over another ordering. The shared fixture exposes
both a one-call advantage and a three-call loss. The independent-scope workload
exposes the absence of a sharing advantage. Runtime includes the cost of planning
and proof replay, so cheap extraction can make the scheduler slower in wall time.

## Finality and checker

The expression is an AND of score, deadline and document requirements; a document
can be satisfied through OR-ed explicit alternatives. Unknown is distinct from
false. A verified false AND atom is decisive only if conservative pending guards
cannot alter it. A true OR branch can skip unresolved alternatives. Missing policy
evidence cannot itself become a false atom.

Every finalized case references a checkpoint and a content-hashed proof. The
checker independently enumerates the pinned extraction universe, reparses source
HTML, validates evidence, rebuilds guards and independently evaluates the rule
expression. It rejects incomplete unit coverage, stale manifests, altered profiles
or excerpts, and invalid decisive/skipped reasoning. It shares low-level schema
and quote validation with ingestion, but never invokes a model or imports the
planner/eligibility evaluator. Historical proofs remain tied to their own pin.

The accepted result is invariant across the unresolved truth completions of this
supported model, not across every conceivable real-world policy. A finite test
enumerates all 27 partial assignments of three mandatory atoms and every Boolean
completion for each accepted case; separate tests cover document alternatives.
Extraction accuracy is tested independently against authored expected claims.

## Questions for a future prior-art investigation

Compare the specific composition, rather than claiming its individual parts are
new. Useful comparison axes include incremental view maintenance with negative
dependencies, provenance and truth-maintenance systems, active acquisition under
budgets, adaptive scheduling with shared/complementary observations, three-valued
short-circuit evaluation, and proof-carrying/replayable decision systems.

Investigate what existing work already does with context-derived extraction
fingerprints, source-occurrence rebinding, closed-world pending guards, cohort-level
verification reuse, and reconstructible coverage certificates. A future technical
evaluation should compare stronger scheduling heuristics, workload distributions,
oracle error, observed source completeness and provider costs. No prior-art search
was performed here, and benchmark wins do not establish legal novelty.
