"""Compare indexed versus full per-step evaluation with identical fixture work."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from time import perf_counter
from evidence_graph.models import canonical
from .checker import check_proof
from .experiments import prepare_workload
from .planner import VerificationPlanner
from .service import PolicyService
from .store import MemoryPolicyStore


def outcome_signature(case):
    return canonical({"profile": case["profile_id"], "decision": case["decision"], "outcomes": case["outcomes"],
        "citations": {name: sorted(o["id"] for o in rule["citations"]) for name, rule in case["rules"].items()},
        "fees": {key: case["fees"][key] for key in ("status", "values")}})


def measure(workload, budget, incremental, prepared):
    master, observed, profiles, cache, _, preparation_calls = prepared
    store = MemoryPolicyStore()
    store.records = deepcopy(master.store.records)
    service = PolicyService(store)
    service.planner = VerificationPlanner(service.store, service.extractor, incremental=incremental)
    calls_before = service.extractor.calls
    started = perf_counter()
    run = service.planner.create({o["source"]: o["id"] for o in observed}, profiles, budget, cache)
    run = service.planner.run(run["id"])
    elapsed = (perf_counter() - started) * 1000
    valid = all(check_proof(service.store, service.store.get("proofs", case["proof_id"]))["valid"]
                for case in run["cases"] if case["proof_id"])
    return {"mode": "indexed" if incremental else "full", "workload": workload, "budget": budget,
        "cohort": len(profiles), "extractor_calls": service.extractor.calls - calls_before,
        "profiles_evaluated": run["evaluation_stats"]["total_profiles_evaluated"],
        "step_profiles_evaluated": [len(event["evaluation"]["last_profiles_evaluated"]) for event in run["events"]],
        "settled": run["settled"], "pending": run["pending"], "proofs_replay": valid,
        "elapsed_ms": round(elapsed, 3), "preparation_calls": preparation_calls,
        "outcome_signatures": [outcome_signature(case) for case in run["cases"]]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="reports/architecture-upgrade.json")
    args = parser.parse_args()
    results = []
    for workload, budget in (("shared-impact", 4), ("little-sharing", 3), ("context-and-conflict", 1)):
        prepared = prepare_workload(workload)
        full, indexed = measure(workload, budget, False, prepared), measure(workload, budget, True, prepared)
        agreement = full.pop("outcome_signatures") == indexed.pop("outcome_signatures")
        assert agreement and full["extractor_calls"] == indexed["extractor_calls"]
        assert full["proofs_replay"] and indexed["proofs_replay"]
        results.append({"workload": workload, "agreement": agreement, "full": full, "indexed": indexed})
        print(json.dumps(results[-1]), flush=True)
    output = Path(args.output); output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"mode": "synthetic fixture", "description": "Timing includes run creation, planning, checkpoints and proof generation; baseline preparation is excluded. Evaluation counts include the initial cohort pass.",
        "comparisons": results}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__": main()
