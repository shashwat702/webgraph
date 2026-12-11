"""Fixture experiments. Rebuild each strategy from the same pinned initial cache."""
import argparse
import csv
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import platform
from time import perf_counter
from evidence_graph.models import canonical, digest
from .checker import check_proof
from .contract import CONFIG, KINDS, lookup_key
from .corpus import BASE_RULES, BASE_SCOPE, FIXTURES, SCENARIOS, fixture, headings, html, profile
from .decisions import evaluate
from .extractor import PolicyFixtureExtractor, PolicyHuggingFaceExtractor
from .projection import build_projection, observation_units, resolve_unit
from .service import IngestionFailure, PolicyService
from .store import MemoryPolicyStore


def claim_signature(claim):
    return canonical({k: claim[k] for k in ("kind", "scope", "value")})


EXTRACTION_SEQUENCE = ["vellore-70", "chennai-70", "vellore-75", "vellore-move", "vellore-unrelated",
    "heading-vellore", "heading-chennai", "table-2027", "table-2028", "duplicate-context", "second-70",
    "vellore-no-score", "support-removed", "conflicting-75", "conflict-removed", "trichy-missing",
    "trichy-documents", "unsupported-table", "ambiguous-scope", "failure", "vellore-retry"]


def extraction_experiment(mode, extractor_factory=PolicyFixtureExtractor):
    service = PolicyService(MemoryPolicyStore(), extractor_factory())
    current, rows = {}, []
    for fixture_id in EXTRACTION_SEQUENCE:
        f = fixture(fixture_id)
        before_calls, started = service.extractor.calls, perf_counter()
        before_manifest = service.current_manifest()
        version = service.store.source_state().get(f["source"], {}).get("version", 0)
        failed = False
        try:
            service.ingest(f["source"], f["revision"], html(fixture_id), version, mode=mode, recompute=False)
        except IngestionFailure:
            failed = True
            if service.current_manifest() != before_manifest:
                raise AssertionError("Failed extraction modified publication")
            if fixture_id == "vellore-retry" and extractor_factory is PolicyFixtureExtractor:
                service.ingest(f["source"], f["revision"], html(fixture_id), version, mode=mode, recompute=False)
            else:
                if fixture_id != "failure": raise
        if fixture_id != "failure":
            current[f["source"]] = f
        expected = {claim_signature(c) for item in current.values() for c in item["expected"]}
        actual, wrong_scope, wrong_evidence = set(), 0, 0
        for source, state in service.store.source_state().items():
            published = service.store.published(state["publication"])
            for unit in published["units"].values():
                for occurrence in unit["occurrences"]:
                    actual.add(claim_signature(occurrence["claim"]))
                    if occurrence["source"] != source or occurrence["revision"] != current[source]["revision"]:
                        wrong_evidence += 1
                    if not any(label["scope"] == occurrence["claim"]["scope"] and label["kind"] == occurrence["claim"]["kind"] for label in current[source]["expected"]):
                        wrong_scope += 1
        rows.append({"fixture": fixture_id, "extractor_calls": service.extractor.calls - before_calls,
            "stale_claims": len(actual - expected), "missing_claims": len(expected - actual),
            "wrongly_scoped_claims": wrong_scope, "wrong_revision_evidence": wrong_evidence,
            "failure_preserved_publication": failed or None, "elapsed_ms": round((perf_counter() - started) * 1000, 3)})
    return {"mode": mode, "extractor_calls": service.extractor.calls, "steps": rows,
        **{k: sum(r[k] for r in rows) for k in ("stale_claims", "missing_claims", "wrongly_scoped_claims", "wrong_revision_evidence", "elapsed_ms")},
        "provider_reported_usage": service.extractor.usage or None}


def prepare_workload(name, extractor_factory=PolicyFixtureExtractor):
    service = PolicyService(MemoryPolicyStore(), extractor_factory())
    if name == "little-sharing":
        baseline, observed, profiles = [], [], []
        for i in range(12):
            scope = {**BASE_SCOPE, "program": f"Independent program {i:02}"}
            source = f"https://synthetic.example/independent/{i:02}"
            text = headings(scope) + "".join(f"<p>{a}: {b}.</p>" for a, b in BASE_RULES)
            baseline.append(service.observe(source, "r1", text))
            observed.append(service.observe(source, "r2", text.replace("70%", "75%")))
            profiles.append(profile(f"independent-{i:02}", program=scope["program"]))
        expected_labels = [{"kind": label["kind"], "scope": {**BASE_SCOPE, "program": f"Independent program {i:02}"},
                           "value": {"percent": 75.0} if label["kind"] == "MINIMUM_SCORE" else label["value"]}
            for i in range(12) for label in fixture("vellore-70")["expected"]]
    elif name == "context-and-conflict":
        baseline_ids = ["vellore-70", "table-2027"]
        observed_ids = ["vellore-70", "table-2028", "conflicting-75"]
        baseline = [service.observe_fixture(id) for id in baseline_ids]
        observed = [service.observe_fixture(id) for id in observed_ids]
        # Hand-labeled stable requirements for the intake whose score policy is
        # initially missing. A column-only edit supplies its new cutoff evidence.
        scope_2028 = {**BASE_SCOPE, "intake": "2028"}
        source = "https://synthetic.example/policy/intake-2028-requirements"
        text = headings(scope_2028) + "".join(f"<p>{a}: {b}.</p>" for a, b in BASE_RULES[1:])
        stable = service.observe(source, "r1", text)
        baseline.append(stable); observed.append(stable)
        profiles = [profile("vellore-conflict")] + [profile(f"intake-context-{i}", score=90, intake="2028") for i in range(20)]
        expected_labels = [label for id in observed_ids for label in fixture(id)["expected"]]
        expected_labels += [{**label, "scope": scope_2028} for label in fixture("vellore-70")["expected"] if label["kind"] != "MINIMUM_SCORE"]
    else:
        spec = SCENARIOS[name]
        baseline = [service.observe_fixture(id) for id in spec["baseline"]]
        observed = [service.observe_fixture(id) for id in spec["observed"]]
        profiles = spec["profiles"]
        expected_labels = [label for id in spec["observed"] for label in fixture(id)["expected"]]
    units = observation_units(baseline, service.extractor.config)
    cache = {}
    before_calls = service.extractor.calls
    for key, unit in units.items():
        raw = service.extractor.extract(unit["input"])
        resolve_unit({**unit, "raw": raw}, {o["id"]: o for o in baseline})
        cache[key] = raw
    return service, observed, profiles, cache, expected_labels, service.extractor.calls - before_calls


def full_refresh_reference(name, extractor_factory=PolicyFixtureExtractor):
    service, observed, profiles, _, labels, prep_calls = prepare_workload(name, extractor_factory)
    units = observation_units(observed, service.extractor.config)
    cache, calls = {}, 0
    started = perf_counter()
    for key, unit in units.items():
        for attempt in range(2):
            calls += 1
            try:
                raw = service.extractor.extract(unit["input"])
                resolve_unit({**unit, "raw": raw}, {o["id"]: o for o in observed})
                cache[key] = raw
                unit.update(status="verified", raw=raw)
                break
            except Exception:
                unit["status"] = "failed"
    projection = build_projection(observed, units, [p["scope"] for p in profiles])
    expected_claims = {claim_signature(c) for c in labels}
    actual_claims = {claim_signature(o["claim"]) for o in projection["occurrences"]}
    run = service.planner.create({o["source"]: o["id"] for o in observed}, profiles, 0, cache)
    reference = {case["profile_id"]: case["decision"] for case in run["cases"]}
    return {"decisions": reference, "calls": calls, "preparation_calls": prep_calls,
        "stale_claims": len(actual_claims - expected_claims), "missing_claims": len(expected_claims - actual_claims),
        "proofs_checked": run["settled"], "elapsed_ms": round((perf_counter() - started) * 1000, 3)}


def planner_experiment(name, budget, strategy, reference, extractor_factory=PolicyFixtureExtractor):
    service, observed, profiles, cache, _, prep_calls = prepare_workload(name, extractor_factory)
    manifest = {o["source"]: o["id"] for o in observed}
    before_calls, started = service.extractor.calls, perf_counter()
    run = service.planner.create(manifest, profiles, budget, cache, strategy)
    run = service.planner.run(run["id"])
    wrong, finalized = 0, 0
    for case in run["cases"]:
        if case["decision"] != "needs_review":
            finalized += 1
            proof = service.store.get("proofs", case["proof_id"])
            if not check_proof(service.store, proof)["valid"] or case["decision"] != reference["decisions"][case["profile_id"]]:
                wrong += 1
    actual_calls = service.extractor.calls - before_calls
    assert run["spent"] == actual_calls <= budget
    return {"workload": name, "budget": budget, "strategy": strategy, "cohort": len(profiles),
        "calls_spent": run["spent"], "finalized_correct": finalized - wrong,
        "incorrect_finalized": wrong, "pending": run["pending"], "preparation_calls": prep_calls,
        "elapsed_ms": round((perf_counter() - started) * 1000, 3), "stop_reason": run["stop_reason"],
        "selected_units": [{"text": e["text"], "affected": len(e["impacted_profiles"]), "score": e["score"], "status": e["status"]} for e in run["events"]],
        "provider_reported_usage": service.extractor.usage[before_calls:] or None}


def decision_recomputation_experiment(size=500):
    service = PolicyService(MemoryPolicyStore())
    service.ingest_fixture("vellore-70", 0)
    service.ingest_fixture("chennai-70", 0)
    profiles = [profile("affected-72")] + [profile(f"unrelated-chennai-{i}", "Chennai", 90) for i in range(size - 1)]
    scopes = [p["scope"] for p in profiles]
    old = service.projection(service.current_manifest(), scopes)
    previous = {p["id"]: evaluate(p, old) for p in profiles}
    service.ingest_fixture("vellore-75", 1)
    new = service.projection(service.current_manifest(), scopes)
    keys = {lookup_key(p["scope"], kind) for p in profiles for kind in KINDS}
    def signature(proj, key):
        return digest([o for o in proj["occurrences"] if o["claim"]["key"] == key])
    changed = {k for k in keys if signature(old, k) != signature(new, k)}
    started = perf_counter()
    full = {p["id"]: evaluate(p, new) for p in profiles}
    full_time = (perf_counter() - started) * 1000
    started = perf_counter()
    incremental = dict(previous)
    selected = [p for p in profiles if any(d["key"] in changed for d in previous[p["id"]]["dependencies"])]
    for p in selected: incremental[p["id"]] = evaluate(p, new)
    partial_time = (perf_counter() - started) * 1000
    agreement = sum(full[id] == incremental[id] for id in full)
    assert agreement == size
    return {"cohort": size, "full_profiles_evaluated": size, "dependency_profiles_evaluated": len(selected),
        "decision_and_citation_agreement": agreement, "full_elapsed_ms": round(full_time, 3),
        "dependency_elapsed_ms": round(partial_time, 3), "description": "Evaluation core only; excludes persistence and proof generation for both strategies"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="reports/policy-experiments.json")
    parser.add_argument("--extractor", choices=["fixture", "hf"], default="fixture")
    parser.add_argument("--budgets", default="0,1,2,3,4")
    args = parser.parse_args()
    tape = None
    if args.extractor == "fixture":
        factory = PolicyFixtureExtractor
    else:
        from .response_tape import ResponseTape
        tape = ResponseTape(PolicyHuggingFaceExtractor())
        factory = tape.extractor
    budgets = [int(n) for n in args.budgets.split(",")]
    extraction = [extraction_experiment(mode, factory) for mode in ("full", "text", "context")]
    workloads = ["shared-impact", "little-sharing", "context-and-conflict", "failed-extraction"]
    references, rows = {}, []
    for name in workloads:
        references[name] = full_refresh_reference(name, factory)
        for budget in budgets:
            for strategy in ("source_order", "largest_cohort", "adaptive"):
                rows.append(planner_experiment(name, budget, strategy, references[name], factory))
        print(f"Completed {name}", flush=True)
    report = {"extractor": args.extractor, "python": platform.python_version(), "policy_version": "admissions-and-or-v1",
        "extraction_config": factory().config.model_dump(),
        "description": "Synthetic fixture-mode experiment; no general extraction accuracy, cost or patentability claim" if args.extractor == "fixture" else "Live HF experiment, separate from fixture results",
        "response_protocol": "Deterministic fixture responses" if tape is None else "Recorded HF responses replayed identically; planner budgets count logical attempts, actual provider usage is separate",
        "extraction": extraction, "decision_recomputation": decision_recomputation_experiment(),
        "full_refresh_references": references, "budget_comparisons": rows}
    if tape:
        report["actual_provider_calls"] = tape.provider.calls
        report["actual_provider_reported_usage"] = tape.provider.usage
        report["response_tape"] = tape.records
    output = Path(args.output); output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    columns = ["workload", "budget", "strategy", "cohort", "calls_spent", "finalized_correct", "incorrect_finalized", "pending", "elapsed_ms"]
    with output.with_suffix(".csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
        writer.writeheader(); writer.writerows(rows)
    print(json.dumps({"extraction": [{k: v for k, v in e.items() if k not in {"steps", "provider_reported_usage"}} for e in extraction],
        "decision_recomputation": report["decision_recomputation"], "budget_rows": len(rows),
        "incorrect_finalized": sum(r["incorrect_finalized"] for r in rows)}, indent=2))


if __name__ == "__main__": main()
