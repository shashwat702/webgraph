from copy import deepcopy
import json
from evidence_graph.models import digest
from policy_graph.audit import export_bundle, verify_bundle
from policy_graph.checker import check_proof
from policy_graph.planner import VerificationPlanner
from policy_graph.service import PolicyService
from policy_graph.store import MemoryPolicyStore


def workload(incremental=True, scenario="shared-impact", budget=4):
    service = PolicyService(MemoryPolicyStore())
    service.planner = VerificationPlanner(service.store, service.extractor, incremental=incremental)
    run = service.create_scenario_run(scenario, budget)
    return service, run


def test_indexed_steps_match_full_evaluation_and_skip_unrelated_profiles():
    indexed, a = workload()
    full, b = workload(False)
    a = indexed.planner.step(a["id"], "first")
    b = full.planner.step(b["id"], "first")
    assert len(a["evaluation_stats"]["last_profiles_evaluated"]) == 20
    assert a["evaluation_stats"]["last_reused"] == 100
    assert len(b["evaluation_stats"]["last_profiles_evaluated"]) == 120
    while not a["stop_reason"]:
        a = indexed.planner.step(a["id"], str(a["spent"]))
        b = full.planner.step(b["id"], str(b["spent"]))
        assert [(c["profile_id"], c["decision"], c["outcomes"]) for c in a["cases"]] == [(c["profile_id"], c["decision"], c["outcomes"]) for c in b["cases"]]
    assert a["spent"] == b["spent"] == 4
    assert indexed.planner.step(a["id"], "after-stop")["evaluation_stats"] == a["evaluation_stats"]
    assert a["evaluation_stats"]["total_profiles_evaluated"] < b["evaluation_stats"]["total_profiles_evaluated"]
    assert all(check_proof(indexed.store, indexed.store.get("proofs", case["proof_id"]))["valid"] for case in a["cases"])


def test_incremental_negative_watches_and_conservative_scope_guards():
    for scenario in ("missing-appears", "scope-ambiguity", "conflict", "heading-only", "failed-extraction"):
        indexed, a = workload(scenario=scenario)
        full, b = workload(False, scenario)
        a, b = indexed.planner.run(a["id"]), full.planner.run(b["id"])
        assert [(c["profile_id"], c["decision"], c["outcomes"]) for c in a["cases"]] == [(c["profile_id"], c["decision"], c["outcomes"]) for c in b["cases"]], scenario


def test_portable_bundle_replays_current_and_historical_checkpoints_without_database():
    service, run = workload(budget=4)
    run = service.planner.run(run["id"])
    bundle = export_bundle(service.store, run["id"])
    # A JSON round trip proves the artifact does not depend on Python objects or
    # a running source store. Reused proofs reference their earlier checkpoints.
    independent = json.loads(json.dumps(bundle))
    assert verify_bundle(independent)["valid"]
    assert verify_bundle(independent)["finalized_decisions"] == 120
    assert len(bundle["records"]["checkpoints"]) >= 2
    assert export_bundle(service.store, run["id"])["bundle_id"] == bundle["bundle_id"]


def test_bundle_rejects_changed_html_missing_evidence_and_forged_final_cases():
    service, run = workload(scenario="cutoff-flip", budget=1)
    run = service.planner.run(run["id"])
    bundle = export_bundle(service.store, run["id"])
    altered = deepcopy(bundle)
    observed = next(iter(altered["records"]["observations"].values()))
    observed["html"] += "<p>changed</p>"
    altered["bundle_id"] = digest({k: v for k, v in altered.items() if k != "bundle_id"})
    assert not verify_bundle(altered)["valid"]
    altered = deepcopy(bundle)
    altered["records"]["proofs"].clear()
    altered["bundle_id"] = digest({k: v for k, v in altered.items() if k != "bundle_id"})
    assert not verify_bundle(altered)["valid"]
    altered = deepcopy(bundle)
    altered["run"]["cases"][0]["decision"] = "eligible" if altered["run"]["cases"][0]["decision"] == "ineligible" else "ineligible"
    altered["bundle_id"] = digest({k: v for k, v in altered.items() if k != "bundle_id"})
    assert not verify_bundle(altered)["valid"]


def test_zero_budget_pending_bundle_still_validates_all_source_coverage():
    service, run = workload(scenario="failed-extraction", budget=0)
    bundle = export_bundle(service.store, run["id"])
    assert verify_bundle(bundle)["valid"] and verify_bundle(bundle)["pending"] == 1
    altered = deepcopy(bundle)
    altered["records"]["observations"].pop(next(iter(altered["records"]["observations"])))
    altered["bundle_id"] = digest({k: v for k, v in altered.items() if k != "bundle_id"})
    assert not verify_bundle(altered)["valid"]
